"""クイズのカウントダウン(3, 2, 1)に合わせて、短い音を動画に重ねる。映像はそのままコピーする

カウントダウンの場面は、クイズの章(最後の章)の t{章}{問}_1。数字の間隔は assets/x.html の countdown と同じ(場面の長さの 3 等分)。
"""

import array, math, re, subprocess, wave

from .common import die

RATE = 48000
LAND = 0.12  # 数字が現れ始めてから音を鳴らすまで(秒)
GAIN = 0.22  # 音の大きさ(最大 1.0。声の下に収まるくらい)
KEY = f"tick1 {LAND} {GAIN}"


def times(work):
    """3, 2, 1 が出る時刻(秒)の一覧"""
    rows = re.findall(
        r"^\s*(\d+):(\d+\.\d+)\s+(\S+) \((\d+\.\d+)s\)",
        (work / "timeline.txt").read_text(encoding="utf-8"),
        re.M,
    )
    at = [(int(m) * 60 + float(s), name) for m, s, name, _ in rows]
    last = max(int(n[1:-3]) for _, n in at if re.fullmatch(r"t\d\d_\d", n)) if at else 0
    quiz = str(last)[0]
    out = []
    for (t, name), (end, _) in zip(at, at[1:]):
        if re.fullmatch(rf"t{quiz}\d_1", name):
            out += [t + i * (end - t) / 3 + LAND for i in range(3)]
    return out


def note(hz, sec=0.45):
    """木琴のような、すぐ減衰する音"""
    n = int(RATE * sec)
    return [
        GAIN
        * min(1, i / 96)
        * (
            math.exp(-i / RATE * 11) * math.sin(2 * math.pi * hz * i / RATE)
            + 0.25 * math.exp(-i / RATE * 30) * math.sin(2 * math.pi * hz * 4 * i / RATE)
        )
        for i in range(n)
    ]


def add(root, dst, count):
    """root(chNN)の動画に、count 問ぶんの音を重ねて dst に置く"""
    work = root / "digest/work"
    src, wav, tmp = root / f"output/{root.name}_digest.mp4", work / "tick.wav", work / "tick.mp4"
    ts = times(work)
    if len(ts) != count * 3:
        die(f"{root.name}: カウントダウンが {count} 問ぶん見つからない({len(ts)} 音)")
    buf = array.array("h", bytes(2 * int(RATE * (ts[-1] + 1))))
    tone = [round(32767 * max(-1, min(1, x))) for x in note(880)]
    for t in ts:
        at = round(t * RATE)
        buf[at : at + len(tone)] = array.array("h", tone)
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(buf.tobytes())
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            src,
            "-i",
            wav,
            "-filter_complex",
            "[1:a]pan=stereo|c0=c0|c1=c0[t];[0:a][t]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.84:level=false,asettb=1/48000,asetpts=N[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            tmp,
        ],
        check=True,
    )
    # 検査: 音声の時刻が連続していて、長さが元と同じか(配布先で音が欠けないように)
    pts = [
        int(x.strip(","))
        for x in subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "packet=pts",
                "-of",
                "csv=p=0",
                tmp,
            ],
            text=True,
        ).split()
    ]
    dur = [
        float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                text=True,
            )
        )
        for f in (src, tmp)
    ]
    if any(y - x != 1024 for x, y in zip(pts, pts[1:])) or abs(dur[0] - dur[1]) > 0.1:
        die(f"{root.name}: 音を重ねた動画の音声がおかしい(長さ {dur})")
    tmp.replace(dst)
