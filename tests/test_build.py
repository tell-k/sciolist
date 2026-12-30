from types import SimpleNamespace

import pytest

CH = {"n": 1, "title": "一章"}


def result(stdout="", code=0):
    return SimpleNamespace(stdout=stdout, returncode=code)


def digesta_md(c, **conf):
    (c.root / "digesta.md").write_text(
        "---\n" + "".join(f"{k}: {v}\n" for k, v in conf.items()) + "---\n", encoding="utf-8"
    )


class TestUv:
    @pytest.fixture
    def target(self, monkeypatch, tmp_path):
        from sciolib import build

        self.ran = []
        monkeypatch.setattr(build, "digesta_dir", lambda: tmp_path / "digesta")
        monkeypatch.setattr(
            build.subprocess, "run", lambda cmd, **kw: self.ran.append((cmd, kw)) or result("出力")
        )
        return build.uv

    def test_runs_script_and_writes_log(self, target, tmp_path):
        # act
        target("a.py", "plan", 3, log=tmp_path / "log/a.log")

        # assert
        assert (
            self.ran[0][0],
            self.ran[0][1]["env"]["DIGESTA"],
            (tmp_path / "log/a.log").read_text(encoding="utf-8"),
        ) == (["uv", "run", "--quiet", "a.py", "plan", "3"], str(tmp_path / "digesta"), "出力")

    def test_writes_no_log_by_default(self, target, tmp_path):
        # act
        actual = target("a.py")

        # assert
        assert (actual.stdout, list(tmp_path.iterdir())) == ("出力", [])


class TestWrite:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import build

        self.wrote = []
        monkeypatch.setattr(build.design, "style", lambda c: ("conf", "js"))
        monkeypatch.setattr(
            build.text, "check", lambda c, d: (d.get("errs", []), d.get("warns", []), 0, 0, 0)
        )
        monkeypatch.setattr(build.text, "write", lambda c, d, conf, js: self.wrote.append(d["n"]))
        return build.write

    def test_writes_chapters_without_errors(self, target, capsys):
        # act
        target(None, [{"n": 1, "warns": ["長い"]}])

        # assert
        assert (self.wrote, capsys.readouterr().out) == ([1], "ch01 注意: 長い\n")

    def test_stops_when_a_chapter_has_errors(self, target, capsys):
        # act
        with pytest.raises(SystemExit) as e:
            target(None, [{"n": 1, "errs": ["題がない"]}, {"n": 2}])

        # assert
        assert (str(e.value), self.wrote, capsys.readouterr().out) == (
            "誤り: 原稿に 1 件の誤りがある",
            [2],
            "ch01 誤り: 題がない\n",
        )


class TestTts:
    @pytest.fixture
    def target(self, monkeypatch, course):
        from sciolib import build

        self.c, self.args, self.out, self.code = course({}), [], "", 0
        monkeypatch.setattr(
            build,
            "uv",
            lambda script, *args, log: self.args.append(args) or result(self.out, self.code),
        )
        return build.tts

    def test_counts_calls(self, target, capsys):
        # arrange
        self.out = 'ch01: 未合成 3 枚\nRESULT {"calls": 1, "left": 0}\n'

        # act
        actual = target(self.c, [CH])

        # assert
        assert (actual, self.args, capsys.readouterr().out) == (
            {"calls": 1, "left": 0},
            [("plan", self.c.root / "ch01")],
            "ch01: 未合成 3 枚\n",
        )

    def test_synthesizes_up_to_limit_quietly(self, target, capsys):
        # arrange
        self.out = 'ch01: 未合成 3 枚\nRESULT {"calls": 1, "left": 2}\n'

        # act
        actual = target(self.c, [CH], limit=5, quiet=True)

        # assert
        assert (actual, self.args, capsys.readouterr().out) == (
            {"calls": 1, "left": 2},
            [("run", self.c.root / "ch01", "--max", 5)],
            "",
        )

    def test_stops_when_script_gives_no_result(self, target, capsys):
        # arrange
        self.out, self.code = "落ちた\n", 1

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [CH], quiet=True)

        # assert
        assert (str(e.value), capsys.readouterr().out) == (
            f"誤り: 音声のまとめ合成に失敗した(記録: {self.c.work / 'log/tts.log'})",
            "落ちた\n",
        )


class TestNeedExternal:
    @pytest.fixture
    def target(self):
        from sciolib.build import need_external

        return need_external

    def test_stops_until_user_is_asked(self, target, course):
        # act
        with pytest.raises(SystemExit) as e:
            target(course({}))

        # assert
        assert str(e.value).startswith("誤り: ナレーションの原稿と BGM の指示を Google(Gemini)に")

    def test_passes_once_answered(self, target, course):
        # arrange
        c = course({})
        digesta_md(c, external_api="deny")

        # act
        actual = target(c)

        # assert
        assert actual is None


