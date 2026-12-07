# U32每日英语新闻库

给 [U32英语阅读器](https://u32-english-reader.u32.cn/) 用的每日推送库：把真实新闻改写成人人读得懂的简短英文，一天若干条，按年份归档。

- 难度：B1
- 篇幅：每篇 8–12 句、90–150 词，单句不超过 14 词
- 领域：时事、财经、科技、AI
- 一天几条不设限制，当天有素材就出，没有就不出

一行接入：阅读器顶部「载入」→「资料库管理」→ 添加 `https://u32-english-reader-daily-news-library.u32.cn/library.json`。

## 数据

- 索引：`docs/library.json`（library v2 分层索引，根只存系列）
- 结构：系列 = 年份，书 = 月份，文章 = 当天的每一条
- 文章：`docs/library/<年>/<月>/<日期>-<序号>-<slug>.json`，格式为 [en-reader/v1](https://github.com/u32-cn/u32-english-reader-official-library/blob/main/docs/README.md)（`title` + `sentences[{en, zh, words, explanation, audio, shot}]`）
- 句音频：`docs/library/<年>/<月>/audio/<文章名>/NNN.mp3`，每句一个，相对 JSON 路径写在 `sentences[].audio`
- 句配图：`docs/library/<年>/<月>/shots/<文章名>/NNN.jpg`，选填，相对 JSON 路径写在 `sentences[].shot`；同一张图可被多句共用

## 写稿

生成规范在 [`docs/spec/news-guide.md`](docs/spec/news-guide.md)，配套提示词 [`docs/spec/prompt.txt`](docs/spec/prompt.txt)。核心要求：

1. 只留五要素：谁、做了什么、何时、何地、为什么重要
2. 一句一个事实，主动语态，不嵌套从句
3. 数字、日期、专名与原文一致，不换算不推测
4. 首句 `explanation` 固定写来源与日期
5. 不用评价性形容词，只写中性事实

## 新增一篇

1. 按 `news-guide.md` 改写，按 `prompt.txt` 转 JSON
2. 放到 `docs/library/<年>/<月>/YYYY-MM-DD-NN-slug.json`
3. 在该月 `index.json` 的 `articles` 追加一条（`title` / `level` / `file`）
4. 原文有图则下载并转 320 宽 JPEG 存 `shots/<文章名>/`，给对得上的句子写 `shot`
5. `$env:MIMO_API_KEY="sk-..."` 后跑 `python tools/gen_audio.py --all`，给新文章补逐句音频（已有的自动跳过）
6. `python tools/validate.py --write` 回填计数并校验
7. `git commit && git push`

## 句音频（audio）

阅读器优先播 `sentences[].audio`，没有该字段或播放失败时自动回退系统语音。

- 一句一个 mp3，放文章 JSON 同级的 `audio/<文章名>/<三位序号>.mp3`，序号与 `sentences` 下标一致（从 001 起）
- 编码：单声道、22.05 kHz、32 kbps CBR，首尾静音裁到 -50 dB
- 合成：MiMo `mimo-v2.5-tts`，音色 `Mia`，语速固定 1×（播放端 0.5×–2× 由播放器变速，不重新合成）
- 合成前先套文章的 `pronunciation`，保证 `OpenAI`、`Hang Seng` 这类专名读法与系统语音一致
- 体积参考：42 句约 200 秒音频、**0.78 MB**（平均 19 KB/句）；日更 4 篇约 +0.8 MB

生成脚本 `tools/gen_audio.py`：

```bash
export MIMO_API_KEY=sk-...            # Windows: $env:MIMO_API_KEY="sk-..."
python tools/gen_audio.py --all       # 扫全库，缺什么补什么（幂等）
python tools/gen_audio.py --all --force --bitrate 48k
python tools/gen_audio.py docs/library/2026/12/2026-12-06-02-ai-quantum-security.json
```

- 只追加 `audio` 字段，`en/zh/words/explanation` 一个字节都不动，缩进与换行沿用原文
- mp3 在且字段已写 → 跳过；中断后直接重跑
- 单句重试 3 次，最终失败只记日志、不写字段（阅读器回退系统语音），不阻塞其余句子

## 句配图（shot）

原文带图才配图，没图则整篇不写 `shot`。规范见 `news-guide.md` 第 10 节。

- 图片只取该条新闻原文页面（`og:image` 或正文首图），跳过 logo、图标、广告、头像
- 统一转 **320 px 宽、JPEG q82**（硬上限 512 px），放 `shots/<文章名>/NNN.jpg`，`NNN` 取该图首次出现的句序号
- **一张图可供多句共用**，多句写同一个 `shot` 路径，不要重复存图或硬凑一句一图
- 画面对不上、下载失败或防盗链就省略，`validate.py` 会校验 `shot` 指向的文件是否存在

## 校验

```bash
python tools/validate.py           # 只校验
python tools/validate.py --write   # 校验并回填 bookCount / articleCount
```

## 发布

- GitHub Pages，`main` 分支 `/docs` 目录
- 国内入口 `https://u32-english-reader-daily-news-library.u32.cn/`（EdgeOne 回源 Pages）

## License

MIT。新闻事实来自公开报道，改写文本版权归本仓库，引用请注明来源。
