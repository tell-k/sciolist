"""成果物を 1 つの zip にまとめる。本人用は、動画、視聴ページ、元資料の全部。配布用(--share)は、元資料と本文を除く"""

import zipfile

from . import ingest, page
from .common import die

MIN_WEB = 100  # Web の資料の本文がこれより短いときは、取得の失敗とみなす


def web_text(c, sid):
    """Web の資料の (取得した本文と元の URL の Markdown, 本文の字数)。まだ取り込んでいなければ None"""
    if not (ingest.folder(c, sid) / "source.json").exists():
        return None
    src, cfg = ingest.load(c, sid), c.sources[sid]
    head = [
        f"# {cfg.get('title') or sid}",
        "",
        f"- 元の URL: {cfg.get('url')}",
        f"- 取得した日時: {src.get('fetched') or '記録なし'}",
        "",
    ]
    body = []
    for u in src["units"]:
        body += [f"## {u['head']}", ""]
        for b in u["blocks"]:
            body += [ingest.block_text(b), ""]
    return "\n".join(head + body), sum(len(x) for part in body for x in part.splitlines())


def originals(c, sid):
    """渡された元資料のファイル [(zip の中の名前, 場所)]。PDF は視聴ページのリンク先として 1 番上に、ほかは sources/ の下に置く"""
    cfg = c.sources[sid]
    path = c.root / str(cfg.get("path") or "")
    if cfg["type"] == "pdf":
        return [(page.source_names(c)[sid], path)]
    # 画像のフォルダと、文書と一緒に写した画像(sources/<名前>/ の下)は、フォルダごと入れる
    folder = path if path.is_dir() else path.parent if path.parent.name == sid else None
    files = (
        sorted(f for f in folder.rglob("*") if f.is_file() and not f.name.startswith("."))
        if folder
        else [path]
    )
    return [(f.relative_to(c.root).as_posix(), f) for f in files]


def collect(c):
    """本人用の zip に入れる元資料 → ({zip の中の名前: 場所か文字列}, 足りないもの, 外したもの)"""
    files, lost, left = {}, [], []
    names = page.source_names(c)
    for sid, cfg in c.sources.items():
        if rec := page.omitted(cfg, "file"):
            left.append(
                f"資料 {sid} の元資料は入れない(ユーザーが {rec['date']} に外すと答えた。理由: {rec['reason']})"
            )
            continue
        if cfg["type"] == "web":
            got = web_text(c, sid)
            if not got or got[1] < MIN_WEB:
                lost.append(
                    f"資料 {sid}: Web から取得した本文が{'空か、極端に短い' if got else 'ない(ingest していない)'}: {cfg.get('url')}"
                )
            else:
                files[f"sources/原典_{sid}.md"] = got[0]
            continue
        for name, f in originals(c, sid):
            if f.is_file():
                files[name] = f
            else:
                lost.append(f"資料 {sid}: 元資料のファイルがない: {f}")
        if cfg["type"] != "pdf":  # 視聴ページのリンク先(PDF か HTML に変えたもの)
            made = ingest.viewed(c, sid)
            if made.is_file():
                files[names[sid]] = made
            else:
                lost.append(f"資料 {sid}: 視聴ページから開く原典がない(ingest していない): {made}")
    return files, lost, left


def missing(dst, want):
    """できた zip を読み直して、入っているはずなのにない名前を返す"""
    with zipfile.ZipFile(dst) as z:
        have = set(z.namelist())
    return [x for x in want if x not in have]


def pack(c, share=False):
    cfg = page.config(c)
    top = c.root.name
    if share:
        html = page.make(c, share=True)
        files, problems, left = {}, [], ["配布用: 元資料と原典の本文は入れない"]
    else:
        html, _ = page.make(c, to=c.out / page.NAME)
        files, problems, left = collect(c)
        problems += page.book_problems(c, cfg)
        for sid, s in c.sources.items():
            if not page.embeds(s):
                rec = page.omitted(s, "text")
                left.append(
                    f"資料 {sid} の本文は視聴ページに入れない("
                    + (
                        f"ユーザーが {rec['date']} に外すと答えた。理由: {rec['reason']}"
                        if rec
                        else "course.yaml の embed_text: false"
                    )
                    + ")"
                )
        if "book" not in cfg["scripts"]:
            left.append(
                "原典の本文は視聴ページに入れない(course.yaml の page.scripts に book がない)"
            )
    if problems:
        die(
            "zip を作れない。元資料か本文が足りない:\n"
            + "\n".join(f"  - {x}" for x in problems)
            + "\n資料を置き直すか、ingest をやり直す。外してよいのは、ユーザーが外すと答えたときだけ(course.yaml の sources の omit に、日付と理由を書く)"
        )
    files |= {"index.html": html} | {c.video_name(d): c.out / c.video_name(d) for d in c.chapters}
    dst = c.out / (f"{top}_配布用.zip" if share else f"{top}.zip")
    with zipfile.ZipFile(dst, "w") as z:
        for name, f in files.items():
            small = zipfile.ZIP_STORED if name.endswith(".mp4") else zipfile.ZIP_DEFLATED
            if isinstance(f, str):
                z.writestr(f"{top}/{name}", f, small)
            else:
                z.write(f.resolve(), f"{top}/{name}", small)
    if lost := missing(dst, [f"{top}/{x}" for x in files]):
        dst.unlink()
        die("zip に入っていないものがある: " + "、".join(lost))
    videos = sum(x.endswith(".mp4") for x in files)
    kinds = {"動画": videos, "視聴ページ": 1, "元資料と原典": len(files) - 1 - videos}
    print(
        f"{'配布用' if share else '本人用'}の zip: "
        + "、".join(f"{k} {v}" for k, v in kinds.items())
        + f"({dst.stat().st_size / 1e6:.1f} MB) → {dst}"
    )
    for x in left:
        print(f"  {x}")
    return dst