class TestBgm:
    @pytest.fixture
    def target(self, monkeypatch, course, tmp_path):
        from sciolib import build

        self.c, self.code, self.wav = course({}), 0, b"wav"

        def uv(script, *args, log):
            if self.wav:
                made = self.c.root / "ch01/digest/work/bgm/bgm.wav"
                made.parent.mkdir(parents=True)
                made.write_bytes(self.wav)
            return result("作れない\n", self.code)

        monkeypatch.setattr(build, "uv", uv)
        monkeypatch.setattr(build, "digesta_dir", lambda: tmp_path / "digesta")
        return build.bgm

    def test_makes_music_once(self, target, capsys):
        # arrange
        digesta_md(self.c, external_api="allow")

        # act
        actual = [target(self.c, CH), target(self.c, CH)]

        # assert
        assert (actual, (self.c.root / "bgm.wav").read_bytes()) == ([True, False], b"wav")

    def test_stops_when_music_is_not_made(self, target):
        # arrange
        digesta_md(self.c, external_api="allow")
        self.wav = None

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, CH)

        # assert
        assert str(e.value) == "誤り: BGM を作れなかった: 作れない"


class TestInputs:
    @pytest.fixture
    def target(self, monkeypatch, tmp_path):
        from sciolib import build

        monkeypatch.setattr(build, "digesta_dir", lambda: tmp_path / "digesta")
        return build.inputs

    def test_changes_only_with_materials(self, target, course):
        # arrange
        c = course({})
        slide = c.root / "ch01/digest/slides/a.html"
        slide.parent.mkdir(parents=True)
        slide.write_text("a", encoding="utf-8")
        before = target(c, CH)
        (slide.parent / ".DS_Store").write_text("x", encoding="utf-8")
        same = target(c, CH)
        slide.write_text("b", encoding="utf-8")

        # act
        actual = target(c, CH)

        # assert
        assert (same == before, actual == before, len(actual)) == (True, False, 64)


class TestFinish:
    @pytest.fixture
    def target(self, monkeypatch, course):
        from sciolib import build

        self.c, self.added = course({}), []
        root = self.c.root / "ch01"
        (root / "output").mkdir(parents=True)
        (root / "digest/work").mkdir(parents=True)
        (root / "output/ch01_digest.mp4").write_bytes(b"mp4")
        monkeypatch.setattr(build.tick, "add", lambda root, dst, n: self.added.append(n))
        return build.finish

    def test_copies_video_without_quiz(self, target):
        # act
        target(self.c, CH)

        # assert
        assert (
            (self.c.root / "ch01/digest/work/final.mp4").read_bytes(),
            self.added,
        ) == (b"mp4", [])

    def test_adds_countdown_once(self, target):
        # arrange
        d = {**CH, "quiz": [{}, {}]}
        (self.c.root / "ch01/digest/work/final.mp4").write_bytes(b"old")

        # act
        target(self.c, d)
        target(self.c, d)

        # assert
        assert self.added == [2]

    def test_skips_countdown_when_sound_is_off(self, target):
        # arrange
        self.c.cfg["quiz_sound"] = False

        # act
        target(self.c, {**CH, "quiz": [{}]})

        # assert
        assert self.added == []


