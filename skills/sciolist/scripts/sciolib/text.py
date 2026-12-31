"""章の原稿(src/chNN.yaml)から、digesta 用のテキスト(chNN/digest/ の episode.yaml, cuts.yaml, narration.md)を作る"""

import hashlib
import json
import re
import shutil
from typing import Any

from . import ingest
from .common import ASSETS, die, dump, frontmatter, plain

CPS = 5.1  # 等倍のナレーションの速さの目安(字/秒)。実測(2,581 字で 8:57)に合わせた
COUNT = 4.7  # クイズのカウントダウン(ナレーションのないスライド)の長さ(秒)
AZ = "ABCDEF"
PROSE = {"say", "summary", "opening", "say_a", "say_q", "outro_say"}
COLORS = (
    "blue",
    "teal",
    "orange",
    "coral",
    "green",
    "magenta",
    "sky",
    "navy",
    "yellow",
    "purple",
)
LAYOUTS = ("flow", "table")
EXTRA = "原典にはない紹介"


def unfold(o, key=None) -> Any:
    """文章の項目(say など)で、YAML の折り返しが作った全角文字どうしの間の空白を取る"""
    if isinstance(o, dict):
        return {k: unfold(v, k) for k, v in o.items()}
    if isinstance(o, list):
        return [unfold(v, key) for v in o]
    if isinstance(o, str) and key in PROSE:
        return re.sub(r"(?<=[^\x00-\x7f]) +(?=[^\x00-\x7f])", "", " ".join(o.split()))
    return o


def tag(c, x):
    """スライドの左上に出す札。apply は置き換え、ref と extra は「次に読むもの」で、原典が紹介したものかどうか"""
    if x.get("apply"):
        return c.apply.get("label") or "置き換えて考えると"
    if x.get("ref"):
        return f"原典 {'p.' if isinstance(x['ref'], int) else ''}{x['ref']}"
    return EXTRA if x.get("extra") else None


def prepare(c, d):
    """原稿を、設定に合わせて組み替える。スライドに札を付ける。置き換えのスライド(apply: true)は、none なら外す"""
    d = unfold(d)
    on = c.apply.get("mode") != "none"
    secs = []
    for s in d.get("sections") or []:
        tps = []
        for t in s.get("topics") or []:
            sl = [
                {
                    **{k: v for k, v in x.items() if k not in ("apply", "ref", "extra")},
                    **({"label": tag(c, x)} if tag(c, x) else {}),
                }
                for x in t.get("slides") or []
                if on or not x.get("apply")
            ]
            if sl:
                tps.append({**t, "slides": sl})
        if tps:
            secs.append({**s, "topics": tps})
    return {**d, "sections": secs}


