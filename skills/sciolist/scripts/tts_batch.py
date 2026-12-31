#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["faster-whisper>=1.1", "pyyaml>=6", "numpy>=1.26", "pykakasi>=2.3", "playwright>=1.48", "pillow>=10"]
# ///
"""ナレーションをまとめて合成し、スライドごとの音声に切り分ける。

Gemini TTS は 1 日の呼び出し回数に上限がある(Tier 1 で 100 回)。digesta はスライド 1 枚につき 1 回呼ぶので、
1 本(約 30 枚)で 30 回かかる。ここでは数枚ぶんの原稿を 1 回で合成し、ローカルの文字起こしで原稿と照らして
切れ目を決め、digesta が使う場所(chNN/digest/work/narr_raw/名前.wav)に置く。あとは digest.py video が、設定の速さ(narration_speed)にして使う。

  uv run tts_batch.py plan <chNN のフォルダ> …            呼び出し回数を数えるだけ(API は呼ばない)
  uv run tts_batch.py run <chNN のフォルダ> … --max N     合成して切り分ける(N は呼び出し回数の上限)
  uv run tts_batch.py selftest <chNN のフォルダ>          できている音声をつないで、切り分けが元の切れ目に合うかを確かめる(API は呼ばない)

ふつうは sciolist.py の tts と build から呼ぶ。切り分けに自信がない組は置かない(digest.py video が 1 枚ずつ合成する)。
"""

import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sciolib.common import digesta_dir

sys.path.insert(0, str(digesta_dir() / "scripts"))
from types import SimpleNamespace

import asr  # pyright: ignore[reportMissingImports] digesta のフォルダから、実行のときに読む
from digestlib import common as _common  # pyright: ignore[reportMissingImports] digesta のフォルダから、実行のときに読む
from digestlib import narration as _narration  # pyright: ignore[reportMissingImports] digesta のフォルダから、実行のときに読む

# digesta の中で使う関数
digest = SimpleNamespace(
    Ep=_common.Ep,
    mark=_common.mark,
    dur_of=_common.dur_of,
    narr_key=_narration.narr_key,
    voice_ready=_narration.voice_ready,
    apply_yomi=_narration.apply_yomi,
    tts=_narration.tts,
)

LIMIT = 800  # 1 回に合成する原稿の字数の目安
EDGE = 0.30  # 切り分けた音声の前後に残す無音(秒)
_kks = _model = None


def kana(text):
    """読みを比べるための形にする(ひらがな・英数字だけ)"""
    global _kks
    if _kks is None:
        import pykakasi

        _kks = pykakasi.kakasi()
    s = "".join(x["hira"] for x in _kks.convert(text)).lower()
    return re.sub(r"[^ぁ-ゖーa-z0-9]", "", s)


def words_of(wav):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel  # pyright: ignore[reportMissingImports] faster-whisper は重いので、検査の環境に入れない

        _model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=6)
    segs, _ = _model.transcribe(
        asr.audio(wav),
        language="ja",
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    return [(w.start, w.end, w.word) for s in segs for w in s.words or []]


def silences(wav):
    out = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(wav),
            "-af",
            "silencedetect=noise=-38dB:d=0.12",
            "-f",
            "null",
            "-",
        ],
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    ).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", out)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    return list(zip(st, en))


