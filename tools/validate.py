#!/usr/bin/env python3
"""校验 U32 每日英语新闻库的索引与文章。

用法:
  python tools/validate.py            # 只校验
  python tools/validate.py --write    # 校验并回填 bookCount / articleCount

规则来自 docs/spec/news-guide.md：句数 8-12、总词数 90-150、单句 <= 14 词。
超限只告警不失败；结构错误、缺字段、file 指向不存在才失败。
"""
import json
import re
import sys
import datetime
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")
errors: list[str] = []
warnings: list[str] = []
audio_sentences = 0
shot_sentences = 0
all_sentences = 0


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{path.relative_to(DOCS)}: 读取失败 {exc}")
        return None


def check_article(path: Path) -> int:
    global audio_sentences, shot_sentences, all_sentences
    rel = path.relative_to(DOCS)
    data = load(path)
    if data is None:
        return 0
    sentences = data.get("sentences")
    if not isinstance(sentences, list) or not sentences:
        errors.append(f"{rel}: 缺少非空的 sentences 数组")
        return 0
    total_words = 0
    all_sentences += len(sentences)
    for i, s in enumerate(sentences):
        if not isinstance(s, dict) or not str(s.get("en", "")).strip():
            errors.append(f"{rel}: 第 {i + 1} 句缺少 en 字段")
            continue
        en = s["en"]
        audio = s.get("audio")
        if audio is not None:
            if not isinstance(audio, str) or not audio.strip():
                errors.append(f"{rel}: 第 {i + 1} 句 audio 必须是非空字符串")
            elif not (path.parent / audio).exists():
                errors.append(f"{rel}: 第 {i + 1} 句 audio 文件不存在 -> {audio}")
            else:
                audio_sentences += 1
        shot = s.get("shot")
        if shot is not None:
            if not isinstance(shot, str) or not shot.strip():
                errors.append(f"{rel}: 第 {i + 1} 句 shot 必须是非空字符串")
            elif not (path.parent / shot).exists():
                errors.append(f"{rel}: 第 {i + 1} 句 shot 文件不存在 -> {shot}")
            else:
                shot_sentences += 1
        words = WORD_RE.findall(en)
        total_words += len(words)
        if len(words) > 14:
            warnings.append(f"{rel}: 第 {i + 1} 句 {len(words)} 词，超过 14 词")
        for key in (s.get("words") or {}):
            if key != key.lower():
                errors.append(f"{rel}: 第 {i + 1} 句 words 键 {key!r} 不是小写")
            if not re.fullmatch(r"[a-z0-9'\- ]+", key):
                warnings.append(f"{rel}: 第 {i + 1} 句 words 键 {key!r} 含非字母字符")
    if not 8 <= len(sentences) <= 12:
        warnings.append(f"{rel}: {len(sentences)} 句，建议 8-12 句")
    if not 90 <= total_words <= 150:
        warnings.append(f"{rel}: 共 {total_words} 词，建议 90-150 词")
    title = str(data.get("title", "")).strip()
    if not title:
        errors.append(f"{rel}: 缺少 title")
    elif not re.match(r"^\d{8} .+", title):
        errors.append(f"{rel}: title 未按「20261206 标题」格式")
    elif title[:8] > datetime.date.today().strftime("%Y%m%d"):
        errors.append(f"{rel}: title 日期 {title[:8]} 晚于今天")
    first = sentences[0].get("explanation", "") if sentences else ""
    if not first.startswith("来源："):
        warnings.append(f"{rel}: 首句 explanation 未以「来源：」开头")
    return len(sentences)


def main() -> int:
    write_back = "--write" in sys.argv
    root = load(DOCS / "library.json")
    if root is None:
        return report()
    series_list = root.get("series")
    if not isinstance(series_list, list) or not series_list:
        errors.append("library.json: series 必须是非空数组")
        return report()

    for si, series in enumerate(series_list):
        sname = series.get("name")
        sindex = series.get("index")
        if not sname:
            errors.append(f"library.json: 第 {si + 1} 个系列缺少 name")
            continue
        if not sindex:
            errors.append(f"library.json: 系列 {sname!r} 缺少 index")
            continue
        spath = DOCS / sindex
        if not spath.exists():
            errors.append(f"library.json: 系列 {sname!r} 的 index 不存在 -> {sindex}")
            continue
        sdata = load(spath)
        if sdata is None:
            continue
        books = sdata.get("books") or []
        article_total = 0
        for bi, book in enumerate(books):
            bname = book.get("name")
            bindex = book.get("index")
            if not bname or not bindex:
                errors.append(f"{sindex}: 第 {bi + 1} 本书缺少 name 或 index")
                continue
            bpath = spath.parent / bindex
            if not bpath.exists():
                errors.append(f"{sindex}: 书 {bname!r} 的 index 不存在 -> {bindex}")
                continue
            bdata = load(bpath)
            if bdata is None:
                continue
            articles = bdata.get("articles") or []
            count = 0
            for ai, art in enumerate(articles):
                afile = art.get("file")
                if not afile:
                    errors.append(f"{bindex}: 第 {ai + 1} 篇文章缺少 file")
                    continue
                apath = bpath.parent / afile
                if not apath.exists():
                    errors.append(f"{bindex}: file 不存在 -> {afile}")
                    continue
                check_article(apath)
                count += 1
            article_total += count
            if book.get("articleCount") != count:
                warnings.append(f"{sindex}: 书 {bname!r} articleCount={book.get('articleCount')} 实际 {count}")
            if write_back:
                book["articleCount"] = count
                bdata["articleCount"] = count
                bpath.write_text(json.dumps(bdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if sdata.get("bookCount") != len(books):
            warnings.append(f"{sindex}: bookCount={sdata.get('bookCount')} 实际 {len(books)}")
        if series.get("articleCount") != article_total:
            warnings.append(f"library.json: 系列 {sname!r} articleCount={series.get('articleCount')} 实际 {article_total}")
        if write_back:
            sdata["bookCount"] = len(books)
            spath.write_text(json.dumps(sdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            series["articleCount"] = article_total
            series["bookCount"] = len(books)

    if write_back:
        (DOCS / "library.json").write_text(
            json.dumps(root, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return report()


def report() -> int:
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if all_sentences:
        print(f"\n句音频：{audio_sentences} / {all_sentences} 句")
        print(f"句配图：{shot_sentences} / {all_sentences} 句")
    print(f"{len(errors)} error, {len(warnings)} warning")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
