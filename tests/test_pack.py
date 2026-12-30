import zipfile

import pytest

LONG = [
    {
        "n": 1,
        "head": "見出し",
        "blocks": [{"p": "あ" * 120}, {"t": [["a", "b"], ["c", "d"]], "h": True}],
    }
]
PAGE = [{"n": 1, "label": "PDF 1ページ", "blocks": [{"p": "あ" * 120}]}]
EMPTY = [{"n": 1, "label": "PDF 1ページ", "blocks": []}]
REC = {"date": "2026-12-30", "reason": "人に見せないため"}


def put(c, *names):
    for name in names:
        (c.root / name).parent.mkdir(parents=True, exist_ok=True)
        (c.root / name).write_bytes(b"x")


class TestWebText:
    @pytest.fixture
    def target(self):
        from sciolib.pack import web_text

        return web_text

    def test_writes_text_with_url(self, target, course):
        # arrange
        c = course(
            {"main": {"type": "web", "url": "https://example.com/a", "title": "記事"}},
            {"main": LONG},
        )

        # act
        actual = target(c, "main")

        # assert
        assert actual == (
            "\n".join(
                [
                    "# 記事",
                    "",
                    "- 元の URL: https://example.com/a",
                    "- 取得した日時: 2026-12-30T10:00:00+09:00",
                    "",
                    "## 見出し",
                    "",
                    "あ" * 120,
                    "",
                    "| a | b |\n| c | d |",
                    "",
                ]
            ),
            6 + 120 + 18,
        )

    def test_returns_none_before_ingest(self, target, course):
        # arrange
        c = course({"main": {"type": "web", "url": "https://example.com/a"}})

        # act
        actual = target(c, "main")

        # assert
        assert actual is None


class TestOriginals:
    @pytest.fixture
    def target(self):
        from sciolib.pack import originals

        return originals

    def test_lists_files_as_given(self, target, course):
        # arrange
        c = course(
            {
                "book": {"type": "pdf", "path": "sources/本.pdf"},
                "deck": {"type": "office", "path": "sources/研修.pptx"},
                "note": {"type": "text", "path": "sources/note/メモ.md"},
                "pics": {"type": "image", "path": "sources/pics"},
            }
        )
        put(
            c,
            "sources/本.pdf",
            "sources/研修.pptx",
            "sources/note/メモ.md",
            "sources/note/img/図.png",
            "sources/pics/1.png",
            "sources/pics/.DS_Store",
        )

        # act
        actual = {sid: [name for name, _ in target(c, sid)] for sid in c.sources}

        # assert
        assert actual == {
            "book": ["本.pdf"],
            "deck": ["sources/研修.pptx"],
            "note": ["sources/note/img/図.png", "sources/note/メモ.md"],
            "pics": ["sources/pics/1.png"],
        }


class TestCollect:
    @pytest.fixture
    def target(self):
        from sciolib.pack import collect

        return collect

    def test_collects_every_source(self, target, course):
        # arrange
        c = course(
            {
                "book": {"type": "pdf", "path": "sources/本.pdf"},
                "deck": {"type": "office", "path": "sources/研修.pptx"},
                "note": {"type": "text", "path": "sources/メモ.md"},
                "site": {"type": "web", "url": "https://example.com/a"},
                "gone": {
                    "type": "pdf",
                    "path": "sources/外す.pdf",
                    "omit": {"file": REC},
                },
            },
            {"site": LONG},
        )
        put(
            c,
            "sources/本.pdf",
            "sources/研修.pptx",
            "sources/メモ.md",
            "work/sources/deck/doc.pdf",
            "work/sources/note/doc.html",
        )

        # act
        files, lost, left = target(c)

        # assert
        assert (sorted(files), lost, left) == (
            [
                "sources/メモ.md",
                "sources/原典_site.md",
                "sources/研修.pptx",
                "原典_deck.pdf",
                "原典_note.html",
                "本.pdf",
            ],
            [],
            [
                "資料 gone の元資料は入れない(ユーザーが 2026-12-30 に外すと答えた。理由: 人に見せないため)"
            ],
        )

    def test_reports_what_is_missing(self, target, course):
        # arrange
        c = course(
            {
                "book": {"type": "pdf", "path": "sources/本.pdf"},
                "deck": {"type": "office", "path": "sources/研修.pptx"},
                "site": {"type": "web", "url": "https://example.com/a"},
                "thin": {"type": "web", "url": "https://example.com/b"},
            },
            {"thin": [{"n": 1, "head": "見出し", "blocks": [{"p": "短い"}]}]},
        )

        # act
        files, lost, left = target(c)

        # assert
        assert (files, lost, left) == (
            {},
            [
                f"資料 book: 元資料のファイルがない: {c.root / 'sources/本.pdf'}",
                f"資料 deck: 元資料のファイルがない: {c.root / 'sources/研修.pptx'}",
                f"資料 deck: 視聴ページから開く原典がない(ingest していない): {c.root / 'work/sources/deck/doc.pdf'}",
                "資料 site: Web から取得した本文がない(ingest していない): https://example.com/a",
                "資料 thin: Web から取得した本文が空か、極端に短い: https://example.com/b",
            ],
            [],
        )


