#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6", "pillow>=10", "pdfplumber>=0.11", "cryptography>=42", "playwright>=1.48", "numpy>=1.26", "fonttools>=4.47", "python-pptx>=1.0", "markdown-it-py>=3", "pillow-heif>=0.18"]
# ///
"""資料から、解説動画のシリーズと視聴ページを作る。

usage: uv run sciolist.py <command> <教材のフォルダ> [options]

  init     教材のフォルダに course.yaml と digesta.md を作る
  add      渡されたファイル・フォルダ・URL を sources/ に写し、course.yaml に書く内容を出す    ファイル …
  status   何がそろっていて、何が足りないかを出す
  ingest   資料(course.yaml の sources)を取り込み、見出しの一覧を出す      [名前 …]
  shot     資料の 1 ページ(Web は 1 見出し)を画像にする                    名前 番号
  preview  スライドのデザインの見本を 1 枚に並べる(音声は作らない)        [--name 名前] [--set accent=#a8326f …]
  page     視聴と感想のページを作る                                        [--draft] [--share]
  check    原稿(src/chNN.yaml)の検査と、尺の見積もり                      [番号 …]
  tts      音声合成(Gemini)の呼び出し回数を数える。API は呼ばない          [番号 …]
  build    動画を作り、output/ に並べて、視聴ページも作り直す               [番号 …] [--max-calls 20]
  read     合成した声の読みを原稿と比べる(Gemini を 1 本に 1 回ほど呼ぶ)   [番号 …]
  howto    視聴ページの画面を撮り、使い方の動画の原稿を書く                [--shots]
  pack     動画、視聴ページ、元資料を 1 つの zip にまとめる                [--share]
  serve    視聴ページを、同じ Wi-Fi のスマホで開けるようにする              [--port 8765]
"""

import argparse
import os
import secrets
import sys
from io import TextIOWrapper
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sciolib import build, design, howto, ingest, intake, pack, page, text
from sciolib.common import ASSETS, GATES, Course, die, digesta_dir, frontmatter


def cmd_init(a):
    root = Path(a.course).expanduser().resolve()
    (root / "src").mkdir(parents=True, exist_ok=True)
    for name in ("course.yaml", "digesta.md"):
        f = root / name
        if f.exists():
            print(f"そのまま: {f}")
            continue
        text = (
            (ASSETS / name)
            .read_text(encoding="utf-8")
            .replace("{{KEY}}", f"{root.name}-{secrets.token_hex(3)}")
        )
        f.write_text(text, encoding="utf-8")
        print(f"作成: {f}")
    print(f"digesta: {digesta_dir()}")


def cmd_status(a):
    c = Course(a.course)
    print(f"{c.title}({c.root})\ndigesta: {digesta_dir()}")
    wait = c.waiting()
    print(
        "ユーザーの了承: "
        + "、".join(f"{v} {'まだ' if k in wait else '済み'}" for k, v in GATES.items())
    )
    print(
        f"外部送信(external_api): {frontmatter(c.root / 'digesta.md').get('external_api', 'ask')}"
    )
    for s in c.sources:
        print(
            f"資料 {s}: {'取り込み済み' if (c.work / 'sources' / s / 'source.json').exists() else '未取り込み'}"
        )
    for d in c.chapters:
        done = c.ch(d) / "digest/work/final.mp4"
        src = c.src / f"ch{d['n']:02d}.yaml"
        state = (
            "原稿なし"
            if not d["written"]
            else "動画なし"
            if not done.exists()
            else "原稿のほうが新しい"
            if src.stat().st_mtime > done.stat().st_mtime
            else "動画あり"
        )
        print(f"  ch{d['n']:02d} {d['label']} {d['title']}: {state}")


def cmd_ingest(a):
    c = Course(a.course)
    for s in a.names or c.sources:
        if s not in c.sources:
            die(f"course.yaml の sources にない名前: {s}")
        ingest.outline(*ingest.ingest(c, s))


def cmd_shot(a):
    c = Course(a.course)
    if a.name not in c.sources:
        die(f"course.yaml の sources にない名前: {a.name}")
    if ingest.form(c.sources[a.name]) == "web":
        f = ingest.folder(c, a.name) / f"shot_{a.unit}.png"
        if not f.exists():
            die(f"{f} がない")
    else:
        f = c.work / "shots" / f"{a.name}_{a.unit:03d}.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        ingest.pdf_image(c, ingest.paged(c, a.name), a.unit, 130).save(f)
    print(f)


