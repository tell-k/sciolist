import importlib
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def tb(monkeypatch, tmp_path):
    """digesta と文字起こしを偽物にして、tts_batch を読み込む"""
    home = tmp_path / "digesta"
    (home / "scripts/digestlib").mkdir(parents=True)
    (home / "scripts/digestlib/narration.py").write_text("def voice_ready(): ...\n", "utf-8")
    common = SimpleNamespace(Ep=None, fresh=None, mark=None, dur_of=None)
    narration = SimpleNamespace(narr_key=None, voice_ready=None, apply_yomi=None, tts=None)
    fakes = {
        "asr": SimpleNamespace(audio=lambda wav: f"audio:{wav}"),
        "digestlib": SimpleNamespace(common=common, narration=narration),
        "digestlib.common": common,
        "digestlib.narration": narration,
    }
    for name, mod in fakes.items():
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setenv("DIGESTA", str(home))
    monkeypatch.setattr(sys, "path", list(sys.path))
    sys.modules.pop("tts_batch", None)
    yield importlib.import_module("tts_batch")
    sys.modules.pop("tts_batch", None)


def episode(tmp_path, cards=None, narration="gemini"):
    return SimpleNamespace(
        name="ch01",
        cfg={"narration": narration},
        work=tmp_path / "work",
        narration=lambda: (cards or {}, {"要求": "ようきゅう"}),
        need_external=lambda what: None,
    )


class TestKana:
    @pytest.fixture
    def target(self, tb):
        return tb.kana

    def test_keeps_only_reading(self, target):
        # act
        actual = [target("要求、ABC 1つ。"), target("カード")]

        # assert
        assert actual == ["ようきゅうabc1つ", "かーど"]


class TestWordsOf:
    @pytest.fixture
    def target(self, tb, monkeypatch):
        self.made = []

        class WhisperModel:
            def __init__(model, *args, **kw):
                self.made.append(args)

            def transcribe(model, audio, **kw):
                word = SimpleNamespace(start=0.0, end=1.0, word=audio)
                return [SimpleNamespace(words=[word]), SimpleNamespace(words=None)], None

        monkeypatch.setitem(
            sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=WhisperModel)
        )
        return tb.words_of

    def test_returns_words_and_loads_model_once(self, target):
        # act
        actual = [target("a.wav"), target("b.wav")]

        # assert
        assert (actual, self.made) == (
            [[(0.0, 1.0, "audio:a.wav")], [(0.0, 1.0, "audio:b.wav")]],
            [("small",)],
        )


class TestSilences:
    @pytest.fixture
    def target(self, tb, monkeypatch):
        err = "silence_start: 1.5\nsilence_end: 2.25 | silence_duration: 0.75\nsilence_start: 4\n"
        monkeypatch.setattr(tb.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stderr=err))
        return tb.silences

    def test_pairs_starts_with_ends(self, target):
        # act
        actual = target("a.wav")

        # assert
        assert actual == [(1.5, 2.25)]


class TestSplit:
    @pytest.fixture
    def target(self, tb, monkeypatch):
        self.words, self.sil = [], []
        monkeypatch.setattr(tb.digest, "dur_of", lambda wav: 3.0)
        monkeypatch.setattr(tb, "words_of", lambda wav: self.words)
        monkeypatch.setattr(tb, "silences", lambda wav: self.sil)
        return tb.split

    def test_cuts_at_silence_between_texts(self, target):
        # arrange
        self.words = [(0.0, 1.0, "あいう"), (1.0, 2.0, "、"), (2.0, 3.0, "えおか")]
        self.sil = [(1.0, 2.0)]

        # act
        actual = target("a.wav", ["あいう", "えおか"])

        # assert
        assert actual == ([(0.0, 1.3), (1.7, 3.0)], [1.0, 1.0])

    def test_fails_when_text_is_not_heard(self, target):
        # act
        with pytest.raises(ValueError) as e:
            target("a.wav", ["あいう", "えおか"])

        # assert
        assert str(e.value) == "1 番目の切れ目の前後が聞き取りと合わない"

    def test_fails_without_silence(self, target):
        # arrange
        self.words = [(0.0, 3.0, "あいうえおか")]

        # act
        with pytest.raises(ValueError) as e:
            target("a.wav", ["あいう", "えおか"])

        # assert
        assert str(e.value) == "1 番目の切れ目(1.50〜1.50s)に無音がない"

    def test_fails_when_cuts_share_a_silence(self, target):
        # arrange
        self.words = [(0.0, 3.0, "あいう")]
        self.sil = [(0.5, 2.5)]

        # act
        with pytest.raises(ValueError) as e:
            target("a.wav", ["あ", "い", "う"])

        # assert
        assert str(e.value) == "切れ目の順序が合わない"


