"""視聴と感想のページ(output/index.html)を、設定(course.yaml の page)とデータから作る"""

import html
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from . import ingest, text
from .common import ASSETS, die, dur, plain

NAME = "index.html"
OLD_NAME = "視聴と感想.html"  # 0.4.2 まで
HEADER = ("progress", "rate", "autonext", "export", "search")
INTRO = ("about", "videos", "time", "search", "notes", "rights", "links")
CHAPTER = ("summary", "video", "note", "extra", "scripts")
DEFAULTS = {
    "title": "",
    "accent": "",
    "bg": "#f6f8fa",
    "width": 1280,
    "header": list(HEADER),
    "intro": list(INTRO),
    "chapter": ["video", "note", "extra", "scripts"],
    "scripts": ["video", "book"],
    "toc": "flat",
    "toc_open": True,
    "note_placeholder": "感想・気づき・疑問など",
    "texts": {},
}


def esc(s):
    return html.escape(str(s or ""), quote=True)


def config(c):
    cfg = c.cfg.get("page") or {}
    if unknown := set(cfg) - set(DEFAULTS):
        die(f"page に知らない項目がある: {', '.join(sorted(unknown))}({' / '.join(DEFAULTS)})")
    cfg = {**DEFAULTS, **cfg}
    for key, ok in (
        ("header", HEADER),
        ("intro", INTRO),
        ("chapter", CHAPTER),
        ("scripts", ("video", "book")),
    ):
        if bad := set(cfg[key] or []) - set(ok):
            die(
                f"page の {key} に知らない名前がある: {', '.join(map(str, sorted(bad)))}({' / '.join(ok)})"
            )
        cfg[key] = list(cfg[key] or [])
    if cfg["toc"] not in ("flat", "part"):
        die("page の toc は flat か part")
    if bad := set(cfg["texts"]) - set(INTRO):
        die(f"page の texts に知らない名前がある: {', '.join(sorted(bad))}")
    if not {"video", "note"} <= set(cfg["chapter"]):
        die("page の chapter から video と note は外せない")
    cfg["accent"] = cfg["accent"] or (c.cfg.get("design") or {}).get("accent", "#0969da")
    cfg["title"] = cfg["title"] or f"{c.title} 視聴と感想"
    return cfg


def hm(sec):
    m = max(1, round(sec / 60))
    return f"約{m // 60}時間{m % 60}分" if m >= 60 else f"約{m}分"


def times(c, d):
    """{ナレーションの名前: 開始秒}"""
    f, t = c.ch(d) / "digest/work/timeline.txt", {}
    if not f.exists():
        return t
    for mm, ss, name in re.findall(
        r"^\s*(\d+):([\d.]+)\s+(\S+)", f.read_text(encoding="utf-8"), re.MULTILINE
    ):
        m = re.fullmatch(r"t(\d+?)(\d)_(\d+)", name)
        t[f"t{m[1]}-{int(m[2]) + 1}.{int(m[3]) + 1}" if m else name.removeprefix("c_")] = round(
            int(mm) * 60 + float(ss), 2
        )
    return t


def scenes(c, raw, built, has_video):
    """動画の文字起こし(ナレーションの原稿) [{h: 見出し, t: 秒, s: 文}]。built は text.build の結果"""
    d = text.prepare(c, raw)
    _, cuts, narr = built
    heads = {
        "opening": "オープニング",
        "outro": "締め",
        f"ch{len(d['sections']) + 1}": "理解度クイズ",
    }
    for i, s in enumerate(d["sections"], 1):
        heads |= {f"ch{i}": s["title"], f"recap{i}": "重要ポイントのおさらい"}
    for x in cuts:
        for t, tp in enumerate(x["topics"], 1):
            for k, sl in enumerate(tp["slides"], 1):
                heads[f"t{x['chapter']}-{t}.{k}"] = plain(
                    sl.get("heading") or sl.get("label") or tp["title"]
                ) + ("の正解" if sl.get("layout") == "answer" else "")
    tm = times(c, d) if has_video else {}
    if has_video and (lost := [k for k in narr if k not in tm]):
        print(f"注意: ch{d['n']:02d} の時刻が分からない場面: {', '.join(lost)}")
    names = sorted(narr, key=lambda k: tm[k]) if all(k in tm for k in narr) else list(narr)
    return [{"h": heads.get(k, k), "t": tm.get(k), "s": narr[k]} for k in names]


# 章の本文がこれより短い(全体の字数、1 ページか 1 見出しあたりの字数)ときは、取り込みの失敗とみなす
MIN_BOOK, MIN_BOOK_EACH = 100, 30


