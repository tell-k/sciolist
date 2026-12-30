import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml


@pytest.fixture
def make(tmp_path):
    """course.yaml(cfg)と src/chNN.yaml(src={番号: 中身})を置いた教材のフォルダ"""

    def _make(cfg, src=None):
        (tmp_path / "src").mkdir()
        (tmp_path / "course.yaml").write_text(
            yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8"
        )
        for n, body in (src or {}).items():
            (tmp_path / f"src/ch{n:02d}.yaml").write_text(
                yaml.safe_dump(body, allow_unicode=True), encoding="utf-8"
            )
        return tmp_path

    return _make


def digesta(d, ready=True):
    """digesta の skill に見えるフォルダ。ready でなければ、古い版"""
    f = d / "scripts/digestlib/narration.py"
    f.parent.mkdir(parents=True)
    f.write_text("def voice_ready(): ...\n" if ready else "def old(): ...\n", encoding="utf-8")
    return d


CFG = {
    "title": " 試験 ",
    "chapter_label": "Part {n}",
    "sources": {"a": {}},
    "approved": {"apply": "2026-12-01"},
    "extras": {"howto": False},
    "chapters": [
        {"n": 0, "kind": "overview", "title": "全体"},
        {"n": 1, "title": "<b>一 章</b>", "source": {"id": "a"}},
        {"n": 2, "title": "二", "label": "L 2", "source": [{"id": "a"}]},
    ],
}


class TestDie:
    @pytest.fixture
    def target(self):
        from sciolib.common import die

        return die

    def test_exits_with_message(self, target):
        # arrange
        msg = "だめ"

        # act
        with pytest.raises(SystemExit) as e:
            target(msg)

        # assert
        assert e.value.code == "誤り: だめ"


class TestPlain:
    @pytest.fixture
    def target(self):
        from sciolib.common import plain

        return plain

    def test_removes_tags(self, target):
        # arrange
        values = ["<b>太字</b>と<br>改行", None]

        # act
        actual = [target(v) for v in values]

        # assert
        assert actual == ["太字と改行", ""]


class TestNatural:
    @pytest.fixture
    def target(self):
        from sciolib.common import natural

        return natural

    def test_sorts_numbers_by_value(self, target):
        # arrange
        names = ["10.png", "B.png", "2.png"]

        # act
        actual = sorted(names, key=target)

        # assert
        assert actual == ["2.png", "10.png", "B.png"]


class TestReadYaml:
    @pytest.fixture
    def target(self):
        from sciolib.common import read_yaml

        return read_yaml

    def test_reads(self, target, tmp_path):
        # arrange
        (tmp_path / "a.yaml").write_text("x: 1\n", encoding="utf-8")
        (tmp_path / "empty.yaml").write_text("", encoding="utf-8")

        # act
        actual = [target(tmp_path / "a.yaml"), target(tmp_path / "empty.yaml")]

        # assert
        assert actual == [{"x": 1}, {}]

    def test_broken(self, target, tmp_path):
        # arrange
        (tmp_path / "bad.yaml").write_text("x: [1\n", encoding="utf-8")

        # act, assert
        with pytest.raises(SystemExit, match="YAML として読めない"):
            target(tmp_path / "bad.yaml")


class TestFrontmatter:
    @pytest.fixture
    def target(self):
        from sciolib.common import frontmatter

        return frontmatter

    def test_reads(self, target, tmp_path):
        # arrange
        (tmp_path / "a.md").write_text("---\nexternal_api: allow\n---\n本文\n", encoding="utf-8")
        (tmp_path / "empty.md").write_text("---\n\n---\n本文\n", encoding="utf-8")
        (tmp_path / "plain.md").write_text("本文\n", encoding="utf-8")

        # act
        actual = [target(tmp_path / x) for x in ("a.md", "empty.md", "plain.md", "none.md")]

        # assert
        assert actual == [{"external_api": "allow"}, {}, {}, {}]


class TestDur:
    @pytest.fixture
    def target(self):
        from sciolib.common import dur

        return dur

    def test_reads_seconds_from_ffprobe(self, target, monkeypatch):
        # arrange
        from sciolib import common

        monkeypatch.setattr(
            common.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="12.5\n")
        )

        # act
        actual = target("a.mp4")

        # assert
        assert actual == 12.5