class TestMissing:
    @pytest.fixture
    def target(self):
        from sciolib.pack import missing

        return missing

    def test_lists_names_not_in_zip(self, target, tmp_path):
        # arrange
        dst = tmp_path / "a.zip"
        with zipfile.ZipFile(dst, "w") as z:
            z.writestr("k/index.html", "x")

        # act
        actual = target(dst, ["k/index.html", "k/本.pdf"])

        # assert
        assert actual == ["k/本.pdf"]


class TestPack:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import pack, page

        def make(c, draft=False, share=False, to=None):
            f = to or c.out / "視聴と感想_本文なし.html"
            f.write_text("<html>", encoding="utf-8")
            return (to, {}) if to else f

        monkeypatch.setattr(page, "make", make)
        return pack.pack

    def names(self, dst):
        with zipfile.ZipFile(dst) as z:
            return sorted(z.namelist())

    def test_packs_videos_page_and_sources(self, target, course, capsys):
        # arrange
        c = course(
            {
                "main": {"type": "pdf", "path": "sources/本.pdf"},
                "site": {
                    "type": "web",
                    "url": "https://example.com/a",
                    "embed_text": False,
                },
            },
            {"site": LONG, "main": PAGE},
        )
        put(c, "sources/本.pdf", f"output/{c.video_name(c.chapters[0])}")

        # act
        dst = target(c)

        # assert
        assert (
            dst.name,
            self.names(dst),
            capsys.readouterr().out.splitlines()[1:],
        ) == (
            "kyozai.zip",
            [
                "kyozai/00_第1章_一章.mp4",
                "kyozai/index.html",
                "kyozai/sources/原典_site.md",
                "kyozai/本.pdf",
            ],
            ["  資料 site の本文は視聴ページに入れない(course.yaml の embed_text: false)"],
        )

    def test_stops_and_lists_what_is_missing(self, target, course):
        # arrange
        c = course({"main": {"type": "pdf", "path": "sources/本.pdf"}}, {"main": EMPTY})

        # act
        with pytest.raises(SystemExit) as e:
            target(c)

        # assert
        assert (str(e.value).splitlines()[1:3], (c.out / "kyozai.zip").exists()) == (
            [
                f"  - 資料 main: 元資料のファイルがない: {c.root / 'sources/本.pdf'}",
                "  - 第1章 一章(資料 main): 原典の本文がない(1 か所で 0 字)。ほとんど字のないところ: PDF 1ページ",
            ],
            False,
        )

    def test_passes_what_the_user_left_out(self, target, course, capsys):
        # arrange
        c = course(
            {
                "main": {
                    "type": "pdf",
                    "path": "sources/本.pdf",
                    "url": "https://example.com/a.pdf",
                    "omit": {"text": REC, "file": REC},
                }
            },
            page={"scripts": ["video"]},
        )
        put(c, f"output/{c.video_name(c.chapters[0])}")

        # act
        dst = target(c)

        # assert
        assert (self.names(dst), capsys.readouterr().out.splitlines()[1:]) == (
            ["kyozai/00_第1章_一章.mp4", "kyozai/index.html"],
            [
                "  資料 main の元資料は入れない(ユーザーが 2026-12-30 に外すと答えた。理由: 人に見せないため)",
                "  資料 main の本文は視聴ページに入れない(ユーザーが 2026-12-30 に外すと答えた。理由: 人に見せないため)",
                "  原典の本文は視聴ページに入れない(course.yaml の page.scripts に book がない)",
            ],
        )

    def test_share_leaves_out_sources(self, target, course, capsys):
        # arrange
        c = course({"main": {"type": "pdf", "path": "sources/本.pdf"}})
        put(c, "sources/本.pdf", f"output/{c.video_name(c.chapters[0])}")

        # act
        dst = target(c, share=True)

        # assert
        assert (
            dst.name,
            self.names(dst),
            capsys.readouterr().out.splitlines()[1:],
        ) == (
            "kyozai_配布用.zip",
            ["kyozai/00_第1章_一章.mp4", "kyozai/index.html"],
            ["  配布用: 元資料と原典の本文は入れない"],
        )

    def test_stops_when_zip_lacks_a_file(self, target, course, monkeypatch):
        # arrange
        from sciolib import pack

        c = course({"main": {"type": "pdf", "path": "sources/本.pdf"}}, {"main": PAGE})
        put(c, "sources/本.pdf", f"output/{c.video_name(c.chapters[0])}")
        monkeypatch.setattr(pack, "missing", lambda dst, want: ["kyozai/本.pdf"])

        # act
        with pytest.raises(SystemExit) as e:
            target(c)

        # assert
        assert (str(e.value), (c.out / "kyozai.zip").exists()) == (
            "誤り: zip に入っていないものがある: kyozai/本.pdf",
            False,
        )