def omitted(cfg, what):
    """資料の設定に、ユーザーが外すと答えた記録(omit の text か file)があれば、それを返す。日付か理由が欠けていれば止める"""
    omit = cfg.get("omit") or {}
    if not isinstance(omit, dict) or set(omit) - {"text", "file"}:
        die("sources の omit に書けるのは text(視聴ページの本文)と file(zip に入れる元資料)")
    rec = omit.get(what)
    if rec is not None and not (isinstance(rec, dict) and rec.get("date") and rec.get("reason")):
        die(f"sources の omit の {what} には、ユーザーが外すと答えた日(date)と理由(reason)を書く")
    return rec


def embeds(cfg):
    """この資料の本文を視聴ページに入れるか"""
    return bool(cfg.get("embed_text", True)) and not omitted(cfg, "text")


def book_problems(c, cfg):
    """本文を入れる設定なのに、原典の本文がないか、極端に短い章の一覧"""
    out = []
    if "book" not in cfg["scripts"]:
        return out
    for d in c.chapters:
        for s in d["source"]:
            if not embeds(c.sources[s["id"]]):
                continue
            where = f"{d['label']} {plain(d['title'])}(資料 {s['id']})"
            if not (ingest.folder(c, s["id"]) / "source.json").exists():
                out.append(f"{where}: 原典の本文がない(資料をまだ取り込んでいない。ingest する)")
                continue
            units = ingest.load(c, s["id"])["units"]
            a, z = s.get("from", 1), s.get("to", s.get("from", len(units)))
            got = {
                x["unit"]["n"]: sum(
                    len(b["p"]) if "p" in b else sum(len(v) for r in b["t"] for v in r)
                    for b in x["unit"]["blocks"]
                )
                for x in ingest.span(c, {**d, "source": [s]})
            }
            total, count = sum(got.values()), z - a + 1
            if total < MIN_BOOK or total / count < MIN_BOOK_EACH:
                thin = [u["label"] for u in units if a <= u["n"] <= z and got.get(u["n"], 0) < 20]
                out.append(
                    f"{where}: 原典の本文が{'ない' if not total else '極端に短い'}({count} か所で {total} 字)"
                    + (
                        f"。ほとんど字のないところ: {'、'.join(thin[:12])}"
                        + (" …" if len(thin) > 12 else "")
                        if thin
                        else ""
                    )
                )
    return out


def source_names(c):
    """output/ に置く原典の名前。渡された PDF は名前を変えない(同じ名前の 2 つ目からは、頭に資料の名前を付ける)"""
    out, used = {}, set()
    for sid, cfg in c.sources.items():
        if cfg.get("type") == "web":
            continue
        name = (
            Path(cfg["path"]).name
            if cfg["type"] == "pdf"
            else f"原典_{sid}." + ("pdf" if ingest.form(cfg) == "pdf" else "html")
        )
        if name.lower() in used:
            name = f"{sid}_{name}"
        used.add(name.lower())
        out[sid] = name
    return out


def source_link(c, sid, unit, share):
    """原典の該当箇所へのリンク。手元のファイルがあればそれを、人に渡す版では公開されている URL を開く"""
    cfg = c.sources[sid]
    if cfg["type"] == "web":
        return unit["link"]
    if share or omitted(cfg, "file"):
        return (
            cfg["url"] + unit["link"]
            if str(cfg.get("url", "")).lower().split("?")[0].endswith(".pdf")
            else ""
        )
    return quote(source_names(c)[sid]) + unit["link"]


def link_sources(c):
    for sid, name in source_names(c).items():
        dst, old = c.out / name, c.out / f"原典_{sid}.pdf"
        src = ingest.viewed(c, sid)
        if dst.is_symlink():
            dst.unlink()
        if not dst.exists():
            dst.symlink_to(os.path.relpath(src, c.out))
        if old != dst and old.is_symlink():  # 0.5.0 までの名前
            old.unlink()


def publish(c, d):
    """仕上がった動画を、いまの並びと題名の名前で output/ に置く。前の名前で置いた同じ動画があれば、名前を変えるだけにする"""
    src, dst = c.ch(d) / "digest/work/final.mp4", c.out / c.video_name(d)
    if not src.exists():
        return
    same = lambda f: (
        (f.stat().st_size, f.stat().st_mtime_ns) == (src.stat().st_size, src.stat().st_mtime_ns)
    )
    old = [f for f in c.out.glob("*.mp4") if f != dst and same(f)]
    if dst.exists() and same(dst):
        for f in old:  # 中身が同じ写し。もとは final.mp4 にある
            f.unlink()
    elif old:
        old[0].replace(dst)
    else:
        shutil.copy2(src, dst)