def cmd_check(a):
    c = Course(a.course)
    bad, total = 0, 0
    for d in c.written(a.nums):
        errs, warns, chars, sec, _ = text.check(c, d)
        print(
            f"ch{d['n']:02d} {d['label']} {d['title']}: "
            + (
                f"原稿 {chars} 字、見積もり {int(sec // 60)}分{int(sec % 60):02d}秒"
                if not errs
                else f"誤り {len(errs)} 件"
            )
        )
        for x in errs:
            print("  誤り:", x)
        for x in warns:
            print("  注意:", x)
        bad, total = bad + len(errs), total + sec
    print(
        f"合計 {int(total // 60)}分{int(total % 60):02d}秒(ナレーション {text.speed(c):g} 倍速。1 分で約 {text.CPS * text.speed(c) * 60:.0f} 字)"
    )
    return bad == 0


def cmd_preview(a):
    c = Course(a.course)
    over = {}
    for x in a.set or []:
        k, _, v = x.partition("=")
        over[k] = int(v) if v.isdigit() else v
    print(design.preview(c, a.name, over))


def cmd_page(a):
    page.make(Course(a.course), a.draft, a.share)


def cmd_tts(a):
    c = Course(a.course)
    ds = c.written(a.nums)
    build.write(c, ds)
    print(
        f"呼び出しの見込み: {build.tts(c, ds)['calls']} 回"
        + ("" if (c.root / "bgm.wav").exists() else "(ほかに BGM で 1 回)")
    )


def cmd_serve(a):
    root, script = Course(a.course).root, Path(__file__).parent / "sciolib/serve.py"
    exe = "/usr/bin/python3" if sys.platform == "darwin" else sys.executable
    os.execv(exe, [exe, str(script), str(root), str(a.port), *([a.host] if a.host else [])])


def main():
    cast(TextIOWrapper, sys.stdout).reconfigure(
        line_buffering=True
    )  # 裏で動かしても、進みがすぐ見えるように
    p = argparse.ArgumentParser(usage=__doc__, add_help=False)
    p.add_argument("-h", "--help", action="help")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        s = sub.add_parser(name)
        s.add_argument("course")
        s.set_defaults(fn=fn)
        return s

    add("init", cmd_init)
    add("add", lambda a: intake.add(a.course, a.items)).add_argument("items", nargs="+")
    add("status", cmd_status)
    add("ingest", cmd_ingest).add_argument("names", nargs="*")
    s = add("shot", cmd_shot)
    s.add_argument("name")
    s.add_argument("unit", type=int)
    s = add("preview", cmd_preview)
    s.add_argument("--name", default="design", help="見本の名前。案を比べるときに分ける")
    s.add_argument(
        "--set",
        action="append",
        metavar="項目=値",
        help="course.yaml の design を書き換えずに、この見本だけ変える",
    )
    s = add("page", cmd_page)
    s.add_argument("--draft", action="store_true", help="動画がまだない章も並べて、構成を確かめる")
    s.add_argument(
        "--share",
        action="store_true",
        help="原典の本文を抜き、原典へのリンクを公開されている URL にした版を作る(zip にするなら pack --share)",
    )
    add("check", cmd_check).add_argument("nums", nargs="*")
    add("tts", cmd_tts).add_argument("nums", nargs="*")
    s = add("build", lambda a: build.build(Course(a.course), a.nums, a.max_calls))
    s.add_argument("nums", nargs="*")
    s.add_argument("--max-calls", type=int, default=20, help="この実行で音声合成を呼ぶ回数の上限")
    add("read", lambda a: build.readcheck(Course(a.course), a.nums)).add_argument("nums", nargs="*")
    add("howto", lambda a: howto.make(Course(a.course), a.shots)).add_argument(
        "--shots", action="store_true", help="画面だけ撮り直す"
    )
    add("pack", lambda a: pack.pack(Course(a.course), a.share)).add_argument(
        "--share", action="store_true", help="人に配る版。元資料と原典の本文を除く"
    )
    s = add("serve", cmd_serve)
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--host", help="待ち受けるアドレス。省くと Wi-Fi のアドレス")
    a = p.parse_args()
    if a.fn(a) is False:
        sys.exit(1)


if __name__ == "__main__":
    main()
