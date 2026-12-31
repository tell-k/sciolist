"""資料を取り込む。PDF も Web ページも、同じ形の source.json にする

work/sources/<名前>/source.json:
  units  本文のまとまり [{n, label, link, head, y, blocks: [段落 か {t: 表, h: 1 行目が見出しか}]}]。PDF は 1 ページ、Web は 1 見出し
  figs   図 {番号: {unit, title, image}}
PDF と Web ページのほかの種類は、どちらかの形にしてから読む(FORMS)。source.json の type には、読んだときの形が入る
"""

import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime

from . import textdoc
from .common import IMAGES, die, natural

CAPTION = re.compile(
    r"^(?:図表?|Figure|Fig\.?)\s*(\d+(?:[.\-–]\d+)*)\s*[:.：．]?\s*(.*)$", re.IGNORECASE
)
ITEM_HEAD = re.compile(
    r"^(\d+\.(\d+\.?)* ?\S|第 ?\d+ ?[章部節編]|[表図] ?\d+|[\uf000-\uf0ff•・●○◆■▪]|\d{1,2} (?=[^\d\s])|[①-⑳]|\[\d+\]|コラム[::])"
)


OCR_LOW = 80  # OCR の信頼度(0〜100)の平均がこれより低いページは、画像を見て書き起こし直す
OCR_BAD = 50  # これより低いページは、読めていないとみなして、OCR の結果を本文に使わない
OCR_ASK = 30  # 書き起こし直すページがこれより多いときは、始める前にユーザーに尋ねる
# 言語 → ページの読み方(--psm)。3 = 自動、5 = 縦書きの 1 つのまとまり
OCR_LANGS = {"jpn": "3", "jpn_vert": "5"}

# course.yaml の type → 読むときの形
FORMS = {"pdf": "pdf", "office": "pdf", "image": "pdf", "web": "web", "text": "web"}


def folder(c, sid):
    return c.work / "sources" / sid


def form(cfg):
    return FORMS.get(cfg.get("type"))


def paged(c, sid):
    """ページのある資料の設定。PDF に変えて読む種類なら、path を変えたあとの PDF にする"""
    cfg = c.sources[sid]
    return (
        cfg
        if cfg["type"] == "pdf"
        else {**cfg, "path": str((folder(c, sid) / "doc.pdf").relative_to(c.root))}
    )


def viewed(c, sid):
    """視聴ページから開く原典(渡された PDF か、PDF や HTML に変えたもの)の場所"""
    if form(c.sources[sid]) == "pdf":
        return c.root / paged(c, sid)["path"]
    return folder(c, sid) / "doc.html"


def credit(c, cfg):
    return cfg.get("cite") or f"出典: {cfg.get('title') or c.title}"


def block_text(b):
    """本文のまとまり(段落か表)を文字にする"""
    return b["p"] if "p" in b else "\n".join("| " + " | ".join(r) + " |" for r in b["t"])


def norm(s):
    return re.sub(r"\s", "", s or "")


def load(c, sid):
    f = folder(c, sid) / "source.json"
    if not f.exists():
        die(f"資料 {sid} をまだ取り込んでいない(sciolist.py ingest)")
    return json.loads(f.read_text(encoding="utf-8"))


# ---------- 文字の整え ----------
def width(s):
    return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.5 for c in s)


def clean(s):
    # PDF から取り出した字のうち、部首の字(⾧ など)だけを普通の漢字に直す
    s = "".join(unicodedata.normalize("NFKC", c) if "\u2e80" <= c <= "\u2fdf" else c for c in s)
    return re.sub(r"[ \t\u3000]+", " ", re.sub(r"[\uf000-\uf0ff]", "・", s)).strip()


def join(lines):
    """折り返しでできた行をつなぐ。全角と半角の間の空白は取り、続けて打った語で検索に当たるようにする"""
    out = ""
    for s in filter(None, map(clean, lines)):
        out += (" " if out and out[-1].isascii() and s[0].isascii() and out[-1] != "-" else "") + s
    out = re.sub(r"(?<=[^\x00-\x7f]) (?=[\x21-\x7e])|(?<=[\x21-\x7e]) (?=[^\x00-\x7f])", "", out)
    return re.sub(r"^(\d+(?:\.\d+)+\.?|\d+\.|第\d+[章部節編]|[表図]\d+)(?=\S)", r"\1 ", out)