def split(wav, texts):
    """wav を texts の数に切り分ける区間 [(開始, 終了)] と、各区間の一致率を返す。決められなければ例外"""
    total = digest.dur_of(wav)
    hyp, ht0, ht1 = "", [], []
    for a, b, w in words_of(wav):
        k = kana(w)
        for i in range(len(k)):
            ht0.append(a + (b - a) * i / len(k))
            ht1.append(a + (b - a) * (i + 1) / len(k))
        hyp += k
    refs = [kana(t) for t in texts]
    ref = "".join(refs)
    r2h = {}
    for m in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_matching_blocks():
        for i in range(m.size):
            r2h[m.a + i] = m.b + i
    sil = silences(wav)
    cuts, pos = [], 0
    for n, r in enumerate(refs[:-1]):
        pos += len(r)
        before = next((p for p in range(pos - 1, max(pos - 13, -1), -1) if p in r2h), None)
        after = next((p for p in range(pos, min(pos + 12, len(ref))) if p in r2h), None)
        if before is None or after is None:
            raise ValueError(f"{n + 1} 番目の切れ目の前後が聞き取りと合わない")
        te, ts = ht1[r2h[before]], ht0[r2h[after]]
        cand = [(a, b) for a, b in sil if b > te - 0.35 and a < ts + 0.35]
        if not cand:
            raise ValueError(f"{n + 1} 番目の切れ目({te:.2f}〜{ts:.2f}s)に無音がない")
        cuts.append(max(cand, key=lambda x: x[1] - x[0]))
    if any(cuts[i][1] >= cuts[i + 1][0] for i in range(len(cuts) - 1)):
        raise ValueError("切れ目の順序が合わない")
    head = next((b for a, b in sil if a < 0.05), 0.0)
    tail = next((a for a, b in sil if b > total - 0.05), total)
    starts = [max(0.0, head - EDGE)] + [b - min(EDGE, (b - a) / 2) for a, b in cuts]
    ends = [a + min(EDGE, (b - a) / 2) for a, b in cuts] + [min(total, tail + EDGE)]
    # 各区間で、原稿の読みのうち聞き取りと合った割合
    rate, pos = [], 0
    for r in refs:
        rate.append(sum(1 for p in range(pos, pos + len(r)) if p in r2h) / max(1, len(r)))
        pos += len(r)
    return list(zip(starts, ends)), rate


def misread(r, rate):
    """読み飛ばしや読み違いを疑うか。短い文は数文字の聞き取りの揺れで割合が下がるので、合わない文字の数も見る"""
    return rate < 0.7 and not (rate >= 0.5 and (1 - rate) * len(kana(r)) <= 8)


def cut(src, a, b, dst):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-ss",
            f"{a:.3f}",
            "-to",
            f"{b:.3f}",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "pcm_s16le",
            str(dst),
        ],
        check=True,
    )


def groups_of(ep):
    cards, yomi = ep.narration()
    need = []
    for name, text in cards.items():
        spoken = digest.apply_yomi(text, yomi)
        if not digest.voice_ready(ep, name, spoken):
            need.append((name, spoken))
    out, cur = [], []
    for item in need:
        if cur and sum(len(t) for _, t in cur) + len(item[1]) > LIMIT:
            out.append(cur)
            cur = []
        cur.append(item)
    if cur:
        out.append(cur)
    return out


def batch_wav(bd, g):
    """1 組の (まとめた原稿, 合成した音声の置き場所)"""
    text = "\n\n".join(t for _, t in g)
    return text, bd / (hashlib.sha256(text.encode()).hexdigest()[:16] + ".wav")


def run(dirs, do, maxreq):
    used = 0
    for path in dirs:
        ep = digest.Ep(path)
        if ep.cfg["narration"] != "gemini":
            print(f"{ep.name}: narration が {ep.cfg['narration']} なので、まとめ合成はしない")
            continue
        if do:
            ep.need_external("ナレーションの合成")
        gs = groups_of(ep)
        bd = ep.work / "narr_batch"
        bd.mkdir(parents=True, exist_ok=True)
        todo = [g for g in gs if not batch_wav(bd, g)[1].exists()]
        print(
            f"{ep.name}: 未合成 {sum(len(g) for g in gs)} 枚 → {len(gs)} 組(呼び出し {len(todo)} 回)",
            flush=True,
        )
        if not do:
            used += len(todo)
            continue
        for g in gs:
            text, wav = batch_wav(bd, g)
            if not wav.exists():
                if used >= maxreq:
                    print(f"呼び出し回数の上限 {maxreq} に達したので止める")
                    return used
                tmp = wav.with_suffix(".tmp")
                used += 1  # 失敗した呼び出しも 1 日の上限に数える
                try:
                    digest.tts(ep, text, tmp)
                except SystemExit as e:
                    print(f"  合成に失敗したので止める: {str(e)[:300]}")
                    return used
                tmp.rename(wav)
            names = [x for x, _ in g]
            if len(g) == 1:
                segs, rate = [(0.0, digest.dur_of(wav))], [1.0]
            else:
                try:
                    segs, rate = split(wav, [t for _, t in g])
                except ValueError as e:
                    print(
                        f"  {names[0]}〜{names[-1]}: 切り分けられない({e})。この組は 1 枚ずつの合成に任せる",
                        flush=True,
                    )
                    continue
            bad = ", ".join(f"{x} {r:.0%}" for (x, t), r in zip(g, rate) if misread(t, r))
            if bad:
                print(
                    f"  {names[0]}〜{names[-1]}: 聞き取りが原稿と合わない({bad})。この組は 1 枚ずつの合成に任せる",
                    flush=True,
                )
                continue
            for (name, spoken), (a, b) in zip(g, segs):
                dst = ep.work / "narr_raw" / f"{name}.wav"
                dst.parent.mkdir(exist_ok=True)
                cut(wav, a, b, dst)
                digest.mark(dst, digest.narr_key(ep, spoken))
            print(
                f"  {names[0]}〜{names[-1]}: {len(g)} 枚、{digest.dur_of(wav):.1f}s、一致率の最小 {min(rate):.0%}",
                flush=True,
            )
    return used


