import wave

import pytest

TIMELINE = """\
  0:00.00  opening (5.00s)
  0:05.00  t11_0 (5.00s)
  0:10.00  t21_0 (3.00s)
  0:13.00  t21_1 (3.00s)
  0:16.00  t21_2 (4.00s)
  0:20.00  outro (2.00s)
"""


@pytest.fixture
def chapter(tmp_path):
    """動画を作り終えた章のフォルダ(ch01)"""
    root = tmp_path / "ch01"
    (root / "digest/work").mkdir(parents=True)
    (root / "digest/work/timeline.txt").write_text(TIMELINE, encoding="utf-8")
    return root


@pytest.fixture
def ffmpeg(monkeypatch):
    """ffmpeg と ffprobe の代わり。pts に音声の時刻、durations に元と出力の長さを渡す"""

    def fake(pts, durations):
        from sciolib import tick

        answers = iter(durations)
        monkeypatch.setattr(tick.subprocess, "run", lambda cmd, check: cmd[-1].write_bytes(b"mp4"))
        monkeypatch.setattr(
            tick.subprocess, "check_output", lambda cmd, text: "\n".join(f"{x}," for x in pts)
        )
        monkeypatch.setattr(tick, "dur", lambda f: next(answers))

    return fake


class TestTimes:
    @pytest.fixture
    def target(self):
        from sciolib.tick import times

        return times

    def test_returns_three_times_in_countdown_of_last_chapter(self, target, chapter):
        # act
        actual = target(chapter / "digest/work")

        # assert
        assert actual == pytest.approx([13.12, 14.12, 15.12])


class TestNote:
    @pytest.fixture
    def target(self):
        from sciolib.tick import note

        return note

    def test_starts_from_silence(self, target):
        # act
        actual = target(880, 0.01)

        # assert
        assert (len(actual), actual[0]) == (480, 0.0)


class TestAdd:
    @pytest.fixture
    def target(self):
        from sciolib.tick import add

        return add

    def test_puts_video_with_ticks(self, target, chapter, ffmpeg):
        # arrange
        ffmpeg([0, 1024, 2048], [22.0, 22.05])
        dst = chapter / "out.mp4"

        # act
        target(chapter, dst, 1)

        # assert
        with wave.open(str(chapter / "digest/work/tick.wav")) as w:
            seconds = round(w.getnframes() / w.getframerate(), 2)
        assert (dst.read_bytes(), seconds) == (b"mp4", 16.12)

    def test_dies_when_countdowns_differ_from_quiz(self, target, chapter):
        # act
        with pytest.raises(SystemExit) as e:
            target(chapter, chapter / "out.mp4", 2)

        # assert
        assert str(e.value) == "誤り: ch01: カウントダウンが 2 問ぶん見つからない(3 音)"

    def test_dies_when_audio_is_broken(self, target, chapter, ffmpeg):
        # arrange
        ffmpeg([0, 2048], [22.0, 22.0])

        # act
        with pytest.raises(SystemExit) as e:
            target(chapter, chapter / "out.mp4", 1)

        # assert
        assert str(e.value) == "誤り: ch01: 音を重ねた動画の音声がおかしい(長さ [22.0, 22.0])"