class TestMisread:
    @pytest.fixture
    def target(self, tb):
        return tb.misread

    def test_allows_small_slips_in_short_text(self, target):
        # act
        actual = [target("あ" * 10, 0.9), target("あ" * 10, 0.5), target("あ" * 40, 0.5)]

        # assert
        assert actual == [False, False, True]


class TestCut:
    @pytest.fixture
    def target(self, tb, monkeypatch):
        self.ran = []
        monkeypatch.setattr(tb.subprocess, "run", lambda cmd, **kw: self.ran.append((cmd, kw)))
        return tb.cut

    def test_cuts_range_with_ffmpeg(self, target):
        # act
        target("a.wav", 1, 2.5, "b.wav")

        # assert
        assert (self.ran[0][0][5:10], self.ran[0][0][-1], self.ran[0][1]) == (
            ["a.wav", "-ss", "1.000", "-to", "2.500"],
            "b.wav",
            {"check": True},
        )


class TestGroupsOf:
    @pytest.fixture
    def target(self, tb, monkeypatch):
        monkeypatch.setattr(tb, "LIMIT", 5)
        monkeypatch.setattr(tb.digest, "apply_yomi", lambda text, yomi: text.replace("要", "よ"))
        monkeypatch.setattr(tb.digest, "voice_ready", lambda ep, name, spoken: name == "done")
        return tb.groups_of

    def test_groups_unsynthesized_cards_by_length(self, target, tmp_path):
        # arrange
        ep = episode(tmp_path, {"a": "要い", "done": "かき", "b": "うえ", "c": "おか"})

        # act
        actual = target(ep)

        # assert
        assert actual == [[("a", "よい"), ("b", "うえ")], [("c", "おか")]]

    def test_returns_nothing_when_all_are_ready(self, target, tmp_path):
        # act
        actual = target(episode(tmp_path, {"done": "かき"}))

        # assert
        assert actual == []


