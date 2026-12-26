#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6", "pillow>=10", "pdfplumber>=0.11", "cryptography>=42", "playwright>=1.48", "numpy>=1.26", "fonttools>=4.47"]
# ///
"""資料から、解説動画のシリーズと視聴ページを作る。

usage: uv run sciolist.py <command> <教材のフォルダ> [options]

  init     教材のフォルダに course.yaml と digesta.md を作る
  status   何がそろっていて、何が足りないかを出す
  ingest   資料(course.yaml の sources)を取り込み、見出しの一覧を出す      [名前 …]
  shot     資料の 1 ページ(Web は 1 見出し)を画像にする                    名前 番号
  preview  スライドのデザインの見本を 1 枚に並べる(音声は作らない)        [--name 名前] [--set accent=#a8326f …]
  page     視聴と感想のページを作る                                        [--draft] [--share]
  check    原稿(src/chNN.yaml)の検査と、尺の見積もり                      [番号 …]
"""
import argparse, secrets, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sciolib import design, ingest, page, text  # noqa: E402
from sciolib.common import ASSETS, GATES, Course, die, digesta_dir, frontmatter  # noqa: E402


def cmd_init(a):
    root = Path(a.course).expanduser().resolve()
    (root / "src").mkdir(parents=True, exist_ok=True)
    for name in ("course.yaml", "digesta.md"):
        f = root / name
        if f.exists():
            print(f"そのまま: {f}")
            continue
        text = (ASSETS / name).read_text(encoding="utf-8").replace("{{KEY}}", f"{root.name}-{secrets.token_hex(3)}")
        f.write_text(text, encoding="utf-8")
        print(f"作成: {f}")
    print(f"digesta: {digesta_dir()}")


def cmd_status(a):
    c = Course(a.course)
    print(f"{c.title}({c.root})\ndigesta: {digesta_dir()}")
    wait = c.waiting()
    print("ユーザーの了承: " + "、".join(f"{v} {'まだ' if k in wait else '済み'}" for k, v in GATES.items()))
    print(f"外部送信(external_api): {frontmatter(c.root / 'digesta.md').get('external_api', 'ask')}")
    for s in c.sources:
        print(f"資料 {s}: {'取り込み済み' if (c.work / 'sources' / s / 'source.json').exists() else '未取り込み'}")
    for d in c.chapters:
        done = c.ch(d) / "digest/work/final.mp4"
        src = c.src / f"ch{d['n']:02d}.yaml"
        state = "原稿なし" if not d["written"] else "動画なし" if not done.exists() else "原稿のほうが新しい" if src.stat().st_mtime > done.stat().st_mtime else "動画あり"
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
    if c.sources[a.name].get("type") == "web":
        f = ingest.folder(c, a.name) / f"shot_{a.unit}.png"
        if not f.exists():
            die(f"{f} がない")
    else:
        f = c.work / "shots" / f"{a.name}_{a.unit:03d}.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        ingest.pdf_image(c, c.sources[a.name], a.unit, 130).save(f)
    print(f)


def cmd_check(a):
    c = Course(a.course)
    bad, total = 0, 0
    for d in c.written(a.nums):
        errs, warns, chars, sec, _ = text.check(c, d)
        print(f"ch{d['n']:02d} {d['label']} {d['title']}: " + (f"原稿 {chars} 字、見積もり {int(sec // 60)}分{int(sec % 60):02d}秒" if not errs else f"誤り {len(errs)} 件"))
        for x in errs:
            print("  誤り:", x)
        for x in warns:
            print("  注意:", x)
        bad, total = bad + len(errs), total + sec
    print(f"合計 {int(total // 60)}分{int(total % 60):02d}秒")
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


def main():
    p = argparse.ArgumentParser(usage=__doc__, add_help=False)
    p.add_argument("-h", "--help", action="help")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        s = sub.add_parser(name)
        s.add_argument("course")
        s.set_defaults(fn=fn)
        return s

    add("init", cmd_init)
    add("status", cmd_status)
    add("ingest", cmd_ingest).add_argument("names", nargs="*")
    s = add("shot", cmd_shot)
    s.add_argument("name")
    s.add_argument("unit", type=int)
    s = add("preview", cmd_preview)
    s.add_argument("--name", default="design", help="見本の名前。案を比べるときに分ける")
    s.add_argument("--set", action="append", metavar="項目=値", help="course.yaml の design を書き換えずに、この見本だけ変える")
    s = add("page", cmd_page)
    s.add_argument("--draft", action="store_true", help="動画がまだない章も並べて、構成を確かめる")
    s.add_argument("--share", action="store_true", help="原典の本文を抜き、原典へのリンクを公開されている URL にした版を作る")
    add("check", cmd_check).add_argument("nums", nargs="*")
    a = p.parse_args()
    if a.fn(a) is False:
        sys.exit(1)


if __name__ == "__main__":
    main()
