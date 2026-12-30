import os
import sys
from argparse import Namespace
from pathlib import Path

import pytest
import yaml

CFG = {
    "title": "試験",
    "sources": {"book": {"type": "pdf"}, "site": {"type": "web"}},
    "chapters": [{"n": n, "title": f"{n}章"} for n in (1, 2, 3, 4)],
}


@pytest.fixture
def cli(monkeypatch):
    import sciolist

    monkeypatch.setattr(sciolist, "digesta_dir", lambda: "/d")
    return sciolist


@pytest.fixture
def root(tmp_path):
    """章 2〜4 に原稿がある教材のフォルダ"""
    (tmp_path / "src").mkdir()
    (tmp_path / "course.yaml").write_text(yaml.safe_dump(CFG, allow_unicode=True), encoding="utf-8")
    for n in (2, 3, 4):
        (tmp_path / f"src/ch{n:02d}.yaml").write_text("slides: [1]\n", encoding="utf-8")
    return tmp_path


class TestCmdInit:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        monkeypatch.setattr(cli.secrets, "token_hex", lambda n: "abc123")
        return cli.cmd_init

    def test_creates_once(self, target, tmp_path, capsys):
        # arrange
        root = tmp_path / "kyozai"

        # act
        target(Namespace(course=str(root)))
        target(Namespace(course=str(root)))

        # assert
        expected = {
            "out": [
                f"作成: {root / 'course.yaml'}",
                f"作成: {root / 'digesta.md'}",
                "digesta: /d",
                f"そのまま: {root / 'course.yaml'}",
                f"そのまま: {root / 'digesta.md'}",
                "digesta: /d",
            ],
            "key": True,
            "src": True,
        }
        actual = {
            "out": capsys.readouterr().out.splitlines(),
            "key": "kyozai-abc123" in (root / "course.yaml").read_text(encoding="utf-8"),
            "src": (root / "src").is_dir(),
        }
        assert expected == actual


class TestCmdStatus:
    @pytest.fixture
    def target(self, cli):
        return cli.cmd_status

    def test_prints_state(self, target, root, capsys):
        # arrange
        (root / "work/sources/book").mkdir(parents=True)
        (root / "work/sources/book/source.json").write_text("{}", encoding="utf-8")
        for n, at in ((3, 1000), (4, 3000)):  # 章 3 は動画が原稿より古く、章 4 は新しい
            mp4 = root / f"ch{n:02d}/digest/work/final.mp4"
            mp4.parent.mkdir(parents=True)
            mp4.write_bytes(b"")
            os.utime(mp4, (at, at))
            os.utime(root / f"src/ch{n:02d}.yaml", (2000, 2000))

        # act
        target(Namespace(course=str(root)))

        # assert
        expected = [
            f"試験({root.resolve()})",
            "digesta: /d",
            "ユーザーの了承: 読み手の仕事への置き換え まだ、章立て まだ、スライドのデザイン まだ、視聴ページの構成 まだ",
            "外部送信(external_api): ask",
            "資料 book: 取り込み済み",
            "資料 site: 未取り込み",
            "  ch01 第1章 1章: 原稿なし",
            "  ch02 第2章 2章: 動画なし",
            "  ch03 第3章 3章: 原稿のほうが新しい",
            "  ch04 第4章 4章: 動画あり",
        ]
        assert expected == capsys.readouterr().out.splitlines()


class TestCmdIngest:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        self.done = []
        monkeypatch.setattr(cli.ingest, "ingest", lambda c, s: (s, "src"))
        monkeypatch.setattr(cli.ingest, "outline", lambda *a: self.done.append(a))
        return cli.cmd_ingest

    @pytest.mark.parametrize(
        ("names", "expected"),
        [([], [("book", "src"), ("site", "src")]), (["site"], [("site", "src")])],
    )
    def test_ingests(self, target, root, names, expected):
        # act
        target(Namespace(course=str(root), names=names))

        # assert
        assert expected == self.done

    def test_unknown_name(self, target, root):
        # act, assert
        with pytest.raises(SystemExit, match="sources にない名前: x"):
            target(Namespace(course=str(root), names=["x"]))


class TestCmdShot:
    @pytest.fixture
    def target(self, cli, monkeypatch, root):
        class Image:
            def save(self, f):
                f.write_bytes(b"png")

        monkeypatch.setattr(cli.ingest, "form", lambda cfg: cfg["type"])
        monkeypatch.setattr(cli.ingest, "folder", lambda c, name: root / "work/sources" / name)
        monkeypatch.setattr(cli.ingest, "paged", lambda c, name: "pdf")
        monkeypatch.setattr(cli.ingest, "pdf_image", lambda c, pdf, n, dpi: Image())
        return cli.cmd_shot

    def test_pdf(self, target, root, capsys):
        # act
        target(Namespace(course=str(root), name="book", unit=7))

        # assert
        expected = {"out": f"{root.resolve() / 'work/shots/book_007.png'}\n", "image": b"png"}
        actual = {
            "out": capsys.readouterr().out,
            "image": (root / "work/shots/book_007.png").read_bytes(),
        }
        assert expected == actual

    def test_web(self, target, root, capsys):
        # arrange
        (root / "work/sources/site").mkdir(parents=True)
        (root / "work/sources/site/shot_2.png").write_bytes(b"")

        # act
        target(Namespace(course=str(root), name="site", unit=2))

        # assert
        assert capsys.readouterr().out == f"{root / 'work/sources/site/shot_2.png'}\n"

    @pytest.mark.parametrize(
        ("name", "message"), [("x", "sources にない名前: x"), ("site", "がない")]
    )
    def test_invalid(self, target, root, name, message):
        # act, assert
        with pytest.raises(SystemExit, match=message):
            target(Namespace(course=str(root), name=name, unit=2))


