from pathlib import Path

import pytest
import yaml


def write(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def tree(root):
    return sorted(str(f.relative_to(root)) for f in root.rglob("*") if f.is_file())


class TestKindOf:
    @pytest.fixture
    def target(self):
        from sciolib.intake import kind_of

        return kind_of

    def test_by_suffix(self, target):
        # arrange
        names = ["a.PDF", "a.docx", "a.md", "a.heic", "a.xyz"]

        # act
        actual = [target(Path(x)) for x in names]

        # assert
        assert actual == ["pdf", "office", "text", "image", None]


class TestFilesIn:
    @pytest.fixture
    def target(self):
        from sciolib.intake import files_in

        return files_in

    def test_lists_folder_in_natural_order(self, target, tmp_path):
        # arrange
        for name in ("10.png", "2.png", ".hidden", "~$lock.docx", ".git/config", "sub/a.pdf"):
            write(tmp_path / "box" / name)

        # act
        actual = [
            [str(f.relative_to(tmp_path)) for f in target(tmp_path / "box")],
            target(tmp_path / "box/2.png"),
        ]

        # assert
        assert actual == [["box/2.png", "box/10.png", "box/sub/a.pdf"], [tmp_path / "box/2.png"]]


class TestPut:
    @pytest.fixture
    def target(self):
        from sciolib.intake import put

        return put

    def test_copies_once(self, target, tmp_path):
        # arrange
        src = write(tmp_path / "a.pdf", b"A")

        # act
        target(src, tmp_path / "to/a.pdf")
        target(src, tmp_path / "to/a.pdf")

        # assert
        assert (tmp_path / "to/a.pdf").read_bytes() == b"A"

    def test_different_file_exists(self, target, tmp_path):
        # arrange
        src = write(tmp_path / "a.pdf", b"A")
        write(tmp_path / "to/a.pdf", b"B")

        # act, assert
        with pytest.raises(SystemExit, match="中身の違うファイルがもうある"):
            target(src, tmp_path / "to/a.pdf")


class TestAdd:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import intake

        # Markdown は、隣の fig.png を使っていることにする
        monkeypatch.setattr(
            intake.textdoc,
            "images",
            lambda f: [f.parent / "fig.png"] if f.suffix == ".md" else [],
        )
        return intake.add

    @pytest.fixture
    def root(self, tmp_path):
        def make(sources=None):
            write(
                tmp_path / "kyozai/course.yaml",
                yaml.safe_dump({"title": "試験", "sources": sources}).encode(),
            )
            return tmp_path / "kyozai"

        return make

    def printed(self, capsys):
        """出力のうち、course.yaml に書く内容"""
        out = capsys.readouterr().out
        return yaml.safe_load(out.split("埋める:\n\n")[1].split("\n飛ばした")[0])["sources"], out

    def test_first_file_is_main(self, target, root, tmp_path, capsys):
        # arrange
        src = write(tmp_path / "in/本.pdf")

        # act
        target(root(), [str(src)])

        # assert
        sources, out = self.printed(capsys)
        expected = {
            "sources": {
                "main": {
                    "type": "pdf",
                    "path": "sources/本.pdf",
                    "title": "本",
                    "cite": "",
                    "terms": "",
                    "embed_text": True,
                }
            },
            "files": ["course.yaml", "sources/本.pdf"],
            "noted": False,
        }
        actual = {
            "sources": sources,
            "files": tree(tmp_path / "kyozai"),
            "noted": "いまある資料" in out or "飛ばした" in out,
        }
        assert expected == actual

    def test_many(self, target, root, tmp_path, capsys):
        # arrange
        have = {"main": {"path": "sources/a.pdf"}, "web": {"url": "https://e.x/a"}, "draft": {}}
        write(tmp_path / "kyozai/sources/a.pdf", b"A")
        box = tmp_path / "in/box"
        write(box / "main.pdf", b"1")
        write(box / "sub/main.pdf", b"2")
        write(box / "資料.docx")
        write(box / "note.md")
        write(box / "fig.png")
        write(box / "x/1.png", b"x")
        write(box / "y/1.png", b"y")
        write(box / "junk.xyz")
        items = ["https://e.x/a", "https://e.x/new", str(write(tmp_path / "in/a.pdf", b"A")), box]

        # act
        target(root(have), map(str, items))

        # assert
        sources, out = self.printed(capsys)
        expected = {
            "sources": {
                "s3": ("web", "https://e.x/new"),
                "main-2": ("pdf", "sources/main.pdf"),
                "note": ("text", "sources/note/note.md"),
                "main-3": ("pdf", "sources/main-3/main.pdf"),
                "s7": ("office", "sources/資料.docx"),
                "images": ("image", "sources/images"),
            },
            "files": [
                "course.yaml",
                "sources/a.pdf",
                "sources/images/x_1.png",
                "sources/images/y_1.png",
                "sources/main-3/main.pdf",
                "sources/main.pdf",
                "sources/note/fig.png",
                "sources/note/note.md",
                "sources/資料.docx",
            ],
            "notes": [
                "いまある資料: main, web",
                "もう入っている: https://e.x/a",
                "もう入っている: a.pdf",
                "画像 2 枚を 1 つの資料にした。ファイル名の順に並ぶ: 1.png、1.png",
                "飛ばした(対応していない種類): junk.xyz",
            ],
        }
        actual = {
            "sources": {k: (v["type"], v.get("path") or v["url"]) for k, v in sources.items()},
            "files": tree(tmp_path / "kyozai"),
            "notes": [x for x in out.splitlines() if x in expected["notes"]],
        }
        assert expected == actual

    def test_nothing_new(self, target, root, tmp_path, capsys):
        # arrange
        write(tmp_path / "kyozai/sources/a.pdf", b"A")
        src = write(tmp_path / "in/a.pdf", b"A")

        # act
        target(root({"main": {"path": "sources/a.pdf"}}), [str(src)])

        # assert
        assert capsys.readouterr().out == "いまある資料: main\nもう入っている: a.pdf\n"

    @pytest.mark.parametrize(
        ("item", "message"),
        [
            ("https://e.x/a.PDF?dl=1", "PDF の URL は、先に手元に取ってから渡す"),
            ("none.pdf", "ない: "),
            ("junk.xyz", "取り込めるものがない: junk.xyz"),
        ],
    )
    def test_invalid(self, target, root, tmp_path, monkeypatch, item, message):
        # arrange
        write(tmp_path / "junk.xyz")
        monkeypatch.chdir(tmp_path)

        # act, assert
        with pytest.raises(SystemExit, match=message):
            target(root(), [item])

    def test_no_course(self, target, tmp_path):
        # act, assert
        with pytest.raises(SystemExit, match="先に init を実行する"):
            target(tmp_path, ["a.pdf"])
