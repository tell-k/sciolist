"""渡されたファイル・フォルダ・URL を見分けて sources/ に写し、course.yaml の sources に書く内容を出す"""

import filecmp, re, shutil
from pathlib import Path

import yaml

from . import textdoc
from .common import IMAGES, die, natural, read_yaml

KINDS = {
    "pdf": {".pdf"},
    "office": {".pptx", ".ppt", ".odp", ".docx", ".doc", ".odt", ".rtf"},
    "text": {*textdoc.MD, ".txt"},
    "image": IMAGES,
}


def kind_of(f):
    return next((k for k, exts in KINDS.items() if f.suffix.lower() in exts), None)


def files_in(p):
    if not p.is_dir():
        return [p]
    return sorted(
        (
            f
            for f in p.rglob("*")
            if f.is_file() and not any(x.startswith((".", "~$")) for x in f.relative_to(p).parts)
        ),
        key=natural,
    )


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
    have = {
        k: v
        for k, v in (read_yaml(root / "course.yaml").get("sources") or {}).items()
        if v.get("path") or v.get("url")
    }
    found, skipped, pictures = [], [], []  # found は [(種類, 名前のもと, ファイルか URL)]
    for x in items:
        if re.match(r"https?://", x):
            if x.lower().split("?")[0].endswith(".pdf"):
                die(
                    f"PDF の URL は、先に手元に取ってから渡す(取ったあと、sources の url にこの URL を書く): {x}"
                )
            found.append(("web", "", x))
            continue
        p = Path(x).expanduser().resolve()
        if not p.exists():
            die(f"ない: {p}")
        files = files_in(p)
        inside = {
            pic for f in files if kind_of(f) == "text" for pic in textdoc.images(f)
        }  # 文書の中で使っている画像は、文書と一緒に写す
        for f in files:
            if f in inside:
                continue
            if (kind := kind_of(f)) == "image":
                pictures.append(f)
            elif kind:
                found.append((kind, f.stem, f))
            else:
                skipped.append(f)
    if not found and not pictures:
        die("取り込めるものがない" + (": " + "、".join(f.name for f in skipped) if skipped else ""))
    if have:
        print(f"いまある資料: {', '.join(have)}")
    known = {v.get("path") or v.get("url") for v in have.values()}
    kept = [
        f
        for x in known
        if (p := root / str(x)).exists()
        for f in (p.iterdir() if p.is_dir() else [p])
        if f.is_file()
    ]
    again = [
        x
        for x in [*(x for _, _, x in found), *pictures]
        if (
            x in known
            if isinstance(x, str)
            else any(f.name == x.name and filecmp.cmp(f, x, shallow=False) for f in kept)
        )
    ]
    found, pictures = (
        [f for f in found if f[2] not in again],
        [f for f in pictures if f not in again],
    )
    for x in again:
        print(f"もう入っている: {x if isinstance(x, str) else x.name}")
    if pictures:  # 画像は、まとめて 1 つの資料にする
        found.append(("image", "images", pictures))
    if not found:
        return
    out, used, placed = {}, set(have), set()
    for i, (kind, stem, x) in enumerate(found, 1):
        sid = (
            "main"
            if len(found) == 1 and not have
            else stem
            if re.fullmatch(r"[A-Za-z0-9_-]+", stem)
            else f"s{i + len(have)}"
        )
        base, n = sid, 2
        while sid in used:
            sid, n = f"{base}-{n}", n + 1
        used.add(sid)
        if kind == "web":
            out[sid] = {"type": kind, "url": x}
        elif kind == "image":
            names = [f.name for f in x]
            for f in x:  # 別のフォルダの同じ名前のものは、フォルダの名前を付けて分ける
                put(
                    f,
                    root
                    / "sources"
                    / sid
                    / (f"{f.parent.name}_{f.name}" if names.count(f.name) > 1 else f.name),
                )
            out[sid] = {"type": kind, "path": f"sources/{sid}"}
            print(
                f"画像 {len(x)} 枚を 1 つの資料にした。ファイル名の順に並ぶ: {'、'.join(names[:8])}"
                + (" …" if len(x) > 8 else "")
            )
        else:
            pics = textdoc.images(x)
            # 画像を使う Markdown と、同じ名前のファイルの 2 つ目からは、フォルダを分ける
            to = f"sources/{sid}/{x.name}" if pics or x.name in placed else f"sources/{x.name}"
            placed.add(x.name)
            put(x, root / to)
            for f in pics:
                put(f, (root / to).parent / f.relative_to(x.parent))
            out[sid] = {"type": kind, "path": to}
        out[sid] |= {"title": stem, "cite": "", "terms": "", "embed_text": True}
    print(f"資料 {len(out)} 個。course.yaml の sources に次を書き、title、cite、terms を埋める:\n")
    print(yaml.safe_dump({"sources": out}, allow_unicode=True, sort_keys=False, width=1000))
    if skipped:
        print("飛ばした(対応していない種類): " + "、".join(f.name for f in skipped))