class TestCmdCheck:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        results = {
            2: ([], [], 300, 65.0, None),
            3: (["長い"], ["読み"], 0, 0.0, None),
        }
        monkeypatch.setattr(cli.text, "check", lambda c, d: results[d["n"]])
        monkeypatch.setattr(cli.text, "speed", lambda c: 1.2)
        monkeypatch.setattr(cli.text, "CPS", 5)
        return cli.cmd_check

    def test_reports(self, target, root, capsys):
        # act
        ok = [
            target(Namespace(course=str(root), nums=["2"])),
            target(Namespace(course=str(root), nums=["2", "3"])),
        ]

        # assert
        expected = {
            "ok": [True, False],
            "out": [
                "ch02 第2章 2章: 原稿 300 字、見積もり 1分05秒",
                "合計 1分05秒(ナレーション 1.2 倍速。1 分で約 360 字)",
                "ch02 第2章 2章: 原稿 300 字、見積もり 1分05秒",
                "ch03 第3章 3章: 誤り 1 件",
                "  誤り: 長い",
                "  注意: 読み",
                "合計 1分05秒(ナレーション 1.2 倍速。1 分で約 360 字)",
            ],
        }
        actual = {"ok": ok, "out": capsys.readouterr().out.splitlines()}
        assert expected == actual


class TestCmdPreview:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        monkeypatch.setattr(cli.design, "preview", lambda c, name, over: f"{name} {over}")
        return cli.cmd_preview

    @pytest.mark.parametrize(
        ("opts", "expected"),
        [
            (None, "design {}\n"),
            (["accent=#a8326f", "size=40"], "design {'accent': '#a8326f', 'size': 40}\n"),
        ],
    )
    def test_overrides(self, target, root, capsys, opts, expected):
        # act
        target(Namespace(course=str(root), name="design", set=opts))

        # assert
        assert expected == capsys.readouterr().out


class TestCmdPage:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        self.made = []
        monkeypatch.setattr(cli.page, "make", lambda c, *a: self.made.append((c.title, *a)))
        return cli.cmd_page

    def test_makes_page(self, target, root):
        # act
        target(Namespace(course=str(root), draft=True, share=False))

        # assert
        assert self.made == [("試験", True, False)]


class TestCmdTts:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        self.written = []
        monkeypatch.setattr(cli.build, "write", lambda c, ds: self.written.append(len(ds)))
        monkeypatch.setattr(cli.build, "tts", lambda c, ds: {"calls": 12})
        return cli.cmd_tts

    def test_counts_calls(self, target, root, capsys):
        # arrange
        args = Namespace(course=str(root), nums=[])

        # act
        target(args)
        (root / "bgm.wav").write_bytes(b"")
        target(args)

        # assert
        expected = (
            [3, 3],
            "呼び出しの見込み: 12 回(ほかに BGM で 1 回)\n呼び出しの見込み: 12 回\n",
        )
        assert expected == (self.written, capsys.readouterr().out)


class TestCmdServe:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        self.ran = []
        monkeypatch.setattr(cli.os, "execv", lambda exe, argv: self.ran.append((exe, argv[2:])))
        return cli.cmd_serve

    @pytest.mark.parametrize(
        ("platform", "host", "exe", "rest"),
        [
            ("darwin", None, "/usr/bin/python3", []),
            ("linux", "127.0.0.1", sys.executable, ["127.0.0.1"]),
        ],
    )
    def test_runs_server(self, target, root, monkeypatch, platform, host, exe, rest):
        # arrange
        monkeypatch.setattr(sys, "platform", platform)

        # act
        target(Namespace(course=str(root), port=8765, host=host))

        # assert
        assert self.ran == [(exe, [str(root.resolve()), "8765", *rest])]


class TestMain:
    @pytest.fixture
    def target(self, cli, monkeypatch):
        self.called = []

        def record(name, result=None):
            return lambda *a: self.called.append((name, *a)) or result

        monkeypatch.setattr(cli, "Course", lambda d: f"C:{d}")
        monkeypatch.setattr(cli, "cmd_check", lambda a: self.called.append(("check", a.nums)))
        monkeypatch.setattr(cli, "cmd_tts", lambda a: False)
        monkeypatch.setattr(cli.intake, "add", record("add"))
        monkeypatch.setattr(cli.build, "build", record("build"))
        monkeypatch.setattr(cli.build, "readcheck", record("read"))
        monkeypatch.setattr(cli.howto, "make", record("howto"))
        monkeypatch.setattr(cli.pack, "pack", record("pack", Path("a.zip")))

        def run(*argv):
            monkeypatch.setattr(sys, "argv", ["sciolist.py", *argv])
            return cli.main()

        return run

    @pytest.mark.parametrize(
        ("argv", "expected"),
        [
            (["check", "k", "1"], ("check", ["1"])),
            (["add", "k", "a.pdf", "b.pdf"], ("add", "k", ["a.pdf", "b.pdf"])),
            (["build", "k", "2", "--max-calls", "5"], ("build", "C:k", ["2"], 5)),
            (["read", "k"], ("read", "C:k", [])),
            (["howto", "k", "--shots"], ("howto", "C:k", True)),
            (["pack", "k", "--share"], ("pack", "C:k", True)),
        ],
    )
    def test_dispatches(self, target, argv, expected):
        # act
        target(*argv)

        # assert
        assert self.called == [expected]

    def test_exits_1_when_command_fails(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target("tts", "k")

        # assert
        assert e.value.code == 1
