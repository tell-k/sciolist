"""スライドのデザイン。course.yaml の design から、digesta のスタイルのフォルダ(styles/sciolist/)を作る"""

import json
import re
import shutil
import sys

from . import text
from .common import ASSETS, die, digesta_dir, plain, read_yaml

VAR = '"NotoSansJP[wght].ttf"'
SUBS = f"  NotoSansJP-Bold.ttf: [notosansjp, Noto Sans JP, 700, {VAR}]"  # 字幕
FONTS = {
    "bizud": (
        "BIZ UDPGothic",
        [
            "  BIZUDPGothic-Regular.ttf: [bizudpgothic, BIZ UDPGothic, 400]",
            "  BIZUDPGothic-Bold.ttf: [bizudpgothic, BIZ UDPGothic, 700]",
            SUBS,
        ],
    ),
    "noto": (
        "Noto Sans JP",
        [f"  NotoSansJP-Regular.ttf: [notosansjp, Noto Sans JP, 400, {VAR}]", SUBS],
    ),
    "zenmaru": (
        "Zen Maru Gothic",
        [
            "  ZenMaruGothic-Regular.ttf: [zenmarugothic, Zen Maru Gothic, 400]",
            "  ZenMaruGothic-Bold.ttf: [zenmarugothic, Zen Maru Gothic, 700]",
            SUBS,
        ],
    ),
}
PALETTE = {
    "coral": "#c9362b",
    "magenta": "#a8326f",
    "orange": "#c2560c",
    "teal": "#0f766e",
    "blue": "#0b4ea2",
    "sky": "#1f7ab8",
    "navy": "#1e285a",
    "purple": "#57399a",
    "green": "#1f7f3c",
    "yellow": "#946c00",
}
KEYS = {
    "accent",
    "sub",
    "ink",
    "alert",
    "muted",
    "faint",
    "line",
    "dash",
    "mark",
    "tint",
    "pale",
    "font",
    "radius",
    "palette",
    "style",
}


def rgb(h):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(h)):
        die(f"design の色は #rrggbb で書く(いまは {h!r})")
    return [int(h[i : i + 2], 16) for i in (1, 3, 5)]


def mix(h, k, to="#ffffff"):
    """h を to に k(0〜1)だけ寄せた色"""
    return "#" + "".join(f"{round(a + (b - a) * k):02x}" for a, b in zip(rgb(h), rgb(to)))


def contrast(a, b):
    def lum(h):
        r, g, bl = (
            (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4)
            for x in (v / 255 for v in rgb(h))
        )
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl

    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def tokens(cfg):
    """design の設定 → 色・書体・角の丸み。書いていない色は、主色と文字の色から決める"""
    if unknown := set(cfg) - KEYS:
        die(
            f"design に知らない項目がある: {', '.join(sorted(unknown))}({' / '.join(sorted(KEYS))})"
        )
    acc, ink = cfg.get("accent", "#2457a6"), cfg.get("ink", "#1b2340")
    t = {
        "accent": acc,
        "ink": ink,
        "sub": mix(acc, 0.55, "#0a0f24"),
        "alert": "#d83320",
        "muted": mix(ink, 0.25),
        "faint": mix(ink, 0.5),
        "line": mix(acc, 0.75),
        "dash": mix(ink, 0.87),
        "mark": mix(acc, 0.8),
        "tint": mix(acc, 0.86),
        "pale": mix(acc, 0.94),
    }
    t |= {k: cfg[k] for k in t if k in cfg}
    for v in t.values():
        rgb(v)
    font = cfg.get("font", "bizud")
    if font not in FONTS:
        die(f"design の font は {' / '.join(FONTS)} のどれか(いまは {font!r})")
    r = int(cfg.get("radius", 6))
    pal = {**PALETTE, "blue": acc, **(cfg.get("palette") or {})}
    warn = [
        f"{name} {c} は、白い字を載せると読みにくい(コントラスト比 {contrast(c, '#ffffff'):.1f}。4.5 以上が目安)"
        for name, c in [("accent", acc), *((k, v) for k, v in pal.items() if v != acc)]
        if contrast(c, "#ffffff") < 4.5
    ]
    return {
        **t,
        "font": FONTS[font][0],
        "FONTS": "\n".join(FONTS[font][1]),
        "r1": max(r - 2, 0),
        "r2": r,
        "PAL": json.dumps({k: {"hex": c, "tint": mix(c, 0.88)} for k, c in pal.items()}),
        "THEME": json.dumps({"font": FONTS[font][0], **{k: t[k] for k in ("ink", "tint", "mark")}}),
    }, list(dict.fromkeys(warn))


