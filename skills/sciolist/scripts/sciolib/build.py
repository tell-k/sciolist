"""動画のビルド。音声のまとめ合成 → digesta の video → カウントダウンの音 → output/ に並べて視聴ページを作る"""

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import design, page, text, tick
from .common import die, digesta_dir, frontmatter

HERE = Path(__file__).resolve().parents[1]


def uv(script, *args, log=None):
    """別の依存を持つスクリプトを動かす。log があれば出力をそこへ"""
    env = {**os.environ, "DIGESTA": str(digesta_dir())}
    r = subprocess.run(
        ["uv", "run", "--quiet", str(script), *map(str, args)],
        env=env,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(r.stdout, encoding="utf-8")
    return r


def write(c, ds):
    """原稿を検査して、digesta 用のテキストを書き出す"""
    bad = 0
    conf, js = design.style(c)
    for d in ds:
        errs, warns, *_ = text.check(c, d)
        for x in errs + warns:
            print(f"ch{d['n']:02d} {'誤り' if x in errs else '注意'}: {x}")
        bad += len(errs)
        if not errs:
            text.write(c, d, conf, js)
    if bad:
        die(f"原稿に {bad} 件の誤りがある")


def tts(c, ds, limit=0, quiet=False):
    """まだ合成していないナレーションの呼び出し回数を数える。limit があれば、その回数まで合成する。{calls, left} を返す"""
    r = uv(
        HERE / "tts_batch.py",
        "run" if limit else "plan",
        *[c.ch(d) for d in ds],
        *(["--max", limit] if limit else []),
        log=c.work / "log/tts.log",
    )
    lines = r.stdout.strip().splitlines()
    got = json.loads(lines[-1][7:]) if lines and lines[-1].startswith("RESULT ") else None
    if not (got and quiet):
        print("\n".join(lines[:-1] if got else lines))
    if r.returncode or not got:
        die(f"音声のまとめ合成に失敗した(記録: {c.work / 'log/tts.log'})")
    return got


def need_external(c):
    if frontmatter(c.root / "digesta.md").get("external_api", "ask") == "ask":
        die(
            "ナレーションの原稿と BGM の指示を Google(Gemini)に送ってよいか、まだ確かめていない。\nユーザーに尋ねて、digesta.md の external_api を allow か deny にする"
        )


def bgm(c, d):
    """全部の動画で使う曲を 1 回だけ作り、教材のフォルダの bgm.wav に置く"""
    conf = frontmatter(c.root / "digesta.md")
    if (
        (c.root / "bgm.wav").exists()
        or conf.get("bgm", "lyria") != "lyria"
        or conf.get("external_api") != "allow"
    ):
        return False
    r = uv(digesta_dir() / "scripts/digest.py", "bgm", c.ch(d), log=c.work / "log/bgm.log")
    made = c.ch(d) / "digest/work/bgm/bgm.wav"
    if r.returncode or not made.exists():
        die("BGM を作れなかった: " + (r.stdout.strip().splitlines() or [""])[-1])
    shutil.copy(made, c.root / "bgm.wav")
    print("BGM を作った(以後、全部の動画で同じ曲を使う。差し替えるときは bgm.wav を置き換える)")
    return True


def inputs(c, d):
    """動画の材料の指紋。前にできたときと同じなら、作り直さない"""
    root, skill = c.ch(d), digesta_dir()
    files = [
        root / "digesta.md",
        c.root / "digesta.md",
        c.root / "bgm.wav",
        *(root / "digest").glob("*.*"),
        *(c.root / "styles").rglob("*"),
        *(root / "digest/media").rglob("*"),
        *(root / "digest/slides").rglob("*"),
        *skill.glob("scripts/**/*.py"),
        *skill.glob("assets/lib/**/*"),
    ]
    h = hashlib.sha256()
    for f in sorted(
        x for x in files if x.is_file() and x.name != ".DS_Store" and "__pycache__" not in x.parts
    ):
        h.update(f"{f}\0".encode() + f.read_bytes())
    return h.hexdigest()


def finish(c, d):
    """カウントダウンの音を重ねて、仕上がりを chNN/digest/work/final.mp4 に置く"""
    root = c.ch(d)
    src, dst = root / f"output/{root.name}_digest.mp4", root / "digest/work/final.mp4"
    count = len(d.get("quiz") or []) if c.cfg.get("quiz_sound", True) else 0
    key = f"{src.stat().st_mtime_ns} {count} {tick.KEY if count else ''}"
    mark = dst.with_suffix(".key")
    if dst.exists() and mark.exists() and mark.read_text() == key:
        return
    if count:
        tick.add(root, dst, count)
    else:
        shutil.copy2(src, dst)
    mark.write_text(key)


def build(c, nums, limit):
    c.need_approval()
    need_external(c)
    ds = c.written(nums)
    if not ds:
        die("原稿(src/chNN.yaml)がまだない")
    write(c, ds)
    if bgm(c, ds[0]):
        write(c, ds)  # 作った曲を使う設定に書き直す
    failed, used = [], 0
    for d in ds:
        name, log = f"ch{d['n']:02d}", c.work / f"log/ch{d['n']:02d}.log"
        t0, mark = time.time(), c.ch(d) / "digest/work/built"
        if (
            mark.exists()
            and mark.read_text() == inputs(c, d)
            and (c.ch(d) / f"output/{name}_digest.mp4").exists()
        ):
            finish(c, d)
            print(f"{name} {d['title']}: 変わっていない")
            continue
        plan = tts(c, [d], quiet=True)
        if plan["calls"]:
            if used + plan["calls"] > limit:
                die(
                    f"音声合成の呼び出しが上限(--max-calls {limit})を超える: ここまで {used} 回、{name} に {plan['calls']} 回。ユーザーに伝えてから、上限を上げてやり直す"
                )
            got = tts(c, [d], limit - used)
            used += got["calls"]
            if got["left"] and used + got["left"] > limit:
                die(
                    f"{name}: まとめて合成できなかった {got['left']} 枚を 1 枚ずつ合成すると、上限(--max-calls {limit})を超える。work/log/tts.log を見て、上限を上げるか、原稿を直す"
                )
            used += got["left"]
        r = uv(digesta_dir() / "scripts/digest.py", "video", c.ch(d), log=log)
        if r.returncode:
            print(f"{name}: 失敗: {(r.stdout.strip().splitlines() or [''])[-1][:300]}(記録: {log})")
            failed.append(name)
            continue
        finish(c, d)
        mark.write_text(inputs(c, d))
        warns = [x for x in r.stdout.splitlines() if x.startswith("警告")]
        print(
            "\n".join(
                [
                    f"{name} {d['title']}: できた({time.time() - t0:.0f} 秒)",
                    *("  " + w for w in warns),
                ]
            ),
            flush=True,
        )
    print(f"音声合成の呼び出し(原稿): {used} 回")
    page.make(c, draft=True)
    if failed:
        die("失敗した章: " + "、".join(failed))


def readcheck(c, nums):
    """合成した声を聞き取り、原稿と読みが違うところを出す(Gemini を 1 本につき 1 回ほど呼ぶ)"""
    need_external(c)
    for d in c.written(nums):
        log = c.work / f"log/narrcheck_ch{d['n']:02d}.txt"
        r = uv(digesta_dir() / "scripts/asr.py", "check-narration", c.ch(d), log=log)
        if r.returncode:
            die(f"聞き取りに失敗した: {(r.stdout.strip().splitlines() or [''])[-1]}")
        print(uv(HERE / "narrdiff.py", log).stdout.replace(f"{log}", f"ch{d['n']:02d}").strip())