# ---------- PDF ----------
def pdf_page(page):
    """ページの中身を上から順に [{l: 行, y, s: 字の大きさ} か {t: 表}] で返す"""
    # 見出しの塗りつぶしの縁を罫線と数えると列が割れるので、細い四角(罫線)だけを見る
    page = page.filter(lambda o: o["object_type"] != "rect" or min(o["width"], o["height"]) < 2)
    ts = [t for t in page.find_tables() if len(t.rows) <= 40]
    # 入れ子の表は外側だけを使う
    ts = [
        t
        for t in ts
        if not any(
            o is not t
            and o.bbox[0] <= t.bbox[0]
            and o.bbox[1] <= t.bbox[1]
            and o.bbox[2] >= t.bbox[2]
            and o.bbox[3] >= t.bbox[3]
            for o in ts
        )
    ]
    grids = []
    for t in ts:
        rows = [[(c or "").strip() for c in r] for r in t.extract(x_tolerance=2, y_tolerance=3)]
        keep = [i for i in range(len(rows[0])) if any(r[i] for r in rows)]
        g = [[r[i] for i in keep] for r in rows if any(r)]
        if len(keep) >= 2:  # 1 列のものは、囲みの飾りとみなして文章として読む
            grids.append((t.bbox, g))

    def outside(o):
        x, y = (o["x0"] + o["x1"]) / 2, (o["top"] + o["bottom"]) / 2
        return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b, _ in grids)

    text = page.filter(lambda o: o["object_type"] != "char" or outside(o))
    items = [
        (
            ln["top"],
            {
                "l": ln["text"],
                "y": round(ln["top"] / float(page.height), 4),
                "s": round(max(c["size"] for c in ln["chars"]), 1),
            },
        )
        for ln in text.extract_text_lines(x_tolerance=2)
    ]
    items += [(b[1], {"t": g}) for b, g in grids]
    return [x for _, x in sorted(items, key=lambda i: i[0])]


# ---------- OCR(文字の入っていないページ) ----------
def ocr_missing():
    """tesseract と日本語(横、縦)のデータがあれば None。なければ、足りないものの説明"""
    exe = shutil.which("tesseract")
    langs = (
        subprocess.run(
            [exe, "--list-langs"], check=False, capture_output=True, text=True
        ).stdout.split()
        if exe
        else []
    )
    lost = [x for x in OCR_LANGS if x not in langs]
    if exe and not lost:
        return None
    return (
        ("tesseract がない" if not exe else f"tesseract の言語データがない: {', '.join(lost)}")
        + "(macOS: brew install tesseract tesseract-lang、Ubuntu: apt-get install tesseract-ocr tesseract-ocr-jpn tesseract-ocr-jpn-vert)"
    )


def ocr_read(tsv, height):
    """tesseract の TSV → (段落 [{p, y}], 信頼度の平均, 字数)。信頼度は字数で重みを付ける"""
    pars, total, chars = {}, 0.0, 0
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) < 12 or not (w := f[11].strip()) or float(f[10]) < 0:
            continue
        lines = pars.setdefault((int(f[2]), int(f[3])), {"y": int(f[7]), "lines": {}})
        lines["lines"].setdefault(int(f[4]), []).append(w)
        total, chars = total + float(f[10]) * len(w), chars + len(w)
    blocks = []
    for par in pars.values():
        # 日本語の字の間に入る空白を取る
        text = re.sub(
            r"(?<=[^\x00-\x7f]) +(?=[^\x00-\x7f])",
            "",
            join(" ".join(words) for words in par["lines"].values()),
        )
        blocks.append({"p": text, "y": round(par["y"] / height, 4)})
    return blocks, (total / chars if chars else 0), chars


