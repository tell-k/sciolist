#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pykakasi>=2.3"]
# ///
"""asr.py check-narration の出力(原稿 / 聞取)を読みで比べ、違う箇所だけを出す。 usage: narrdiff.py <出力ファイル> …"""

import difflib
import re
import sys
from pathlib import Path

import pykakasi

K = pykakasi.kakasi()


def kana(t):
    return re.sub(r"[^ぁ-ゖーa-z0-9]", "", "".join(x["hira"] for x in K.convert(t)).lower())


for f in sys.argv[1:]:
    txt = Path(f).read_text(encoding="utf-8")
    n = 0
    for name, src, heard in re.findall(r"^(\S+)\n  原稿: (.*)\n  聞取: (.*)$", txt, re.MULTILINE):
        a, b = kana(src), kana(heard)
        ds = [
            (a[i1:i2], b[j1:j2])
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes()
            if tag != "equal"
        ]
        if ds:
            n += 1
            print(f"{f} {name}: " + " / ".join(f"{x or '∅'}→{y or '∅'}" for x, y in ds))
    print(f"{f}: 違いのあるカード {n}")