def chapter(c, cfg, d, share, videos):
    publish(c, d)
    file = c.video_name(d) if (c.out / c.video_name(d)).exists() else None
    if file:
        videos.append(c.out / file)
    built = d["written"] and text.check(c, d)[4]
    got = {
        "id": f"ch{d['n']:02d}",
        "title": f"{d['label']} {plain(d['title'])}",
        "file": file,
        "part": d.get("part") or "",
        "html": d.get("page_html") or "",
        "summary": " ".join(str(d.get("gist") or text.unfold(d).get("summary") or "").split()),
        "source": [],
        "book": [],
        "video": scenes(c, d, built, bool(file)) if built else [],
    }
    for s in d["source"]:
        f = ingest.folder(c, s["id"]) / "source.json"
        if not f.exists():
            continue
        spans = ingest.span(c, {**d, "source": [s]})
        if not spans:
            continue
        u, src = spans[0]["unit"], c.sources[s["id"]]
        if link := source_link(c, s["id"], u, share):
            place = f"PDF {u['n']}ページ" if src["type"] == "pdf" else u["label"][:16]
            got["source"].append(
                {
                    "link": link,
                    "label": f"原典を開く({place})"
                    if len(d["source"]) == 1
                    else f"{src.get('title') or s['id']}({place})",
                }
            )
        if embeds(src) and not share and "book" in cfg["scripts"]:
            many = len(c.sources) > 1
            got["book"] += [
                {
                    **(
                        {"ocr": x["unit"]["ocr"]}
                        if "ocr" in x["unit"]
                        else {"typed": True}
                        if x["unit"].get("typed")
                        else {}
                    ),
                    "page": (f"{src.get('title') or s['id']}: " if many else "")
                    + x["unit"]["label"],
                    "link": source_link(c, s["id"], x["unit"], False),
                    "ps": [b.get("p") or {"t": b["t"], "h": b["h"]} for b in x["unit"]["blocks"]],
                }
                for x in spans
            ]
    return got


def intro(c, cfg, chapters, count, total):
    """冒頭の案内。course.yaml の page.texts に同じ名前の文(HTML)を書けば、それに差し替わる"""
    has_book = any(x["book"] for x in chapters)
    on = lambda k: k in cfg["header"]
    label = c.apply.get("label") if c.apply.get("mode") == "add" else None
    howto = next((x for x, d in zip(chapters, c.chapters) if d["kind"] == "howto"), None)
    body = {
        "about": "",
        "videos": "ここに並ぶ動画は、資料を要約して解説したものです。正確な記述は原典を見てください。"
        + (f"「{esc(label)}」と付いた箇所は、資料ではなく解説側の補足です。" if label else ""),
        "time": (
            f"<strong>全部見るのにかかる時間の目安:</strong> {count} 本で合計 {hm(total)}(1x)。1.25x で{hm(total / 1.25)}、1.5x で{hm(total / 1.5)}、2x で{hm(total / 2)}です。"
            + ("速度はヘッダーの「再生速度」でまとめて変えられます。" if on("rate") else "")
        )
        if count
        else "<strong>全部見るのにかかる時間の目安:</strong> 動画ができると、ここに出ます。",
        "search": (
            "<strong>検索:</strong> 右上の検索で、動画の文字起こし"
            + ("と原典の本文" if has_book else "")
            + "をまとめて探せます(Enter を押すと、すべての結果を一覧で表示します。空白で区切ると、すべての語を含むところだけに絞ります)。"
            "文字起こしは各動画の下に折りたたんであり、ブラウザのページ内検索(Ctrl+F / ⌘F)で当たったところは自動で開きます。"
        )
        if on("search")
        else "",
        "notes": (
            "<strong>感想の使い道:</strong> 「感想DL」で、全部の感想を 1 つの Markdown にして手元に保存できます。自分の AI に渡して、記録や深掘りに使う想定です"
            + (
                f"(頼みかたの例は「{esc(howto['title'])}」の動画の下)"
                if howto and howto["html"]
                else ""
            )
            + "。感想と視聴の記録はこのブラウザの中にだけ残ります。"
        )
        if on("export")
        else "",
        "rights": "<strong>取り扱い:</strong> このページは原典の本文を含む、本人用です。人に渡すときは、本文と元資料を除いた配布用を作ってください。"
        if has_book
        else "",
        "links": "",
    }
    links = "".join(
        f'<li><a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s.get("title") or k)}</a></li>'
        for k, s in c.sources.items()
        if s.get("url")
    )
    out = []
    for k in cfg["intro"]:
        t = cfg["texts"].get(k, body[k])
        if k == "about" and t:
            out.append(f"<h2>{esc(c.title)}とは</h2><p>{t}</p>")
        elif k == "links" and k not in cfg["texts"]:
            out.append(f"<ul>{links}</ul>" if links else "")
        elif t:
            out.append(f"<p>{t}</p>")
    # 機械や目で読み取った本文があることは、案内の設定にかかわらず出す
    read = [b for x in chapters for b in x["book"] if "ocr" in b or b.get("typed")]
    if any("ocr" in b for b in read):
        out.append(
            f'<p class="ocr-note"><strong>OCR で読み取った本文:</strong> 原典の本文のうち「OCR」の印が付いた {sum("ocr" in b for b in read)} か所は、ページの画像から機械で読み取ったものです。'
            "誤りがありえます。それぞれに付いているページ番号から元の PDF を開いて、照合してください。</p>"
        )
    if any(b.get("typed") for b in read):
        out.append(
            f'<p class="ocr-note"><strong>画像から書き起こした本文:</strong> 「書き起こし」の印が付いた {sum(bool(b.get("typed")) for b in read)} か所は、ページの画像を見て書き起こしたものです。'
            "誤りがありえます。ページ番号から原典を開いて、照合してください。</p>"
        )
    return f'<div class="intro">{"".join(out)}</div>' if any(out) else ""