class TestDigestaDir:
    @pytest.fixture
    def target(self, monkeypatch, tmp_path):
        from sciolib import common

        monkeypatch.delenv("DIGESTA", raising=False)
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
        monkeypatch.setattr(common, "SKILL", tmp_path / "repo/skills/sciolist")
        return common.digesta_dir

    def test_env(self, target, monkeypatch, tmp_path):
        # arrange
        monkeypatch.setenv("DIGESTA", str(digesta(tmp_path / "d")))

        # act
        actual = target()

        # assert
        assert actual == tmp_path / "d"

    def test_env_too_old(self, target, monkeypatch, tmp_path):
        # arrange
        monkeypatch.setenv("DIGESTA", str(digesta(tmp_path / "d", ready=False)))

        # act, assert
        with pytest.raises(SystemExit, match=f"探した場所: {tmp_path / 'd'}$"):
            target()

    def test_plugin(self, target, tmp_path):
        # arrange
        digesta(tmp_path / "p/skills/digesta")
        reg = tmp_path / "claude/plugins/installed_plugins.json"
        reg.parent.mkdir(parents=True)
        reg.write_text(
            json.dumps(
                {
                    "plugins": {
                        "other@x": [{"installPath": str(tmp_path / "o")}],
                        "digesta@tell-k": [{}, {"installPath": str(tmp_path / "p")}],
                    }
                }
            ),
            encoding="utf-8",
        )

        # act
        actual = target()

        # assert
        assert actual == tmp_path / "p/skills/digesta"

    def test_not_found(self, target):
        # act, assert
        with pytest.raises(SystemExit, match="digesta\\(0.20.0 以降\\)が見つからない"):
            target()


class TestCourse:
    @pytest.fixture
    def target(self):
        from sciolib.common import Course

        return Course

    def test_init(self, target, make):
        # arrange
        root = make(CFG, src={1: {"slides": [1]}})

        # act
        c = target(root)

        # assert
        expected = {
            "title": "試験",
            "label": "試験",
            "chapters": [
                ("全体像", "overview", [], False, 0),
                ("Part 1", "chapter", [{"id": "a"}], True, 1),
                ("L 2", "chapter", [{"id": "a"}], False, 2),
            ],
            "slides": [1],
        }
        actual = {
            "title": c.title,
            "label": c.label,
            "chapters": [
                (d["label"], d["kind"], d["source"], d["written"], d["pos"]) for d in c.chapters
            ],
            "slides": c.chapters[1]["slides"],
        }
        assert expected == actual

    def test_no_file(self, target, tmp_path):
        # act, assert
        with pytest.raises(SystemExit, match="先に init を実行する"):
            target(tmp_path)

    @pytest.mark.parametrize(
        ("cfg", "src", "message"),
        [
            ({}, None, "title が空"),
            ({"chapters": [{"n": "1"}]}, None, "n は 0〜99 の整数"),
            ({"chapters": [{"n": 1, "title": "a"}, {"n": 1}]}, None, "n: 1 が 2 つある"),
            ({"chapters": [{"n": 1, "kind": "x"}]}, None, "kind は"),
            ({"chapters": [{"n": 1}]}, None, "title がない"),
            ({"chapters": [{"n": 1, "title": "a"}]}, {1: {"title": "b"}}, "ch01.yaml の title は"),
            ({"chapters": [{"n": 1, "title": "a", "source": {"id": "b"}}]}, None, "sources にない"),
            ({"extras": {"quiz": True}}, None, "extras に書けるのは"),
            (
                {"chapters": [{"n": 1, "title": "a"}], "extras": {"howto": True}},
                None,
                "必ず付ける動画がない: はじめに",
            ),
        ],
    )
    def test_invalid(self, target, make, cfg, src, message):
        # arrange
        root = make({"title": "試験", **cfg} if cfg else {}, src)

        # act, assert
        with pytest.raises(SystemExit, match=message):
            target(root)

    def test_pick(self, target, make):
        # arrange
        c = target(make(CFG))

        # act
        actual = [[d["n"] for d in c.pick(nums)] for nums in ([], ["2", "0"])]

        # assert
        assert actual == [[0, 1, 2], [2, 0]]

    def test_pick_unknown(self, target, make):
        # arrange
        c = target(make(CFG))

        # act, assert
        with pytest.raises(SystemExit, match="chapters にない番号: \\[9\\]"):
            c.pick(["9"])

    def test_written(self, target, make):
        # arrange
        c = target(make(CFG, src={1: {"slides": [1]}}))

        # act
        actual = [[d["n"] for d in c.written(nums)] for nums in ([], ["1"])]

        # assert
        assert actual == [[1], [1]]

    def test_written_without_script(self, target, make):
        # arrange
        c = target(make(CFG))

        # act, assert
        with pytest.raises(SystemExit, match="原稿がない: src/ch02.yaml"):
            c.written(["2"])

    def test_paths(self, target, make):
        # arrange
        c = target(make(CFG))

        # act
        actual = [c.ch(c.chapters[1]), c.video_name(c.chapters[1])]

        # assert
        assert actual == [c.root / "ch01", "01_Part1_一章.mp4"]

    def test_waiting(self, target, make):
        # arrange
        c = target(make(CFG))

        # act
        actual = c.waiting()

        # assert
        assert actual == ["outline", "design", "page"]

    def test_need_approval_passes_when_all_approved(self, target, make):
        # arrange
        gates = ("apply", "outline", "design", "page")
        c = target(make({**CFG, "approved": dict.fromkeys(gates, "2026-12-01")}))

        # act
        actual = c.need_approval()

        # assert
        assert actual is None

    def test_need_approval(self, target, make):
        # arrange
        c = target(make({"title": "試験"}))

        # act, assert
        with pytest.raises(SystemExit, match="読み手の仕事への置き換え\\(apply\\)、章立て"):
            c.need_approval()