def style(c, cfg=None, where=None):
    """スタイルを書き出し、(digesta に渡す設定, 部品の js の名前) を返す"""
    cfg = {**(c.cfg.get("design") or {}), **(cfg or {})}
    name = cfg.get("style", "sciolist")
    if name != "sciolist":  # digesta に同梱のスタイルか、教材の styles/ に置いた自作のスタイル
        dirs = [c.root / "styles" / name, digesta_dir() / "assets/styles" / name]
        d = next((x for x in dirs if (x / "style.yaml").exists()), None)
        if not d:
            die(f"design の style {name!r} がない(探した場所: {', '.join(map(str, dirs))})")
        js = [p.name for p in sorted(d.glob("*.js"), key=lambda p: p.name != "rough.js")]
        return {"style": name, "styles_path": "styles"}, js
    t, warn = tokens(cfg)
    for x in warn:
        print("注意:", x)
    dst = where or c.root / "styles/sciolist"
    for f in (ASSETS / "style").iterdir():
        text.put(
            dst / f.name,
            re.sub(r"\{\{(\w+)\}\}", lambda m: str(t[m[1]]), f.read_text(encoding="utf-8")),
        )
    return {"style": "sciolist", "styles_path": str(dst.parent.relative_to(c.root))}, ["pict.js"]


# ---------- 見本 ----------
SAMPLE = {
    "n": 0,
    "kind": "chapter",
    "label": "第1章",
    "title": "見本の章の題名",
    "part": "デザインの見本",
    "source": [],
    "summary": "見本",
    "opening": "見本です。",
    "sections": [
        {
            "title": "セクションの題名",
            "short": "セクション",
            "sub": "資料 1.1〜1.3",
            "color": "blue",
            "deco": ["doc"],
            "say": "見本です。",
            "topics": [
                {
                    "title": "話題の名前",
                    "icons": ["doc"],
                    "slides": [
                        {
                            "heading": "見出しは言いたいことを<mark>一言</mark>で",
                            "points": [
                                "箇条書きは 4 つまで",
                                "1 つは 34 字まで",
                                "くわしい説明はナレーションで話す",
                            ],
                            "note": "下に出る注記",
                            "say": "見本のナレーションです。",
                        },
                        {
                            "apply": True,
                            "heading": "置き換えの<mark>スライド</mark>",
                            "points": [
                                "左上の札で、資料の内容と区別する",
                                "読み手の仕事の言葉で書く",
                            ],
                            "say": "見本のナレーションです。",
                        },
                        {
                            "layout": "flow",
                            "heading": "手順や流れ",
                            "steps": [
                                {"t": "集める", "d": "資料を読む"},
                                {"t": "分ける", "d": "章に分ける"},
                                {"t": "伝える", "d": "動画にする"},
                            ],
                            "say": "見本のナレーションです。",
                        },
                        {
                            "layout": "table",
                            "heading": "比べる表",
                            "cols": ["項目", "案 A", "案 B"],
                            "rows": [
                                ["費用", "低い", "高い"],
                                ["早さ", "ふつう", "早い"],
                            ],
                            "say": "見本のナレーションです。",
                        },
                    ],
                }
            ],
        }
    ],
    "recap": {
        "say": "見本です。",
        "items": [
            {"icon": "doc", "text": "おさらいの<mark>1つ目</mark>", "sub": "補足の文"},
            {
                "icon": "check",
                "text": "おさらいの<mark>2つ目</mark>",
                "sub": "補足の文",
            },
            {"icon": "flag", "text": "おさらいの<mark>3つ目</mark>", "sub": "補足の文"},
        ],
    },
    "quiz": [
        {
            "q": "クイズの問題文はここに出る。正しいのはどれ?",
            "choices": ["1 つ目の選択肢", "2 つ目の選択肢", "3 つ目の選択肢"],
            "answer": 2,
            "why": "短い解説がここに出る。",
        }
    ],
    "outro_say": "見本です。",
    "outro_bye": "章の内容に触れた、<br><mark>締めの一言</mark>",
}


