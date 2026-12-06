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
- 文章：`docs/library/<年>/<月>/<日期>-<序号>-<slug>.json`，格式为 [en-reader/v1](https://github.com/u32-cn/u32-english-reader-official-library/blob/main/docs/README.md)（`title` + `sentences[{en, zh, words, explanation}]`）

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
4. `python tools/validate.py --write` 回填计数并校验
5. `git commit && git push`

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