class TestBuild:
    @pytest.fixture
    def target(self, monkeypatch, tmp_path):
        from sciolib import build

        self.ds, self.plans, self.runs, self.fail, self.bgm = [], {}, {}, set(), False
        self.calls, self.limits = [], []
        self.c = SimpleNamespace(
            root=tmp_path,
            work=tmp_path / "work",
            need_approval=lambda: None,
            written=lambda nums: self.ds,
            ch=lambda d: tmp_path / f"ch{d['n']:02d}",
        )

        def tts(c, ds, limit=0, quiet=False):
            self.limits.append(limit)
            return (self.runs if limit else self.plans)[ds[0]["n"]]

        def uv(script, cmd, root, log):
            (root / "output").mkdir(parents=True, exist_ok=True)
            (root / f"output/{root.name}_digest.mp4").write_bytes(b"mp4")
            bad = root.name in self.fail
            return result("途中\n動画を作れない\n" if bad else "警告: 音が小さい\nできた\n", bad)

        monkeypatch.setattr(build, "need_external", lambda c: None)
        monkeypatch.setattr(build, "write", lambda c, ds: self.calls.append("write"))
        monkeypatch.setattr(build, "bgm", lambda c, d: self.bgm)
        monkeypatch.setattr(build, "inputs", lambda c, d: "key")
        monkeypatch.setattr(build, "tts", tts)
        monkeypatch.setattr(build, "uv", uv)
        monkeypatch.setattr(build, "finish", lambda c, d: self.calls.append(f"finish {d['n']}"))
        monkeypatch.setattr(build, "digesta_dir", lambda: tmp_path / "digesta")
        monkeypatch.setattr(build.time, "time", lambda: 100.0)
        monkeypatch.setattr(build.page, "make", lambda c, draft: self.calls.append("page"))
        return build.build

    def chapter(self, n, built=False):
        d = {"n": n, "title": f"{n}章"}
        work = self.c.ch(d) / "digest/work"
        work.mkdir(parents=True)
        if built:
            (work / "built").write_text("key", encoding="utf-8")
            (self.c.ch(d) / "output").mkdir()
            (self.c.ch(d) / f"output/ch{n:02d}_digest.mp4").write_bytes(b"mp4")
        self.ds.append(d)
        return d

    def test_stops_without_scripts(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [], 20)

        # assert
        assert str(e.value) == "誤り: 原稿(src/chNN.yaml)がまだない"

    def test_builds_changed_chapters_and_reports_failure(self, target, capsys):
        # arrange
        self.chapter(1, built=True)
        self.chapter(2)
        self.chapter(3)
        self.plans = {2: {"calls": 0, "left": 0}, 3: {"calls": 2, "left": 0}}
        self.runs = {3: {"calls": 2, "left": 1}}
        self.fail, self.bgm = {"ch02"}, True

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [], 5)

        # assert
        assert {
            "error": str(e.value),
            "calls": self.calls,
            "limits": self.limits,
            "marks": [(self.c.ch(d) / "digest/work/built").exists() for d in self.ds],
            "out": capsys.readouterr().out.splitlines(),
        } == {
            "error": "誤り: 失敗した章: ch02",
            "calls": ["write", "write", "finish 1", "finish 3", "page"],
            "limits": [0, 0, 5],
            "marks": [True, False, True],
            "out": [
                "ch01 1章: 変わっていない",
                f"ch02: 失敗: 動画を作れない(記録: {self.c.work / 'log/ch02.log'})",
                "ch03 3章: できた(0 秒)",
                "  警告: 音が小さい",
                "音声合成の呼び出し(原稿): 3 回",
            ],
        }

    def test_builds_without_failure(self, target, capsys):
        # arrange
        self.chapter(1)
        self.plans = {1: {"calls": 0, "left": 0}}

        # act
        target(self.c, [1], 5)

        # assert
        assert self.calls == ["write", "finish 1", "page"]

    def test_stops_when_calls_exceed_limit(self, target):
        # arrange
        self.chapter(1)
        self.plans = {1: {"calls": 3, "left": 0}}

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [], 2)

        # assert
        assert str(e.value).startswith(
            "誤り: 音声合成の呼び出しが上限(--max-calls 2)を超える: ここまで 0 回、ch01 に 3 回。"
        )

    def test_stops_when_leftover_slides_exceed_limit(self, target):
        # arrange
        self.chapter(1)
        self.plans = {1: {"calls": 2, "left": 0}}
        self.runs = {1: {"calls": 2, "left": 4}}

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [], 5)

        # assert
        assert str(e.value).startswith(
            "誤り: ch01: まとめて合成できなかった 4 枚を 1 枚ずつ合成すると、上限(--max-calls 5)を超える。"
        )


class TestReadcheck:
    @pytest.fixture
    def target(self, monkeypatch, course, tmp_path):
        from sciolib import build

        self.c, self.code = course({}), 0
        self.c.chapters[0]["written"] = True

        def uv(script, *args, log=None):
            if script.name == "asr.py":
                return result("聞けない\n", self.code)
            return result(f"{args[0]} t1_1: う→え\n{args[0]}: 違いのあるカード 1\n")

        monkeypatch.setattr(build, "need_external", lambda c: None)
        monkeypatch.setattr(build, "uv", uv)
        monkeypatch.setattr(build, "digesta_dir", lambda: tmp_path / "digesta")
        return build.readcheck

    def test_prints_differences_by_chapter(self, target, capsys):
        # act
        target(self.c, [])

        # assert
        assert capsys.readouterr().out == "ch01 t1_1: う→え\nch01: 違いのあるカード 1\n"

    def test_stops_when_listening_fails(self, target):
        # arrange
        self.code = 1

        # act
        with pytest.raises(SystemExit) as e:
            target(self.c, [])

        # assert
        assert str(e.value) == "誤り: 聞き取りに失敗した: 聞けない"
