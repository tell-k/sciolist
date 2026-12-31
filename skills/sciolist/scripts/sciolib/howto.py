"""「この資料の使い方」の動画。視聴ページの実際の画面を撮り、ひな形から原稿を書く"""

import json

import yaml

from . import page
from .common import ASSETS, die, dump

SAMPLE = "ここまでの話は、いまの仕事にも当てはまる。\n疑問: 例外があるときは、どう進めるとよい?"


def features(cfg, chs):
    got = set(cfg["header"])
    got |= {"book"} if any(x["book"] for x in chs) else set()
    return got | ({"source"} if any(x["source"] for x in chs) else set())


def manuscript(c, feats):
    """ひな形から、ページにない機能のスライドを抜いた原稿"""
    d = yaml.safe_load(
        (ASSETS / "howto.yaml").read_text(encoding="utf-8").replace("{{TITLE}}", c.title)
    )
    for s in d["sections"]:
        for t in s["topics"]:
            t["slides"] = [
                {k: v for k, v in x.items() if k != "needs"}
                for x in t["slides"]
                if set(x.get("needs", [])) <= feats
            ]
        s["topics"] = [t for t in s["topics"] if t["slides"]]
    if not feats & {"search", "source"}:
        d["sections"][0] |= {
            "title": "動画を見る",
            "short": "見る",
            "say": "まず、動画の見かたです。",
        }
    if "export" not in feats:
        d.pop("page_html")
        d["sections"][-1] |= {
            "title": "感想を残す",
            "short": "書く",
            "sub": "感想の保存",
            "say": "次は、感想の残しかたです。",
        }
    return {
        "shot": {"img": "work/howto/top.png", "credit": "画面: 視聴と感想のページ"},
        **d,
    }


def capture(c, target):
    """見本の感想と視聴の記録を入れた写しを開いて、画面を撮る"""
    from playwright.sync_api import sync_playwright

    dst = c.work / "howto"
    dst.mkdir(parents=True, exist_ok=True)
    tmp, data = page.make(c, draft=True, to=c.out / ".howto.html")
    ids = [x["id"] for x in data["chapters"]]
    i = ids.index(target["id"])
    state = {x: {"text": "", "started": True, "watched": True} for x in ids[:i]}
    state |= {x: {"text": "", "started": True, "watched": False} for x in ids[i + 1 : i + 2]}
    state[target["id"]] = {"text": SAMPLE, "started": True, "watched": False}
    word = next(
        (
            w
            for w in ("目的", "確認", "方法", "必要", "the")
            if any(w in s["s"] for x in data["chapters"] for s in x["video"])
        ),
        target["title"][:4],
    )
    try:
        with sync_playwright() as p:
            try:  # 動画の絵を出すには、H.264 を再生できる Chrome が要る
                b = p.chromium.launch(
                    channel="chrome",
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
            except Exception:  # noqa: BLE001 Playwright の失敗は種類を問わず注意にする
                print("注意: Google Chrome がないので、画面の中の動画が黒く写ることがある")
                b = p.chromium.launch()
            cx = b.new_context(viewport={"width": 1200, "height": 882}, device_scale_factor=2)
            cx.add_init_script(
                f"localStorage.setItem({json.dumps(data['key'] + ':impressions:v1')}, {json.dumps(json.dumps(state, ensure_ascii=False))})"
            )
            g = cx.new_page()
            g.goto(tmp.as_uri())
            sec = f"document.getElementById({json.dumps(target['id'])})"

            def go(dy=0):
                g.evaluate(f"{sec}.scrollIntoView(); scrollBy(0, {dy})")
                g.wait_for_timeout(500)

            def play(sec_at, stop=False):
                g.evaluate(
                    f"(async () => {{ const v = {sec}.querySelector('video'); v.muted = true; v.currentTime = {sec_at}; await v.play(); }})()"
                )
                g.wait_for_timeout(1500)
                if stop:
                    g.evaluate(f"{sec}.querySelector('video').pause()")
                    g.wait_for_timeout(300)

            def shot(name, w, h, **k):
                g.screenshot(
                    path=str(dst / f"{name}.png"),
                    **({"clip": {"x": k["x"], "y": k["y"], "width": w, "height": h}} if k else {}),  # pyright: ignore[reportArgumentType] 渡すのは clip だけ
                )

            g.wait_for_timeout(1200)
            go()
            play(3, stop=True)
            g.mouse.move(5, 5)
            shot("top", 1200, 882)
            g.set_viewport_size({"width": 1200, "height": 640})
            go()
            play(20)
            shot("toc", 880, 470, x=0, y=0)
            g.evaluate(f"{sec}.querySelector('video').pause()")
            if "rate" in data["header"]:
                g.set_viewport_size({"width": 1440, "height": 640})
                g.wait_for_timeout(300)
                shot("header", 840, 64, x=600, y=0)
                g.set_viewport_size({"width": 1200, "height": 640})
            if "search" in data["header"]:
                g.fill("#q", word)
                g.keyboard.press("Enter")
                g.wait_for_timeout(400)
                g.evaluate("document.querySelector('header h1').style.visibility = 'hidden'")
                shot("search", 920, 500, x=280, y=0)
                g.evaluate("document.querySelector('#found h2 button').click()")
                g.fill("#q", "")
                g.wait_for_timeout(300)
            go(-10)
            shot("source", 920, 420, x=280, y=60)
            # 感想の欄が画面に収まるように、動画を低くする
            g.evaluate(
                f"(() => {{ const v = {sec}.querySelector('video'); v.style.height = '170px'; const t = {sec}.querySelector('textarea'); t.value += '\\n次に試すこと: 目的を 1 行書いてから始める。'; t.dispatchEvent(new Event('input')); }})()"
            )
            go(-10)
            shot("note", 900, 440, x=290, y=64)
            b.close()
    finally:
        tmp.unlink()
    print(f"画面を撮った: {dst}(検索の例: 「{word}」)")


def make(c, shots_only=False):
    d = next((x for x in c.chapters if x["kind"] == "howto"), None)
    if not d:
        die(
            "course.yaml の chapters の先頭に、使い方の章を足す。例: - {n: 90, kind: howto, title: この資料の使い方, gist: 見る、探す、書く、深掘りする}"
        )
    cfg = page.config(c)
    chs = [page.chapter(c, cfg, x, False, []) for x in c.chapters]
    target = next(
        (x for x, y in zip(chs, c.chapters) if x["file"] and y["kind"] == "chapter"),
        None,
    ) or next((x for x in chs if x["file"] and x["id"] != f"ch{d['n']:02d}"), None)
    if not target:
        die("画面に写す動画がまだない。先に、ほかの章を 1 本はビルドする")
    capture(c, target)
    f = c.src / f"ch{d['n']:02d}.yaml"
    if shots_only or f.exists():
        print(f"原稿はそのまま: {f}")
        return
    head = "# 使い方の動画の原稿。sciolist.py howto がひな形から作った。自由に直してよい(作り直すときは、このファイルを消してから howto)\n"
    f.write_text(head + dump(manuscript(c, features(cfg, chs))), encoding="utf-8")
    print(f"作成: {f}")