# ---------- 図 ----------
def figure(c, d, f):
    """スライドの figs の 1 つ → {題、出典、画像の名前、作り方}
    {n: 図番号}               資料の図。crop: [左, 上, 右, 下] で一部を拡大(0〜1)
    {page: 12, box: [左, 上, 右, 下]}  資料のページの一部(0〜1)
    {img: パス, credit: 出どころ}      用意した画像(教材のフォルダからの相対)
    資料は source: 名前(省略すると、その章の 1 つめの資料)"""
    where = f"ch{d['n']:02d} の図 {json.dumps(f, ensure_ascii=False)}"
    if f.get("img"):
        path = c.root / f["img"]
        if not path.is_file():
            die(f"{where}: 画像がない: {path}")
        made, title, credit, tag = (
            ("file", path),
            f.get("title", ""),
            f.get("credit", ""),
            path.stat().st_mtime_ns,
        )
    else:
        sid = f.get("source") or (d["source"][0]["id"] if d["source"] else None)
        if sid not in c.sources:
            die(f"{where}: どの資料の図か分からない(source に資料の名前を書く)")
        cfg, src = c.sources[sid], ingest.load(c, sid)
        cite = ingest.credit(c, cfg)
        unit = lambda n: next((u["label"] for u in src["units"] if u["n"] == n), "")
        if "n" in f:
            g = src["figs"].get(str(f["n"]))
            if not g:
                die(
                    f"{where}: 資料 {sid} に図 {f['n']} がない(あるのは {', '.join(src['figs']) or 'なし'}。page と box でも指定できる)"
                )
            made, title = (
                ("file", ingest.folder(c, sid) / g["image"], f.get("crop")),
                f.get("title") or g["title"],
            )
            credit = f"{cite}{' 図 ' + str(f['n']) if src['type'] == 'pdf' else ''}{'の一部を拡大' if f.get('crop') else ''}({unit(g['unit'])})"
        elif f.get("page") and f.get("box") and src["type"] == "pdf":
            made, title, credit = (
                ("page", ingest.paged(c, sid), f["page"], f["box"]),
                f.get("title", ""),
                f"{cite}({unit(f['page'])})",
            )
        else:
            die(f"{where}: n(図番号)、page と box(ページのある資料だけ)、img のどれかを書く")
        box = f.get("crop") or f.get("box")
        if box and not (len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            die(f"{where}: 範囲は [左, 上, 右, 下] を 0〜1 で書く")
        tag = ""
    name = (
        "fig_"
        + hashlib.sha256(
            json.dumps([f, str(made), tag], ensure_ascii=False, default=str).encode()
        ).hexdigest()[:10]
        + ".png"
    )
    keep = {k: f[k] for k in ("from", "to") if k in f}
    return {**keep, "title": title, "source": credit, "image": name}, made


def write_figure(c, made, dst):
    from PIL import Image

    if made[0] == "page":
        im, box = ingest.pdf_image(c, made[1], made[2], 300), made[3]
    else:
        im, box = Image.open(made[1]).convert("RGB"), made[2] if len(made) > 2 else None
    if box:
        w, h = im.size
        im = im.crop((int(w * box[0]), int(h * box[1]), int(w * box[2]), int(h * box[3])))
    im.save(dst)


# ---------- 組み立て ----------
def quiz_say_q(i, q):
    return q.get("say_q") or f"第{i}問。{plain(q['q'])} " + "".join(
        f"{AZ[j]}、{plain(x)}。" for j, x in enumerate(q["choices"])
    )


def quiz_say_a(q):
    return f"正解は、{AZ[q['answer'] - 1]}。{q.get('say_a') or plain(q['why'])}"


def build(c, d, media=None):
    """(episode, cuts, {見出し: 原稿}) を返す。d は prepare() 済みの原稿。media に辞書を渡すと、{画像の名前: 作り方} を入れる"""
    media = {} if media is None else media

    def slide(x):
        o = {k: v for k, v in x.items() if k != "say"}
        if o.get("figs"):
            o["layout"] = o.get("layout", "text")
            figs = [figure(c, d, f) for f in o["figs"]]
            media.update({f["image"]: made for f, made in figs})
            o["figs"] = [f for f, _ in figs]
        return {"kind": "html", "html": "slides/x.html", **o} if o.get("layout") else o

    secs, quiz = d["sections"], d.get("quiz") or []
    chapters, cuts, narr = [], [], {"opening": d["opening"]}
    for i, s in enumerate(secs, 1):
        ch = {
            "title": s["title"],
            "short": s.get("short", s["title"]),
            "color": s.get("color", COLORS[(i - 1) % 6]),
            "deco": s.get("deco", ["doc"]),
        }
        if s.get("sub"):
            ch["sub"] = s["sub"]
        narr[f"ch{i}"] = s["say"]
        for t, tp in enumerate(s["topics"], 1):
            narr.update({f"t{i}-{t}.{k}": x["say"] for k, x in enumerate(tp["slides"], 1)})
        if i == len(secs) and d.get("recap"):
            ch["recap_title"] = "重要ポイントのおさらい"
            ch["recap"] = [
                {
                    "icon": r.get("icon", "check"),
                    "text": r["text"],
                    **({"sub": r["sub"]} if r.get("sub") else {}),
                }
                for r in d["recap"]["items"]
            ]
            narr[f"recap{i}"] = d["recap"]["say"]
        chapters.append(ch)
        cuts.append(
            {
                "chapter": i,
                "topics": [
                    {
                        "title": t["title"],
                        "icons": t.get("icons", ["doc"]),
                        "slides": [slide(x) for x in t["slides"]],
                    }
                    for t in s["topics"]
                ],
            }
        )
    if quiz:
        i = len(secs) + 1
        chapters.append(
            {
                "title": "理解度クイズ",
                "short": "クイズ",
                "sub": f"{d['label']}のふりかえり({len(quiz)}問)",
                "color": "purple",
                "deco": ["check", "doc"],
            }
        )
        narr[f"ch{i}"] = (
            f"最後に、理解度クイズです。{len(quiz)}問あります。答えが出る前に、動画を止めて考えてみてください。"
        )
        tps = []
        for t, q in enumerate(quiz, 1):
            base = {
                "kind": "html",
                "html": "slides/x.html",
                "label": f"クイズ {t} / {len(quiz)}",
                "q": q["q"],
                "choices": q["choices"],
            }
            # 問題 → カウントダウン(3, 2, 1。ナレーションなし) → 正解
            tps.append(
                {
                    "title": f"クイズ {t}",
                    "icons": ["check"],
                    "slides": [
                        {**base, "layout": "quiz"},
                        {**base, "layout": "countdown"},
                        {
                            **base,
                            "layout": "answer",
                            "answer": q["answer"],
                            "why": q["why"],
                        },
                    ],
                }
            )
            narr[f"t{i}-{t}.1"], narr[f"t{i}-{t}.3"] = quiz_say_q(t, q), quiz_say_a(q)
        cuts.append({"chapter": i, "topics": tps})
    # 締めで次の動画を案内しない(あとで並べ替えたり、差し込んだりするので)
    narr["outro"] = d["outro_say"]
    cites = list(
        dict.fromkeys(
            c.sources[s["id"]].get("cite") or c.sources[s["id"]].get("title") or ""
            for s in d["source"]
        )
    )
    ep = {
        "label": c.label,
        "number": d["label"],
        "series": f"{c.title} 解説",
        "date": d.get("part") or "",
        "badge": "解説",
        "opening_bubble": d["title"],
        "chapters": chapters,
        "outro": {
            "headline": d.get("outro_head") or f"{d['label']}の解説はここまで",
            "thanks": " / ".join(filter(None, cites)),
            "bye": d["outro_bye"],
            "deco": ["doc", "check"],
        },
    }
    return ep, cuts, narr


# ---------- 検査 ----------
def speed(c):
    """ナレーションを読む速さ(digesta の設定 narration_speed)"""
    return float(frontmatter(c.root / "digesta.md").get("narration_speed", 1))


def check(c, raw):
    """原稿の検査。(誤り, 注意, 字数, 見積もりの秒数, build() の結果か None) を返す"""
    e, w = [], []
    need = ["summary", "opening", "sections", "outro_say", "outro_bye"]
    e += [f"{k} がない" for k in need if not raw.get(k)]
    mode, marked = c.apply.get("mode"), 0
    for i, s in enumerate(raw.get("sections") or [], 1):
        for k in ("title", "say", "topics"):
            if not s.get(k):
                e.append(f"section {i} に {k} がない")
        if s.get("color") and s["color"] not in COLORS:
            e.append(f"section {i} の color が不正: {s['color']}({' / '.join(COLORS)})")
        if len(s.get("title", "")) > 18:
            w.append(f"section {i} の title が長い({len(s['title'])} 字、18 字まで): {s['title']}")
        if len(s.get("short", s.get("title", ""))) > 9:
            w.append(f"section {i} の short が長い(9 字まで): {s.get('short', s.get('title'))}")
        for tp in s.get("topics") or []:
            at = f"話題「{tp.get('title')}」"
            if not tp.get("title") or not tp.get("slides"):
                e.append(f"section {i} の{at}に title か slides がない")
                continue
            if len(tp["title"]) > 12:
                w.append(f"{at}の題が長い({len(tp['title'])} 字、12 字まで)")
            for x in tp["slides"]:
                marked += bool(x.get("apply"))
                if not x.get("say"):
                    e.append(f"{at}に say のないスライドがある")
                elif len(x["say"]) > 190:
                    w.append(f"{at}の say が長い({len(x['say'])} 字、190 字まで): {x['say'][:16]}…")
                if (
                    raw["kind"] == "next"
                    and sum(map(bool, (x.get("ref"), x.get("extra"), x.get("apply")))) != 1
                ):
                    e.append(
                        f"{at}: 紹介するものが原典のどこに載っているかを ref に書く(例 ref: p.42)。ユーザーが求めて足した、原典にないものは extra: true。1 枚にどちらか 1 つ"
                    )
                elif raw["kind"] != "next" and (x.get("ref") or x.get("extra")):
                    e.append(f"{at}: ref と extra を書けるのは「次に読むもの」(kind: next)だけ")
                if x.get("label"):
                    w.append(
                        f"{at}: 置き換えの札は label でなく apply: true と書く(文言は course.yaml の apply.label から入る)"
                    )
                if len(plain(x.get("heading"))) > 24:
                    w.append(
                        f"{at}の heading が長い({len(plain(x['heading']))} 字、24 字まで): {plain(x['heading'])}"
                    )
                lay = x.get("layout")
                if lay not in (None, *LAYOUTS):
                    e.append(f"{at}の layout が不正: {lay}({' / '.join(LAYOUTS)})")
                elif lay == "flow" and not 2 <= len(x.get("steps") or []) <= 5:
                    e.append(f"{at}の flow の steps は 2〜5 個")
                elif lay == "table" and not x.get("rows"):
                    e.append(f"{at}の table に rows がない")
                elif (
                    lay == "table"
                    and len(
                        {len(r) for r in x["rows"]} | ({len(x["cols"])} if x.get("cols") else set())
                    )
                    > 1
                ):
                    e.append(f"{at}の table の列の数がそろっていない")
                elif not lay:
                    pts = x.get("points") or []
                    if len(pts) > 4:
                        w.append(f"{at}の points が {len(pts)} 個(4 個まで)")
                    w += [
                        f"{at}の point が長い({len(plain(p))} 字、34 字まで): {plain(p)}"
                        for p in pts
                        if len(plain(p)) > 34
                    ]
    if raw["kind"] == "next":
        w += [
            f"page_html の一覧に「原典 p.…」か「{EXTRA}」がない: {plain(x)[:30]}"
            for x in re.findall(r"<li>(.*?)</li>", raw.get("page_html") or "", re.DOTALL)
            if "原典" not in plain(re.sub(r"<a\b.*?</a>", "", x, flags=re.DOTALL))
        ]
    if marked and mode not in ("add", "none"):
        e.append(
            "置き換えのスライド(apply: true)があるが、course.yaml の apply がまだ決まっていない。ユーザーに尋ねる"
        )
    if mode == "add" and not c.apply.get("label"):
        e.append("course.yaml の apply.label(置き換えのスライドの札)がない")
    if mode == "add" and not marked and raw["kind"] == "chapter":
        w.append("置き換えのスライド(apply: true)が 1 枚もない")
    if raw.get("recap"):
        items = raw["recap"].get("items") or []
        if len(items) != 3 or not raw["recap"].get("say"):
            e.append("recap は say と、ちょうど 3 個の items を書く")
        for r in items:
            if len(plain(r["text"])) > 22:
                w.append(
                    f"recap の text が長い({len(plain(r['text']))} 字、22 字まで): {plain(r['text'])}"
                )
    spots = []
    for q in raw.get("quiz") or []:
        lost = [k for k in ("q", "choices", "answer", "why") if not q.get(k)]
        if lost:
            e.append(f"quiz に {', '.join(lost)} がない: {q.get('q')}")
            continue
        if not 1 <= q["answer"] <= len(q["choices"]):
            e.append(f"quiz の answer が範囲の外: {q['q']}")
        spots.append(q["answer"])
        if len(plain(q["q"])) > 60:
            w.append(f"quiz の q が長い({len(plain(q['q']))} 字、60 字まで): {q['q']}")
        w += [
            f"quiz の選択肢が長い({len(plain(x))} 字、34 字まで): {x}"
            for x in q["choices"]
            if len(plain(x)) > 34
        ]
        if len(plain(q["why"])) > 70:
            w.append(f"quiz の why が長い({len(plain(q['why']))} 字、70 字まで): {q['why']}")
    if len(spots) > 2 and len(set(spots)) == 1:
        w.append("quiz の正解の位置が全部同じ")
    if re.search(
        r"次は、?第|次の(動画|章)(は|で)",
        f"{raw.get('outro_say', '')}{raw.get('outro_bye', '')}",
    ):
        w.append("締めで次の動画を案内している(並べ替えると食い違う)")
    if re.fullmatch(
        r"[^。]*(おつかれさま|お疲れ様|お疲れさま)[^。]*。?", raw.get("outro_say") or ""
    ):
        w.append("締めが「おつかれさまでした」だけになっている。章の内容に触れた一言にする")
    if e:
        return e, w, 0, 0, None
    d = prepare(c, raw)
    ingest.span(c, raw)
    got = build(c, d)
    narr = got[2]
    chars, slides = sum(map(len, narr.values())), sum(k.startswith("t") for k in narr)
    sec = (
        chars / (CPS * speed(c))
        + slides * 0.75
        + (len(narr) - slides) * 2.5
        + len(d.get("quiz") or []) * COUNT
    )
    if sec > 660:
        w.append("10 分をだいぶ超えそう(目安。分けるか、削るかを考える)")
    return e, w, chars, sec, got


# ---------- 書き出し ----------
def put(path, text):
    """中身が変わったときだけ書く"""
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def write(c, raw, style=None, js=("pict.js",), root=None):
    """chNN/ に digesta 用のテキストと画像を置く。style は digesta に渡すスタイルの設定、js はそのスタイルの部品のファイル名"""
    d, media = prepare(c, raw), {}
    ep, cuts, narr = build(c, d, media)
    root = root or c.ch(d)
    dg, tag = root / "digest", f"src/ch{d['n']:02d}.yaml"
    md = dg / "media"
    md.mkdir(parents=True, exist_ok=True)
    own = d.get("shot") or {}
    if own.get("img"):
        shutil.copy(c.root / own["img"], md / "page.png")
        ep["page_shot"] = {"y": 0, "source": own.get("credit", "")}
    elif shot := ingest.opening_shot(c, d, md / "page.png"):
        ep["page_shot"] = {"y": shot[0], "source": shot[1]}
    for name, made in media.items():
        if not (md / name).exists() or made[0] == "file":
            write_figure(c, made, md / name)
    head = f"# 自動生成(sciolist)。直すときは {tag} か course.yaml を直して作り直す\n"
    put(dg / "episode.yaml", head + dump(ep))
    put(dg / "cuts.yaml", head + dump(cuts))
    yomi = {
        "「": "、",
        "」": "、",
        "『": "、",
        "』": "、",
        **{str(k): str(v) for k, v in (d.get("yomi") or {}).items()},
    }
    put(
        dg / "narration.md",
        f"# ナレーション原稿\n\n<!-- 自動生成(sciolist)。直すときは {tag} を直して作り直す -->\n\n"
        + "".join(f"## {k}\n{v}\n\n" for k, v in narr.items())
        + "## 読み\n"
        + "".join(f"- {k}: {v}\n" for k, v in yomi.items()),
    )
    put(
        dg / "slides/x.html",
        (ASSETS / "x.html")
        .read_text(encoding="utf-8")
        .replace("{{JS}}", "".join(f'<script src="../lib/{x}"></script>' for x in js)),
    )
    conf = {"file_names": "en", **(style or {})}
    # 全部の動画で同じ曲を使う。教材の digesta.md で bgm を指定しているときは、そちらに任せる
    if (c.root / "bgm.wav").exists() and "bgm" not in frontmatter(c.root / "digesta.md"):
        conf["bgm"] = "../bgm.wav"
    put(root / "digesta.md", f"---\n{head}{dump(conf)}---\n")
    return root
