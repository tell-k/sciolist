#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6", "pillow>=10", "pdfplumber>=0.11", "cryptography>=42", "playwright>=1.48", "numpy>=1.26", "fonttools>=4.47"]
# ///
"""資料から、解説動画のシリーズと視聴ページを作る。

usage: uv run sciolist.py <command> <教材のフォルダ> [options]

  init     教材のフォルダに course.yaml と digesta.md を作る
  status   何がそろっていて、何が足りないかを出す
"""
import argparse, secrets, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sciolib.common import ASSETS, GATES, Course, digesta_dir, frontmatter  # noqa: E402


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
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