class TestRun:
    @pytest.fixture
    def target(self, tb, monkeypatch, tmp_path):
        self.eps, self.groups, self.cuts, self.marks, self.tts = {}, [], [], [], []

        def tts(ep, text, tmp):
            self.tts.append(text)
            if text == "だめ":
                sys.exit("合成できない")
            tmp.write_bytes(b"wav")

        def split(wav, texts):
            if texts[0] == "きれない":
                raise ValueError("無音がない")
            return [(0.0, 1.0), (1.0, 2.0)], [0.2 if texts[0] == "ちがう" else 1.0, 1.0]

        monkeypatch.setattr(tb.digest, "Ep", lambda path: self.eps[path])
        monkeypatch.setattr(tb.digest, "tts", tts)
        monkeypatch.setattr(tb.digest, "dur_of", lambda wav: 2.0)
        monkeypatch.setattr(tb.digest, "narr_key", lambda ep, spoken: f"key:{spoken}")
        monkeypatch.setattr(tb.digest, "mark", lambda dst, key: self.marks.append(key))
        monkeypatch.setattr(tb, "groups_of", lambda ep: self.groups)
        monkeypatch.setattr(tb, "split", split)
        monkeypatch.setattr(tb, "misread", lambda text, rate: rate < 0.7)
        monkeypatch.setattr(tb, "cut", lambda wav, a, b, dst: self.cuts.append((dst.name, a, b)))
        self.tb = tb
        return tb.run

    def synthesized(self, ep, group):
        """組の音声が、前の実行でできていることにする"""
        import hashlib

        text = "\n\n".join(t for _, t in group)
        (ep.work / "narr_batch").mkdir(parents=True, exist_ok=True)
        (ep.work / f"narr_batch/{hashlib.sha256(text.encode()).hexdigest()[:16]}.wav").touch()

    def test_counts_calls_without_synthesizing(self, target, tmp_path, capsys):
        # arrange
        self.eps = {"a": episode(tmp_path / "a", narration="say"), "b": episode(tmp_path / "b")}
        self.groups = [[("t1", "あ")], [("t2", "い"), ("t3", "う")]]
        self.synthesized(self.eps["b"], self.groups[0])

        # act
        actual = target(["a", "b"], False, 0)

        # assert
        assert (actual, self.tts, capsys.readouterr().out.splitlines()) == (
            1,
            [],
            [
                "ch01: narration が say なので、まとめ合成はしない",
                "ch01: 未合成 3 枚 → 2 組(呼び出し 1 回)",
            ],
        )

    def test_synthesizes_and_cuts_groups(self, target, tmp_path, capsys):
        # arrange
        ep = self.eps["a"] = episode(tmp_path)
        self.groups = [
            [("t1", "ひとつ")],
            [("t2", "きれない"), ("t3", "あ")],
            [("t4", "ちがう"), ("t5", "い")],
            [("t6", "う"), ("t7", "え")],
            [("t8", "だめ")],
            [("t9", "お")],
        ]
        for g in self.groups[1:4]:
            self.synthesized(ep, g)

        # act
        actual = target(["a"], True, 9)

        # assert
        assert {
            "used": actual,
            "tts": self.tts,
            "cuts": self.cuts,
            "marks": self.marks,
            "out": capsys.readouterr().out.splitlines()[1:],
        } == {
            "used": 2,
            "tts": ["ひとつ", "だめ"],
            "cuts": [("t1.wav", 0.0, 2.0), ("t6.wav", 0.0, 1.0), ("t7.wav", 1.0, 2.0)],
            "marks": ["key:ひとつ", "key:う", "key:え"],
            "out": [
                "  t1〜t1: 1 枚、2.0s、一致率の最小 100%",
                "  t2〜t3: 切り分けられない(無音がない)。この組は 1 枚ずつの合成に任せる",
                "  t4〜t5: 聞き取りが原稿と合わない(t4 20%)。この組は 1 枚ずつの合成に任せる",
                "  t6〜t7: 2 枚、2.0s、一致率の最小 100%",
                "  合成に失敗したので止める: 合成できない",
            ],
        }

    def test_stops_at_call_limit(self, target, tmp_path, capsys):
        # arrange
        self.eps = {"a": episode(tmp_path / "a"), "b": episode(tmp_path / "b")}
        self.groups = [[("t1", "あ")]]

        # act
        actual = target(["a", "b"], True, 1)

        # assert
        assert (actual, self.tts, capsys.readouterr().out.splitlines()[-1]) == (
            1,
            ["あ"],
            "呼び出し回数の上限 1 に達したので止める",
        )


class TestSelftest:
    @pytest.fixture
    def target(self, tb, monkeypatch, tmp_path):
        self.ran = []

        def split(wav, texts):
            if len(texts) == 1:
                raise ValueError("無音がない")
            return [(0.0, 1.0), (1.0, 2.5), (3.0, 4.0)], [1.0, 0.8, 1.0]

        monkeypatch.setattr(tb, "LIMIT", 3)
        monkeypatch.setattr(tb.tempfile, "mkdtemp", lambda: str(tmp_path / "tmp"))
        monkeypatch.setattr(tb.subprocess, "run", lambda cmd, **kw: self.ran.append(cmd[-1]))
        monkeypatch.setattr(tb.digest, "apply_yomi", lambda text, yomi: text)
        monkeypatch.setattr(tb.digest, "dur_of", lambda wav: 1.0)
        monkeypatch.setattr(tb, "split", split)
        cards = {"a": "あ", "b": "い", "c": "う", "d": "え", "none": "お"}
        ep = episode(tmp_path, cards)
        (tmp_path / "tmp").mkdir()
        (ep.work / "narr_raw").mkdir(parents=True)
        for name in "abcd":
            (ep.work / f"narr_raw/{name}.wav").touch()
        monkeypatch.setattr(tb.digest, "Ep", lambda path: ep)
        return tb.selftest

    def test_reports_gap_from_original_cuts(self, target, tmp_path, capsys):
        # act
        target("ch01")

        # assert
        assert (
            [x.rsplit("/", 1)[-1] for x in self.ran],
            (tmp_path / "tmp/g0.txt").read_text(encoding="utf-8").count("file '"),
            capsys.readouterr().out.splitlines(),
        ) == (
            ["g0.wav", "g1.wav"],
            3,
            [
                "  b: 元の切れ目 2.00s、切り分け 2.50〜3.00s(ずれ 0.50s)",
                "組 0: 3 枚、一致率の最小 80%",
                "組 1: 失敗 無音がない",
                "最大のずれ 99.00s",
            ],
        )