def preview(c, name, cfg):
    """見本を 1 枚に並べて work/preview/<name>.png に出す。音声は作らない"""
    from PIL import Image, ImageDraw, ImageFont

    sys.path.insert(0, str(digesta_dir() / "scripts"))
    from digestlib.browser import browser, new_page
    from digestlib.common import Ep
    from digestlib.prepare import sync_lib

    base = c.work / "preview"
    conf, js = style(c, cfg, base / name / "styles/sciolist")
    full = {**(c.cfg.get("design") or {}), **(cfg or {})}
    # 見本は、原稿のある章があればその章で、なければ決まった見本で描く
    real = next(
        (x for x in c.chapters if x["written"] and x["kind"] == "chapter" and text.check(c, x)[4]),
        None,
    )
    if real:
        root = text.write(c, real, conf, js)
        dd = text.prepare(c, real)
    else:
        s = dict(SAMPLE)
        first = next((x for x in c.chapters if x["kind"] == "chapter"), None)
        if first and first["source"] and (c.work / "sources" / first["source"][0]["id"]).exists():
            s |= {k: first[k] for k in ("title", "label", "source")} | {
                "part": first.get("part", "")
            }
        root = text.write(c, s, conf, js, root=c.root / ".preview")
        dd = text.prepare(c, s)
    try:
        ep = Ep(root)
        ep.work.mkdir(exist_ok=True)
        sync_lib(ep)
        ncut = read_yaml(ep.digest / "cuts.yaml")
        p, b, _ = browser()
        shots = []
        try:
            pg = new_page(b)

            def card(hash_, ms=None):
                pg.goto("about:blank")
                pg.goto((ep.lib / "cards.html").as_uri() + "#" + hash_)
                pg.wait_for_function("window.READY === true")
                pg.evaluate("(ms) => seek(ms ?? END)", ms)
                f = base / f".{len(shots)}.png"
                pg.screenshot(path=str(f))
                shots.append(f)

            def slide(ch, t, s):
                sp = new_page(b, 1344, 756)
                sl = ncut[ch - 1]["topics"][t]["slides"][s]
                src = ep.digest / sl["html"] if sl.get("html") else ep.lib / "slide.html"
                sp.goto(src.as_uri() + f"#ch={ch}&topic={t}&s={s}&nd=6")
                sp.wait_for_function(
                    "document.fonts.status === 'loaded' && document.getElementById('s').children.length > 0"
                )
                sp.evaluate(
                    "async () => { await document.fonts.ready; await window.PREPARE?.(); for (const a of document.getAnimations()) { a.pause(); a.currentTime = 3000; } }"
                )
                f = base / f".{len(shots)}.png"
                sp.screenshot(path=str(f))
                sp.close()
                pg.goto("about:blank")
                pg.goto((ep.lib / "frame.html").as_uri() + f"#ch={ch}&topic={t}")
                pg.wait_for_function("window.READY === true")
                fr = base / ".frame.png"
                pg.screenshot(path=str(fr), omit_background=True)
                im = Image.new("RGB", (1920, 1080), "#fff")
                im.paste(Image.open(f), (44, 104))
                top = Image.open(fr).convert("RGBA")
                im.paste(top, (0, 0), top)
                im.save(f)
                shots.append(f)

            card("id=thumb")
            card("id=opening&nd=12", 3000)
            card("id=opening&nd=12")
            card("id=chapter&ch=1&nd=4")
            seen = set()
            nq = len(dd["sections"]) + 1
            for ci, sec in enumerate(dd["sections"], 1):
                for t, tp in enumerate(sec["topics"]):
                    for k, x in enumerate(tp["slides"]):
                        kind = (
                            (x.get("layout") or "text")
                            + ("*" if x.get("label") else "")
                            + ("+図" if x.get("figs") else "")
                        )
                        if kind not in seen and len(seen) < 5:
                            seen.add(kind)
                            slide(ci, t, k)
            if dd.get("quiz"):
                slide(nq, 0, 1)
                slide(nq, 0, 2)
            if dd.get("recap"):
                card(f"id=recap&ch={nq - 1}&nd=8")
            card("id=outro&nd=6")
        finally:
            b.close()
            p.stop()
        w, h, cap = 640, 360, 44
        rows = -(-len(shots) // 3)
        sheet = Image.new("RGB", (w * 3 + 40, cap + rows * (h + 10) + 10), "#6b7280")
        label = ", ".join(f"{k}: {v}" for k, v in full.items() if k != "palette")
        ImageDraw.Draw(sheet).text(
            (14, 10),
            plain(f"{name}   {label}"),
            fill="#fff",
            font=ImageFont.load_default(22),
        )
        for i, f in enumerate(shots):
            sheet.paste(
                Image.open(f).convert("RGB").resize((w, h), Image.LANCZOS),
                (10 + (i % 3) * (w + 10), cap + (i // 3) * (h + 10)),
            )
            f.unlink()
        out = base / f"{name}.png"
        sheet.save(out)
        return out
    finally:
        (base / ".frame.png").unlink(missing_ok=True)
        if not real:
            shutil.rmtree(root, ignore_errors=True)
