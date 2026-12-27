"""渡されたファイル・フォルダ・URL を見分けて sources/ に写し、course.yaml の sources に書く内容を出す"""
import filecmp, re, shutil
from pathlib import Path

import yaml

from .common import die, read_yaml

KINDS = {"pdf": {".pdf"}, "office": {".pptx", ".ppt", ".odp", ".docx", ".doc", ".odt", ".rtf"}}


def kind_of(f):
    return next((k for k, exts in KINDS.items() if f.suffix.lower() in exts), None)


def natural(f):
    """2.png を 10.png より前に並べる"""
    return [(0, int(x), "") if x.isdecimal() else (1, 0, x.lower()) for x in re.split(r"(\d+)", str(f)) if x]


def files_in(p):
    if not p.is_dir():
        return [p]
    return sorted((f for f in p.rglob("*") if f.is_file() and not any(x.startswith((".", "~$")) for x in f.relative_to(p).parts)), key=natural)


def put(src, dst):
    """src を dst に写す。中身の違うファイルがもうあれば止める"""
    if dst.exists():
        if not filecmp.cmp(src, dst, shallow=False):
            die(f"{dst} に、中身の違うファイルがもうある。名前を変えて渡す")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def add(root, items):
    root = Path(root).expanduser().resolve()
    if not (root / "course.yaml").exists():
        die(f"{root / 'course.yaml'} がない。先に init を実行する")
    have = {k: v for k, v in (read_yaml(root / "course.yaml").get("sources") or {}).items() if v.get("path") or v.get("url")}
    found, skipped = [], []  # [(種類, 名前のもと, ファイルか URL)]
    for x in items:
        if re.match(r"https?://", x):
            if x.lower().split("?")[0].endswith(".pdf"):
                die(f"PDF の URL は、先に手元に取ってから渡す(取ったあと、sources の url にこの URL を書く): {x}")
            found.append(("web", "", x))
            continue
        p = Path(x).expanduser().resolve()
        if not p.exists():
            die(f"ない: {p}")
        for f in files_in(p):
            if kind := kind_of(f):
                found.append((kind, f.stem, f))
            else:
                skipped.append(f)
    if not found:
        die("取り込めるものがない" + (": " + "、".join(f.name for f in skipped) if skipped else ""))
    if have:
        print(f"いまある資料: {', '.join(have)}")
    known = {v.get("path") or v.get("url") for v in have.values()}
    again = [x for k, _, x in found if (x if k == "web" else f"sources/{x.name}") in known]
    found = [f for f in found if f[2] not in again]
    for x in again:  # 直した資料を渡し直したときは put が止める
        if not isinstance(x, str):
            put(x, root / "sources" / x.name)
        print(f"もう入っている: {x if isinstance(x, str) else x.name}")
    if not found:
        return
    out, used = {}, set(have)
    for i, (kind, stem, x) in enumerate(found, 1):
        sid = "main" if len(found) == 1 and not have else stem if re.fullmatch(r"[A-Za-z0-9_-]+", stem) else f"s{i + len(have)}"
        base, n = sid, 2
        while sid in used:
            sid, n = f"{base}-{n}", n + 1
        used.add(sid)
        if kind == "web":
            out[sid] = {"type": kind, "url": x}
        else:
            put(x, root / "sources" / x.name)
            out[sid] = {"type": kind, "path": f"sources/{x.name}"}
        out[sid] |= {"title": stem, "cite": "", "terms": "", "embed_text": True}
    print(f"資料 {len(out)} 個。course.yaml の sources に次を書き、title、cite、terms を埋める:\n")
    print(yaml.safe_dump({"sources": out}, allow_unicode=True, sort_keys=False, width=1000))
    if skipped:
        print("飛ばした(対応していない種類): " + "、".join(f.name for f in skipped))