def selftest(path):
    """できている 1 枚ずつの音声をつないで切り分け、元の切れ目との差を見る"""
    ep = digest.Ep(path)
    cards, yomi = ep.narration()
    # 合成したままの声
    src = next(x for x in (ep.work / "narr_raw", ep.work / "narr") if x.exists())
    items = [
        (k, digest.apply_yomi(v, yomi)) for k, v in cards.items() if (src / f"{k}.wav").exists()
    ]
    out, cur = [], []
    for item in items:
        if cur and sum(len(t) for _, t in cur) + len(item[1]) > LIMIT:
            out.append(cur)
            cur = []
        cur.append(item)
    out.append(cur)
    tmp = Path(tempfile.mkdtemp())
    worst = 0.0
    for gi, g in enumerate(out):
        lst = tmp / f"g{gi}.txt"
        lst.write_text("".join(f"file '{src / (k + '.wav')}'\n" for k, _ in g), encoding="utf-8")
        wav = tmp / f"g{gi}.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(lst),
                "-c",
                "copy",
                str(wav),
            ],
            check=True,
        )
        truth, t = [], 0.0
        for k, _ in g[:-1]:
            t += digest.dur_of(src / f"{k}.wav")
            truth.append(t)
        try:
            segs, rate = split(wav, [x for _, x in g])
        except ValueError as e:
            print(f"組 {gi}: 失敗 {e}")
            worst = 99
            continue
        # 元の切れ目が、切り分けた区間の「終わり〜次の始まり」の間(無音の中)に入っていればよい
        for (k, _), (a, b), (a2, _b2), tr in zip(g, segs, segs[1:], truth):
            off = 0.0 if b - 0.01 <= tr <= a2 + 0.01 else min(abs(tr - b), abs(tr - a2))
            worst = max(worst, off)
            if off > 0:
                print(f"  {k}: 元の切れ目 {tr:.2f}s、切り分け {b:.2f}〜{a2:.2f}s(ずれ {off:.2f}s)")
        print(f"組 {gi}: {len(g)} 枚、一致率の最小 {min(rate):.0%}", flush=True)
    print(f"最大のずれ {worst:.2f}s")


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    mx = 0
    if "--max" in args:
        i = args.index("--max")
        mx = int(args[i + 1])
        del args[i : i + 2]
    if cmd not in ("plan", "run", "selftest") or not args or (cmd == "run" and mx < 1):
        sys.exit(__doc__)
    if cmd == "selftest":
        selftest(args[0])
    else:
        n = run(args, cmd == "run", mx)
        left = 0 if cmd == "plan" else sum(len(g) for a in args for g in groups_of(digest.Ep(a)))
        # left: まだ合成できていない枚数(digest.py video が 1 枚 1 回で合成する)
        print("RESULT " + json.dumps({"calls": n, "left": left}))