def ocr_page(page, cache, key):
    """ページを画像にして、横書きと縦書きの両方で読み、よく読めたほうを返す。{blocks, conf, vert, key}"""
    f = os.path.join(cache, f"{page.page_number:03d}.json")
    if os.path.exists(f):
        with open(f, encoding="utf-8") as fp:
            got = json.load(fp)
        if got.get("key") == key:
            return got
    im = page.to_image(resolution=300).original.convert("L")
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, "page.png")
        im.save(png)

        def read(lang):
            r = subprocess.run(
                ["tesseract", png, "stdout", "-l", lang, "--psm", OCR_LANGS[lang], "tsv"],
                check=False,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
            return (*ocr_read(r.stdout, im.height), lang)

        with ThreadPoolExecutor() as ex:  # 横書きと縦書きを同時に読む
            blocks, conf, _, lang = max(ex.map(read, OCR_LANGS), key=lambda x: x[1] * x[2])
    got = {"blocks": blocks, "conf": round(conf), "vert": lang == "jpn_vert", "key": key}
    os.makedirs(cache, exist_ok=True)
    with open(f, "w", encoding="utf-8") as fp:
        json.dump(got, fp, ensure_ascii=False)
    return got


def pdf_part(job):
    """何ページかを読む(並列に動かす)。[(ページ, 中身, [(図の番号, 題)], 注意, OCR の結果か None)]
    job の ocr: None = OCR しない / {cache, key} = 文字の入っていないページを OCR する / {missing} = したいが tesseract がない"""
    import pdfplumber

    path, pages, dst, ocr = job
    out = []
    with pdfplumber.open(path) as pdf:
        for i in pages:
            page = pdf.pages[i - 1]
            items, figs, warn, read = pdf_page(page), [], [], None
            used = set()
            for x in items:
                m = CAPTION.match(clean(x.get("l", "")))
                if (
                    not m
                    or len(m[2]) > 60
                    or m[2].startswith(("に", "は", "の", "を", "で", "と", "が", "、", "参照"))
                ):  # 本文の「図 3 に示す」などを除く
                    continue
                y = x["y"] * float(page.height)
                ims = [
                    (min(abs(im["bottom"] - y), abs(im["top"] - y)), k, im)
                    for k, im in enumerate(page.images)
                    if k not in used
                    and im["width"] > page.width * 0.2
                    and im["height"] > page.height * 0.05
                ]
                if not ims:
                    warn.append(
                        f"{i} ページの図 {m[1]} は画像として入っていない(スライドに載せるときは page と box で範囲を指定する)"
                    )
                    continue
                _, k, im = min(ims, key=lambda v: v[0])
                used.add(k)
                box = (
                    max(im["x0"], 0),
                    max(im["top"], 0),
                    min(im["x1"], page.width),
                    min(im["bottom"], page.height),
                )
                page.crop(box).to_image(resolution=250).original.convert("RGB").save(
                    f"{dst}/fig_{m[1]}.png"
                )
                figs.append((m[1], m[2]))
            text = "".join(x.get("l", "") + "".join(map("".join, x.get("t", []))) for x in items)
            if "(cid:" in text:
                warn.append(f"{i} ページに読み取れない字がある(ページの画像を見て確かめる)")
            elif len(text) < 20:
                if ocr and "missing" not in ocr:
                    read = ocr_page(page, ocr["cache"], ocr["key"])
                    read = read if sum(len(b["p"]) for b in read["blocks"]) >= 20 else None
                elif ocr and page.images:
                    read = ocr  # スキャンのページがあるのに、OCR できない
                if not read:
                    warn.append(
                        f"{i} ページはほとんど文字を取り出せない(扉、画像、スキャンのどれか。ページの画像を見て確かめる)"
                    )
            out.append((i, items, figs, warn, read))
    return out


def pdf_blocks(items, wide):
    """ページの中身 → 段落と表。行末まで届いている行は、次の行とつなぐ"""
    out, buf, prev = [], [], None

    def flush():
        if buf:
            out.append({"p": join(b for b, _ in buf), "y": buf[0][1]})
            buf.clear()

    for x in items:
        if "t" in x:
            flush()
            rows = [[join(c.split("\n")) for c in r] for r in x["t"]]
            # 前のページから続く表には見出しの行がない。表の題のすぐ下か、左上が空なら見出しとみなす
            out.append(
                {
                    "t": rows,
                    "h": bool(
                        re.match(r"表 ?\d", out[-1].get("p", "") if out else "") or not rows[0][0]
                    ),
                }
            )
            prev = None
            continue
        s = clean(x["l"])
        if not s:
            continue
        # 前の行が行末まで届いていて、文も大きさも続いているなら、折り返しとみなす
        if not (
            prev
            and width(prev[0]) >= wide
            and prev[0][-1] not in "。.!?"
            and prev[1] == x["s"]
            and not ITEM_HEAD.match(x["l"].strip())
        ):
            flush()
        buf.append((s, x["y"]))
        prev = (s, x["s"])
    flush()
    return out


def ingest_pdf(c, sid, cfg, dst, path=None):
    import pdfplumber

    path = path or source_file(c, sid, cfg)
    with pdfplumber.open(path) as pdf:
        total = len(pdf.pages)
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    size = max(4, -(-total // (workers * 3)))
    ocr = None
    # スキャンした PDF は OCR で本文を作る。画像の資料は、見て書き起こす(transcript)
    if cfg["type"] == "pdf":
        st = path.stat()
        ocr = (
            {"missing": lost}
            if (lost := ocr_missing())
            else {
                "cache": str(c.work / "ocr" / sid),
                "key": f"{st.st_size} {st.st_mtime_ns}",
            }
        )
    jobs = [
        (str(path), list(range(i, min(i + size, total + 1))), str(dst), ocr)
        for i in range(1, total + 1, size)
    ]
    with ProcessPoolExecutor(workers) as ex:
        pages = sorted((x for part in ex.map(pdf_part, jobs) for x in part), key=lambda x: x[0])
    if scans := [i for i, *_, read in pages if read and "missing" in read]:
        die(
            f"資料 {sid} に、文字の入っていないページ(スキャン)が {len(scans)} ページある。OCR で本文を作るのに {ocr['missing']}"  # pyright: ignore[reportOptionalSubscript] missing があるのは、ocr を渡したときだけ
        )
    lines = [width(clean(x["l"])) for _, items, _, _, _ in pages for x in items if "l" in x]
    long = [w for w in lines if w >= 15]
    # 本文の 1 行の字数から、折り返しとみなす長さを決める
    wide = statistics.quantiles(long, n=10)[-1] * 0.88 if len(long) > 20 else 36
    units, figs, warns = [], {}, []
    for i, items, fs, warn, read in pages:
        warns += warn
        if read:  # OCR で読んだページ。紙面のページ番号や見出しは見分けない
            blocks = read["blocks"] if read["conf"] >= OCR_BAD else []
            head = (
                max(blocks, key=lambda b: len(b["p"]) <= 30 and b["y"] < 0.3)["p"][:44]
                if blocks
                else ""
            )
            units.append(
                {
                    "n": i,
                    "label": f"PDF {i}ページ",
                    "link": f"#page={i}",
                    "head": head,
                    "y": 0,
                    "blocks": blocks,
                    "ocr": read["conf"],
                    "vert": read["vert"],
                }
            )
            continue
        no = ""
        if (
            items
            and re.fullmatch(r"[-–\s]*\d+[-–\s]*", items[-1].get("l", ""))
            and items[-1]["y"] > 0.85
        ):  # 紙面のページ番号
            no = re.sub(r"\D", "", items[-1]["l"])
            items = items[:-1]
        big = max(
            (x for x in items if "l" in x and x["y"] < 0.9),
            key=lambda x: x["s"],
            default=None,
        )
        units.append(
            {
                "n": i,
                "label": f"PDF {i}ページ" + (f"(紙面 p.{no})" if no and int(no) != i else ""),
                "link": f"#page={i}",
                "head": clean(big["l"]) if big else "",
                "y": big["y"] if big else 0,
                "blocks": pdf_blocks(items, wide),
            }
        )
        for num, title in fs:
            figs.setdefault(num, {"unit": i, "title": title, "image": f"fig_{num}.png"})
    return units, figs, warns


def source_file(c, sid, cfg):
    path = c.root / (cfg.get("path") or "")
    if not path.is_file():
        die(f"資料 {sid} のファイルがない: {path}")
    return path


# ---------- pptx、docx など ----------
def soffice():
    found = (
        shutil.which("soffice")
        or shutil.which("libreoffice")
        or next(
            filter(os.path.exists, ["/Applications/LibreOffice.app/Contents/MacOS/soffice"]),
            None,
        )
    )
    return found or die(
        "この種類の資料を読むには LibreOffice が要る(macOS: brew install --cask libreoffice、Ubuntu: apt-get install libreoffice-writer libreoffice-impress)。"
        "入れられなければ、PDF に書き出してもらう"
    )


def pptx_extra(path):
    """(表示するスライドの発表者ノートの一覧, 非表示のスライドの番号)。PDF には、非表示のスライドは出ない"""
    from pptx import Presentation

    notes, hidden = [], []
    for i, s in enumerate(Presentation(str(path)).slides, 1):
        if s._element.get("show") in ("0", "false"):
            hidden.append(i)
        else:
            frame = s.notes_slide.notes_text_frame if s.has_notes_slide else None
            notes.append(frame.text.strip() if frame else "")
    return notes, hidden


def bullets(blocks):
    """「•」だけの行を、次の行の頭に付ける"""
    out, mark = [], False
    for b in blocks:
        if re.fullmatch(r"[•・●○■□▪–‣◦]", b.get("p", "")):
            mark = True
            continue
        out.append({**b, "p": "・" + b["p"]} if mark and "p" in b else b)
        mark = False
    return out


def ingest_office(c, sid, cfg, dst):
    path, exe = source_file(c, sid, cfg), soffice()
    with tempfile.TemporaryDirectory() as tmp:
        # 開いている LibreOffice とぶつからないよう、設定の置き場所を分ける
        profile = os.path.join(tmp, "lo")
        try:
            r = subprocess.run(
                [
                    exe,
                    f"-env:UserInstallation=file://{profile}",
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    tmp,
                    str(path),
                ],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
        except subprocess.TimeoutExpired:
            die(f"資料 {sid} を PDF にできない(5 分待っても終わらない): {path}")
        made = os.path.join(tmp, path.stem + ".pdf")
        if not os.path.exists(made):
            die(f"資料 {sid} を PDF にできない: {path}\n{(r.stderr or r.stdout)[-800:]}")
        shutil.move(made, dst / "doc.pdf")
    units, figs, warns = ingest_pdf(c, sid, cfg, dst, dst / "doc.pdf")
    slides = path.suffix.lower() in (".pptx", ".ppt", ".odp")
    for u in units:
        u["label"] = f"スライド {u['n']}" if slides else f"{u['n']}ページ"
        u["blocks"] = bullets(u["blocks"])
    if path.suffix.lower() == ".pptx":
        notes, hidden = pptx_extra(path)
        if hidden:
            warns.append(
                f"非表示のスライドは読まない: {', '.join(map(str, hidden))} 枚目(以後の番号は、その分だけ前にずれる)"
            )
        if not cfg.get("notes", True):
            warns.append("発表者ノートは読んでいない(sources の notes: false)")
        elif any(notes) and len(notes) == len(units):
            for u, n in zip(units, notes):
                u["blocks"] += [
                    {"p": "発表者ノート: " + clean(x) if i == 0 else clean(x), "y": 1}
                    for i, x in enumerate(filter(str.strip, n.splitlines()))
                ]
            warns.append(
                f"発表者ノートを読んだ({sum(map(bool, notes))} 枚)。視聴ページの原典の本文にも入る。入れてよいかをユーザーに尋ね、外すと答えたときだけ sources に notes: false を書く"
            )
        elif any(notes):
            warns.append("発表者ノートは、スライドと枚数が合わないので読んでいない")
    warns.append(
        "PDF に変えたときに、書体や改ページが変わることがある。shot で何ページか見て、崩れていないか確かめる"
    )
    return units, figs, warns


# ---------- 画像 ----------
def frames(path):
    """画像を、向きを直し、透明な所を白にして返す。TIFF は中の全部のページ、ほかは最初の 1 コマ"""
    import pillow_heif
    from PIL import Image, ImageOps, ImageSequence

    pillow_heif.register_heif_opener()
    try:
        with Image.open(path) as im:
            for f in ImageSequence.Iterator(im) if im.format == "TIFF" else [im]:
                f = ImageOps.exif_transpose(f).convert("RGBA")
                f.thumbnail((2600, 2600))
                yield Image.alpha_composite(Image.new("RGBA", f.size, "white"), f).convert("RGB")
    except OSError as e:
        die(f"画像を読めない: {path}({e})")


def ingest_image(c, sid, cfg, dst):
    """1 枚を 1 ページにした PDF を作る。文字は transcript() で入れる"""
    path = c.root / (cfg.get("path") or "")
    files = (
        [path]
        if path.is_file()
        else sorted((f for f in path.glob("*") if f.suffix.lower() in IMAGES), key=natural)
        if cfg.get("path")
        else []
    )
    if not files:
        die(f"資料 {sid} の画像がない: {path}")
    pages = [(f, im) for f in files for im in frames(f)]
    pages[0][1].save(
        dst / "doc.pdf",
        save_all=True,
        append_images=[im for _, im in pages[1:]],
        resolution=200,
        quality=90,
    )
    units = [
        {
            "n": i,
            "label": f"画像 {i}",
            "link": f"#page={i}",
            "head": f.name,
            "y": 0,
            "blocks": [],
        }
        for i, (f, _) in enumerate(pages, 1)
    ]
    return units, {}, []


def transcript(c, sid, units, warns):
    """src/text_<名前>.md に書き起こした文字を、そのページの本文にする。直したあとの注意を返す"""
    f = c.src / f"text_{sid}.md"
    parts = (
        re.split(r"^## +(\d+)[ \t]*$", f.read_text(encoding="utf-8"), flags=re.MULTILINE)
        if f.exists()
        else [""]
    )
    got = {int(n): body for n, body in zip(parts[1::2], parts[2::2])}
    if lost := [n for n in got if not 1 <= n <= len(units)]:
        die(f"{f}: ない番号が書いてある: {lost}(1〜{len(units)})")
    for n, body in got.items():
        blocks, rows, head = [], [], ""
        for line in [*map(str.strip, body.splitlines()), ""]:
            if line.startswith("|"):
                rows.append([x.strip() for x in line.strip("|").split("|")])
                continue
            if rows:
                ruled = len(rows) > 1 and all(re.fullmatch(r":?-+:?", x) for x in rows[1])
                blocks.append({"t": rows[:1] + rows[2:] if ruled else rows, "h": ruled})
                rows = []
            if line:
                head = head or (line.lstrip("# ") if line.startswith("#") else "")
                blocks.append({"p": re.sub(r"^#+ +", "", re.sub(r"^[-*] +", "・", line)), "y": 0})
        units[n - 1] = {k: v for k, v in units[n - 1].items() if k not in ("ocr", "vert")} | {
            "blocks": blocks,
            "head": head or units[n - 1]["head"],
            "typed": True,
        }
    return [
        w for w in warns if not any(w.startswith((f"{n} ページは", f"{n} ページに")) for n in got)
    ], got


def pdf_image(c, cfg, page, dpi=200):
    """PDF の 1 ページを画像にする"""
    import pdfplumber

    with pdfplumber.open(c.root / cfg["path"]) as pdf:
        if not 1 <= page <= len(pdf.pages):
            die(f"PDF に {page} ページはない(全 {len(pdf.pages)} ページ)")
        return pdf.pages[page - 1].to_image(resolution=dpi).original.convert("RGB")


# ---------- Web ----------
WEB_JS = r"""
(opt) => {
  const root = (opt.selector && document.querySelector(opt.selector)) || document.querySelector("article, main, [role=main]") || document.body;
  const skip = "nav, footer, aside, script, style, noscript, template, form, iframe, [aria-hidden=true], [role=navigation]";
  const text = (el) => el.innerText.replace(/[\s\u200b]+/g, " ").trim();
  // どの深さの見出しで区切るか。指定がなければ、3 つ以上になるいちばん浅い深さ
  const count = (d) => [...root.querySelectorAll("h1,h2,h3,h4")].filter((h) => +h.tagName[1] <= d && !h.closest(skip) && text(h)).length;
  const depth = opt.split || [2, 3, 4].find((d) => count(d) >= 3) || 4;
  const units = [{ head: document.title, id: "", el: root, blocks: [] }], figs = [];
  const seen = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const walk = (el) => {
    for (const x of el.children) {
      if (x.matches(skip)) continue;
      const u = units.at(-1), h = /^H([1-6])$/.exec(x.tagName);
      if (h && text(x)) {
        if (+h[1] <= depth) units.push({ head: text(x), id: x.id || x.querySelector("[id]")?.id || x.closest("section[id]")?.id || "", el: x, blocks: [] });
        else u.blocks.push(text(x));
      } else if (x.matches("table")) {
        const rows = [...x.rows].map((r) => [...r.cells].map(text));
        if (rows.length) u.blocks.push({ t: rows, h: !!x.querySelector("th") });
      } else if (x.matches("img, svg, canvas, picture")) {
        const r = x.getBoundingClientRect();
        if (r.width >= 240 && r.height >= 100) {
          const cap = x.closest("figure")?.querySelector("figcaption");
          x.setAttribute("data-fig", figs.length + 1);
          figs.push({ unit: units.length, title: (cap && text(cap)) || x.alt || x.querySelector("img")?.alt || "" });
        }
      } else if (x.matches("p, li, pre, blockquote, dt, dd, figcaption, summary")) {
        const own = text(x);
        if (own && seen(x)) u.blocks.push(own);
        x.querySelectorAll("img, svg").forEach((im) => walk({ children: [im] }));
      } else if (!x.children.length) {
        if (text(x) && seen(x)) u.blocks.push(text(x));
      } else walk(x);
    }
  };
  walk(root);
  const kept = units.filter((u, i) => i || u.blocks.length), old = units.map((u) => kept.indexOf(u) + 1);
  kept.forEach((u, i) => u.el.setAttribute("data-unit", i + 1));
  return { title: document.title, units: kept.map(({ el, ...u }) => u), figs: figs.map((f) => ({ ...f, unit: old[f.unit - 1] || 1 })) };
}
"""


def ingest_text(c, sid, cfg, dst):
    path = source_file(c, sid, cfg)
    more = textdoc.make(path, cfg.get("title") or path.stem, dst / "doc.html")
    units, figs, warns = ingest_web(c, sid, cfg, dst, (dst / "doc.html").as_uri())
    return units, figs, more + warns


def ingest_web(c, sid, cfg, dst, local=None):
    """local: 手元の HTML の場所。リンクは、見出しの印(#…)だけにする"""
    from urllib.parse import quote

    from .common import digesta_dir

    sys.path.insert(0, str(digesta_dir() / "scripts"))
    from digestlib.browser import browser, web_url  # pyright: ignore[reportMissingImports] digesta のフォルダから、実行のときに読む

    url = local or web_url(cfg.get("url"))
    p, b, pg = browser(1200, 882, 1.5)
    try:
        pg.goto(url, wait_until="load", timeout=60000)
        pg.wait_for_timeout(1500)
        # 遅れて読み込まれる画像を出してから、固定表示のヘッダーなどを外す(見出しの画像にかぶるため)
        pg.evaluate("""async () => { for (let y = 0; y < Math.min(document.body.scrollHeight, 60000); y += 800) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); } scrollTo(0, 0);
          for (const el of document.querySelectorAll("body *")) if (["fixed", "sticky"].includes(getComputedStyle(el).position)) el.style.setProperty("position", "static", "important"); }""")
        pg.wait_for_timeout(500)
        got = pg.evaluate(WEB_JS, {"selector": cfg.get("selector"), "split": cfg.get("split")})
        base, units, warns = "" if local else pg.url.split("#")[0], [], []
        for i, u in enumerate(got["units"], 1):
            pg.evaluate(
                "(i) => { const r = document.querySelector(`[data-unit='${i}']`).getBoundingClientRect(); scrollTo(0, scrollY + r.top - 90); }",
                i,
            )
            pg.wait_for_timeout(80)
            box = pg.evaluate(
                "(i) => { const r = document.querySelector(`[data-unit='${i}']`).getBoundingClientRect(); return r.top / innerHeight; }",
                i,
            )
            pg.screenshot(path=str(dst / f"shot_{i}.png"))
            frag = (
                quote(u["id"], safe="")
                if u["id"]
                else ":~:text=" + quote(u["head"][:40], safe="")
                if i > 1
                else ""
            )
            units.append(
                {
                    "n": i,
                    "label": join([u["head"]])[:60],
                    "link": base + (f"#{frag}" if frag else ""),
                    "head": u["head"],
                    "y": round(max(box, 0), 4) if box < 0.95 else 0,
                    "blocks": [{"p": join([x])} if isinstance(x, str) else x for x in u["blocks"]],
                }
            )
        figs = {}
        for k, f in enumerate(got["figs"], 1):
            try:
                pg.locator(f"[data-fig='{k}']").first.screenshot(
                    path=str(dst / f"fig_{k}.png"), timeout=8000
                )
                figs[str(k)] = {**f, "image": f"fig_{k}.png"}
            except Exception as e:  # noqa: BLE001 Playwright の失敗は種類を問わず注意にする
                warns.append(
                    f"図 {k}({f['title'][:20]})を撮れなかった: {str(e).splitlines()[0][:80]}"
                )
        if not local and sum(len(x.get("p", "")) for u in units for x in u["blocks"]) < 200:
            warns.append(
                "本文がほとんど取れていない。sources に selector(本文を囲む要素の CSS セレクタ)を書いて、やり直す"
            )
        return units, figs, warns
    finally:
        b.close()
        p.stop()


# ---------- 入口 ----------
def ingest(c, sid):
    cfg = c.sources[sid]
    kind = form(cfg)
    if not kind:
        die(f"資料 {sid} の type は {' / '.join(FORMS)} のどれか(いまは {cfg.get('type')!r})")
    dst = folder(c, sid)
    tmp = dst.with_name(f".{sid}.new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    units, figs, warns = {
        "pdf": ingest_pdf,
        "office": ingest_office,
        "image": ingest_image,
        "web": ingest_web,
        "text": ingest_text,
    }[cfg["type"]](c, sid, cfg, tmp)
    if kind == "pdf":
        warns, done = transcript(c, sid, units, warns)
        if cfg["type"] == "image" and (rest := [u["n"] for u in units if u["n"] not in done]):
            warns.append(
                f"文字をまだ書き起こしていない画像: {', '.join(map(str, rest))}(src/text_{sid}.md に書いて、もう一度 ingest する。書き方は references/sources.md)"
            )
    if read := [u for u in units if "ocr" in u]:
        if done := [u for u in read if u["blocks"]]:
            warns.append(
                f"OCR で本文を作ったページ: {len(done)} ページ(うち縦書き {sum(u['vert'] for u in done)})。誤りがありうる。視聴ページに、その旨とページ番号が出る"
            )
        if low := [u for u in read if u["ocr"] < OCR_LOW]:
            warns.append(
                f"OCR の信頼度が低いページ({OCR_LOW} 未満。かっこの中が信頼度。{OCR_BAD} 未満は読めていないので、本文に入れていない): "
                + "、".join(f"{u['n']}({u['ocr']})" for u in low)
                + f"\n    → shot で画像を見て src/text_{sid}.md に書き起こし、もう一度 ingest する(書き方は references/sources.md)。"
                + (
                    f"{len(low)} ページあるので、始める前に、枚数と見込みの時間(1 ページ 20〜40 秒)をユーザーに伝えて尋ねる"
                    if len(low) > OCR_ASK
                    else "尋ねずに進めてよい"
                )
            )
    (tmp / "source.json").write_text(
        json.dumps(
            {
                "id": sid,
                "type": kind,
                "fetched": datetime.now().astimezone().isoformat(timespec="seconds"),
                "units": units,
                "figs": figs,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    # 原稿を書くときに読む、まとまりごとの本文
    for u in units:
        body = "\n".join(map(block_text, u["blocks"]))
        (tmp / f"unit_{u['n']:03d}.txt").write_text(f"[{u['label']}]\n{body}\n", encoding="utf-8")
    shutil.rmtree(dst, ignore_errors=True)
    tmp.rename(dst)
    print(
        f"資料 {sid}: {len(units)} {'ページ' if kind == 'pdf' else '見出し'}、表 {sum('t' in b for u in units for b in u['blocks'])} 個、図 {len(figs)} 個 → {dst}"
    )
    for w in warns:
        print("  注意:", w)
    return units, figs


def outline(units, figs):
    """章立てを考えるための一覧"""
    by = {}
    for k, f in figs.items():
        by.setdefault(f["unit"], []).append(k)
    for u in units:
        n = sum(len(b.get("p", "")) for b in u["blocks"])
        print(
            f"  {u['n']:>3}  {u['head'][:44]}  [{n} 字"
            + (f"、図 {', '.join(by[u['n']])}" if u["n"] in by else "")
            + "]"
        )


def span(c, d):
    """章の範囲の本文 [{sid, unit(blocks は範囲内だけ)}]。同じページに 2 つの章があるときは heading / until の行で分ける"""
    out = []
    for s in d["source"]:
        src = load(c, s["id"])
        by = {u["n"]: u for u in src["units"]}
        a, z = s.get("from", 1), s.get("to", s.get("from", len(by)))
        if a not in by or z not in by or a > z:
            die(f"ch{d['n']:02d}: 資料 {s['id']} の範囲 {a}〜{z} がおかしい(1〜{len(by)})")
        for n in range(a, z + 1):
            bs = by[n]["blocks"]
            at = lambda key, bs=bs: next(
                (i for i, b in enumerate(bs) if norm(b.get("p")).startswith(norm(key))),
                None,
            )
            i = at(s["heading"]) if n == a and s.get("heading") else None
            j = at(s["until"]) if n == z and s.get("until") else None
            bs = bs[i or 0 : j]
            if bs:
                out.append({"sid": s["id"], "unit": {**by[n], "blocks": bs}})
    return out


def opening_shot(c, d, dst):
    """動画の冒頭で見せる、章の先頭の画像を dst に置く。(見出しの位置 0〜1, 出典) を返す。資料がなければ None"""
    if not d["source"]:
        return None
    s = d["source"][0]
    cfg, src = c.sources[s["id"]], load(c, s["id"])
    u = next(x for x in src["units"] if x["n"] == s.get("from", 1))
    dst.parent.mkdir(parents=True, exist_ok=True)
    cite = credit(c, cfg)
    if src["type"] == "web":
        shutil.copy(folder(c, s["id"]) / f"shot_{u['n']}.png", dst)
        return (u["y"] if u["n"] > 1 else 0), cite
    y = u["y"]
    if s.get("heading"):
        key = norm(s["heading"])
        y = next((b["y"] for b in u["blocks"] if norm(b.get("p")).startswith(key)), y)
    im = pdf_image(c, paged(c, s["id"]), u["n"])
    h = min(im.width * 0.735, im.height)  # 表紙の枠の縦横の比に合わせる
    top = min(max(y * im.height - h * 0.2, 0), im.height - h)
    im.crop((0, int(top), im.width, int(top + h))).save(dst)
    return (
        round((y * im.height - top) / h, 4) if d["kind"] != "overview" else 0
    ), f"{cite} {u['label']}"