def make(c, draft=False, share=False, to=None):
    """to を渡すと、そこに書いて (場所, データ) を返す(画面の撮影用)"""
    cfg = config(c)
    if not c.chapters:
        die("course.yaml の chapters が空")
    c.out.mkdir(exist_ok=True)
    videos = []
    chs = [chapter(c, cfg, d, share, videos) for d in c.chapters]
    total = sum(map(dur, videos))
    lost = [x["title"] for x in chs if not x["file"]]
    if lost and not draft:
        die("動画がまだない章がある(下書きなら --draft): " + "、".join(lost))
    if not share:
        link_sources(c)
    if not to and not cfg["texts"].get("about") and "about" in cfg["intro"]:
        print(
            "注意: 資料の説明がない(course.yaml の page.texts.about に、誰がいつ出した何の資料かを書く)"
        )
    if not draft and not share and not to:
        for x in book_problems(c, cfg):
            print(f"注意: {x}")
    data = {
        "title": c.title,
        "key": c.cfg.get("key") or c.root.name,
        "chapters": chs,
        "header": cfg["header"],
        "chapter": cfg["chapter"],
        "scripts": cfg["scripts"],
        "toc": cfg["toc"],
        "toc_open": bool(cfg["toc_open"]),
        "placeholder": cfg["note_placeholder"],
    }
    own, css = c.root / "page.html", c.root / "page.css"
    fill = {
        "TITLE": esc(cfg["title"]),
        "INTRO": intro(c, cfg, chs, len(videos), total),
        "accent": cfg["accent"],
        "bg": cfg["bg"],
        "width": str(int(cfg["width"])),
        "CSS": css.read_text(encoding="utf-8") + "\n" if css.exists() else "",
        "DATA": json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
    }
    tpl = (own if own.exists() else ASSETS / "page.html").read_text(encoding="utf-8")
    page = re.sub(r"\{\{(" + "|".join(fill) + r")\}\}", lambda m: fill[m[1]], tpl)
    if to:
        to.write_text(page, encoding="utf-8")
        return to, data
    dst = c.out / (
        "視聴と感想_下書き.html"
        if draft and lost
        else "視聴と感想_本文なし.html"
        if share
        else NAME
    )
    dst.write_text(page, encoding="utf-8")
    print(
        f"視聴ページ: {len(chs)} 章、動画 {len(videos)} 本"
        + (f"({hm(total)})" if videos else "")
        + f"、場面 {sum(len(x['video']) for x in chs)}、原典の本文 {sum(len(x['book']) for x in chs)} か所 → {dst}"
    )
    if dst.name == NAME and (c.out / OLD_NAME).exists():
        print(
            f"注意: output/ に、前の名前のページ({OLD_NAME})が残っている。感想を書いてあれば「感想DL」で保存してから消す(消してよいかはユーザーに尋ねる)"
        )
    known = {c.video_name(d) for d in c.chapters}
    if stale := sorted(f.name for f in c.out.glob("*.mp4") if f.name not in known):
        print(
            "注意: output/ に、いまの章立てにない動画がある(消してよいかはユーザーに尋ねる): "
            + "、".join(stale)
        )
    return dst
