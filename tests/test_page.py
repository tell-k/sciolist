import os
import shutil
from types import SimpleNamespace

import pytest


class TestOmitted:
    @pytest.fixture
    def target(self):
        from sciolib.page import omitted

        return omitted

    def test_returns_record_or_none(self, target):
        # arrange
        rec = {"date": "2026-12-30", "reason": "人に見せないため"}

        # act
        actual = [
            target({"omit": {"text": rec}}, "text"),
            target({"omit": {"text": rec}}, "file"),
            target({}, "text"),
        ]

        # assert
        assert actual == [rec, None, None]

    @pytest.mark.parametrize(
        "omit",
        [
            {"text": {"date": "2026-12-30"}},
            {"text": {"reason": "理由だけ"}},
            {"text": True},
            {"body": {}},
            "yes",
        ],
    )
    def test_stops_on_incomplete_record(self, target, omit):
        # act
        with pytest.raises(SystemExit) as e:
            target({"omit": omit}, "text")

        # assert
        assert "omit" in str(e.value)


class TestEmbeds:
    @pytest.fixture
    def target(self):
        from sciolib.page import embeds

        return embeds

    def test_follows_setting_and_record(self, target):
        # arrange
        rec = {"date": "2026-12-30", "reason": "人に見せないため"}

        # act
        actual = [
            target({}),
            target({"embed_text": True}),
            target({"embed_text": False}),
            target({"omit": {"text": rec}}),
        ]

        # assert
        assert actual == [True, True, False, False]


class TestBookProblems:
    @pytest.fixture
    def target(self):
        from sciolib.page import book_problems

        return book_problems

    def units(self, count, *first):
        """count ページ分。first は 1 ページ目の本文のまとまり"""
        return [
            {"n": n, "label": f"PDF {n}ページ", "blocks": list(first) if n == 1 else []}
            for n in range(1, count + 1)
        ]

    def test_passes_enough_text(self, target, course):
        # arrange
        blocks = [{"p": "あ" * 80}, {"t": [["い" * 30]], "h": False}]
        c = course(
            {"main": {"type": "pdf", "path": "sources/a.pdf"}}, {"main": self.units(1, *blocks)}
        )

        # act
        actual = target(c, {"scripts": ["video", "book"]})

        # assert
        assert actual == []

    def test_reports_missing_and_short_text(self, target, course):
        # arrange
        sources = {
            "none": {"type": "pdf", "path": "a.pdf"},
            "empty": {"type": "pdf", "path": "b.pdf"},
            "short": {"type": "pdf", "path": "c.pdf"},
            "dense": {"type": "pdf", "path": "d.pdf"},
        }
        c = course(
            sources,
            {
                "empty": self.units(1),
                "short": self.units(15, {"p": "あ" * 120}),
                "dense": self.units(1, {"p": "あ" * 50}),
            },
        )

        # act
        actual = target(c, {"scripts": ["video", "book"]})

        # assert
        assert actual == [
            "第1章 一章(資料 none): 原典の本文がない(資料をまだ取り込んでいない。ingest する)",
            "第1章 一章(資料 empty): 原典の本文がない(1 か所で 0 字)。ほとんど字のないところ: PDF 1ページ",
            "第1章 一章(資料 short): 原典の本文が極端に短い(15 か所で 120 字)。ほとんど字のないところ: "
            + "、".join(f"PDF {n}ページ" for n in range(2, 14))
            + " …",
            "第1章 一章(資料 dense): 原典の本文が極端に短い(1 か所で 50 字)",
        ]

    def test_skips_text_left_out_by_setting(self, target, course):
        # arrange
        rec = {"date": "2026-12-30", "reason": "人に見せないため"}
        c = course(
            {
                "off": {"type": "pdf", "path": "a.pdf", "embed_text": False},
                "omit": {"type": "pdf", "path": "b.pdf", "omit": {"text": rec}},
                "on": {"type": "pdf", "path": "c.pdf"},
            }
        )

        # act
        actual = [
            target(c, {"scripts": ["video", "book"]}),
            target(c, {"scripts": ["video"]}),
        ]

        # assert
        assert actual == [
            ["第1章 一章(資料 on): 原典の本文がない(資料をまだ取り込んでいない。ingest する)"],
            [],
        ]


REC = {"date": "2026-12-30", "reason": "人に見せないため"}


def unit(n, blocks, **more):
    return {"n": n, "label": f"PDF {n}ページ", "link": f"#page={n}", "blocks": blocks, **more}


class TestEsc:
    @pytest.fixture
    def target(self):
        from sciolib.page import esc

        return esc

    def test_escapes_html(self, target):
        # act
        actual = [target('<a href="x">'), target(None)]

        # assert
        assert actual == ["&lt;a href=&quot;x&quot;&gt;", ""]


class TestConfig:
    @pytest.fixture
    def target(self):
        from sciolib.page import config

        return config

    def test_fills_defaults(self, target):
        # arrange
        c = SimpleNamespace(
            cfg={"page": {"header": None}, "design": {"accent": "#111"}}, title="試験"
        )

        # act
        actual = target(c)

        # assert
        assert (actual["header"], actual["accent"], actual["title"], actual["toc"]) == (
            [],
            "#111",
            "試験 視聴と感想",
            "flat",
        )

    @pytest.mark.parametrize(
        ("page", "message"),
        [
            ({"x": 1}, "page に知らない項目がある: x"),
            ({"header": ["y"]}, "page の header に知らない名前がある: y"),
            ({"toc": "tree"}, "page の toc は flat か part"),
            ({"texts": {"y": ""}}, "page の texts に知らない名前がある: y"),
            ({"chapter": ["video"]}, "page の chapter から video と note は外せない"),
        ],
    )
    def test_stops_on_unknown_setting(self, target, page, message):
        # act
        with pytest.raises(SystemExit) as e:
            target(SimpleNamespace(cfg={"page": page}, title="試験"))

        # assert
        assert message in str(e.value)


class TestHm:
    @pytest.fixture
    def target(self):
        from sciolib.page import hm

        return hm

    def test_formats_minutes_and_hours(self, target):
        # act
        actual = [target(20), target(3700)]

        # assert
        assert actual == ["約1分", "約1時間2分"]


class TestTimes:
    @pytest.fixture
    def target(self):
        from sciolib.page import times

        return times

    def test_reads_start_of_each_narration(self, target, tmp_path):
        # arrange
        f = tmp_path / "ch01/digest/work/timeline.txt"
        f.parent.mkdir(parents=True)
        f.write_text(" 0:03.5 c_opening\n 1:02 t12_0\n", encoding="utf-8")
        c = SimpleNamespace(ch=lambda d: tmp_path / d)

        # act
        actual = [target(c, "ch01"), target(c, "ch02")]

        # assert
        assert actual == [{"opening": 3.5, "t1-3.1": 62.0}, {}]


class TestScenes:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import page, text

        d = {"n": 1, "sections": [{"title": "節"}]}
        slides = [{"heading": "<b>見出し</b>"}, {"layout": "answer"}]
        cuts = [{"chapter": 1, "topics": [{"title": "題", "slides": slides}]}]
        narr = dict.fromkeys(("opening", "t1-1.1", "t1-1.2", "ch2", "recap1", "zz"), "文")
        monkeypatch.setattr(text, "prepare", lambda c, raw: d)
        return lambda has_video: page.scenes(None, {}, (None, cuts, narr), has_video)

    def test_sorts_by_time(self, target, monkeypatch):
        # arrange
        from sciolib import page

        tm = {"zz": 30, "ch2": 20, "recap1": 15, "t1-1.2": 9, "t1-1.1": 5, "opening": 0}
        monkeypatch.setattr(page, "times", lambda c, d: tm)

        # act
        actual = target(True)

        # assert
        assert [(x["h"], x["t"]) for x in actual] == [
            ("オープニング", 0),
            ("見出し", 5),
            ("題の正解", 9),
            ("重要ポイントのおさらい", 15),
            ("理解度クイズ", 20),
            ("zz", 30),
        ]

    def test_keeps_order_without_times(self, target, monkeypatch, capsys):
        # arrange
        from sciolib import page

        monkeypatch.setattr(page, "times", lambda c, d: {"opening": 0})

        # act
        actual = [target(True), target(False)]

        # assert
        assert ([[x["t"] for x in xs][:2] for xs in actual], capsys.readouterr().out) == (
            [[0, None], [None, None]],
            "注意: ch01 の時刻が分からない場面: t1-1.1, t1-1.2, ch2, recap1, zz\n",
        )


class TestSourceNames:
    @pytest.fixture
    def target(self):
        from sciolib.page import source_names

        return source_names

    def test_keeps_pdf_name_and_avoids_duplicates(self, target, course):
        # arrange
        c = course(
            {
                "a": {"type": "pdf", "path": "sources/Book.pdf"},
                "b": {"type": "pdf", "path": "other/book.pdf"},
                "w": {"type": "web", "url": "https://example.com"},
                "o": {"type": "office", "path": "sources/o.pptx"},
                "t": {"type": "text", "path": "sources/t.txt"},
            }
        )

        # act
        actual = target(c)

        # assert
        assert actual == {
            "a": "Book.pdf",
            "b": "b_book.pdf",
            "o": "原典_o.pdf",
            "t": "原典_t.html",
        }


class TestSourceLink:
    @pytest.fixture
    def target(self):
        from sciolib.page import source_link

        return source_link

    def test_links_to_local_file_or_public_url(self, target, course):
        # arrange
        c = course(
            {
                "w": {"type": "web", "url": "https://example.com"},
                "p": {"type": "pdf", "path": "本 1.pdf", "url": "https://example.com/a.pdf?v=1"},
                "h": {"type": "pdf", "path": "h.pdf", "url": "https://example.com/page"},
                "o": {"type": "pdf", "path": "o.pdf", "omit": {"file": REC}},
            }
        )
        u = {"link": "#page=2"}

        # act
        actual = [
            target(c, "w", u, False),
            target(c, "p", u, True),
            target(c, "h", u, True),
            target(c, "o", u, False),
            target(c, "p", u, False),
        ]

        # assert
        assert actual == [
            "#page=2",
            "https://example.com/a.pdf?v=1#page=2",
            "",
            "",
            "%E6%9C%AC%201.pdf#page=2",
        ]


class TestLinkSources:
    @pytest.fixture
    def target(self):
        from sciolib.page import link_sources

        return link_sources

    def test_links_originals_into_output(self, target, course):
        # arrange
        c = course(
            {
                "a": {"type": "pdf", "path": "sources/a.pdf"},
                "o": {"type": "office", "path": "sources/o.pptx"},
                "t": {"type": "text", "path": "sources/t.txt"},
            }
        )
        (c.out / "a.pdf").symlink_to("stale.pdf")
        (c.out / "原典_a.pdf").symlink_to("stale.pdf")
        (c.out / "原典_o.pdf").write_bytes(b"%PDF")

        # act
        target(c)

        # assert
        actual = {f.name: os.readlink(f) if f.is_symlink() else None for f in c.out.iterdir()}
        assert actual == {
            "a.pdf": "../sources/a.pdf",
            "原典_o.pdf": None,
            "原典_t.html": "../work/sources/t/doc.html",
        }


class TestPublish:
    @pytest.fixture
    def target(self):
        from sciolib.page import publish

        return publish

    @pytest.fixture
    def c(self, tmp_path):
        (tmp_path / "out").mkdir()
        return SimpleNamespace(
            out=tmp_path / "out",
            ch=lambda d: tmp_path / "ch01",
            video_name=lambda d: "01_new.mp4",
        )

    def test_does_nothing_without_video(self, target, c):
        # act
        target(c, {})

        # assert
        assert list(c.out.iterdir()) == []

    @pytest.mark.parametrize("copies", [[], ["00_old.mp4"], ["00_old.mp4", "01_new.mp4"]])
    def test_leaves_one_video_with_current_name(self, target, c, copies):
        # arrange
        src = c.ch({}) / "digest/work/final.mp4"
        src.parent.mkdir(parents=True)
        src.write_bytes(b"video")
        for name in copies:
            shutil.copy2(src, c.out / name)

        # act
        target(c, {})

        # assert
        assert [(f.name, f.read_bytes()) for f in c.out.iterdir()] == [("01_new.mp4", b"video")]


class TestChapter:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import page, text

        monkeypatch.setattr(text, "check", lambda c, d: (0, 0, 0, 0, True))
        monkeypatch.setattr(text, "unfold", lambda d: {"summary": "要 約\n文"})
        monkeypatch.setattr(page, "scenes", lambda c, d, built, has_video: ["場面", has_video])
        return page.chapter

    def test_collects_links_and_text_of_each_source(self, target, course):
        # arrange
        head = "はじめに" * 5
        c = course(
            {
                "none": {"type": "pdf", "path": "a.pdf"},
                "blank": {"type": "pdf", "path": "b.pdf"},
                "main": {"type": "pdf", "path": "sources/m.pdf", "title": "本"},
                "web": {"type": "web", "url": "https://example.com"},
                "kept": {"type": "pdf", "path": "k.pdf", "omit": {"file": REC}},
            },
            {
                "blank": [unit(1, [])],
                "main": [
                    unit(1, [{"p": "あ"}], ocr=90),
                    unit(2, [{"t": [["x"]], "h": True}], typed=True),
                ],
                "web": [
                    {**unit(1, [{"p": "い"}]), "label": head, "link": "https://example.com#s1"}
                ],
                "kept": [unit(1, [{"p": "う"}])],
            },
        )
        d = {**c.chapters[0], "written": True, "gist": "要点", "part": "一部"}
        (c.out / "00_第1章_一章.mp4").write_bytes(b"video")
        videos = []

        # act
        actual = target(c, {"scripts": ["video", "book"]}, d, False, videos)

        # assert
        assert (actual, videos) == (
            {
                "id": "ch01",
                "title": "第1章 一章",
                "file": "00_第1章_一章.mp4",
                "part": "一部",
                "html": "",
                "summary": "要点",
                "source": [
                    {"link": "m.pdf#page=1", "label": "本(PDF 1ページ)"},
                    {"link": "https://example.com#s1", "label": f"web({head[:16]})"},
                ],
                "book": [
                    {
                        "ocr": 90,
                        "page": "本: PDF 1ページ",
                        "link": "m.pdf#page=1",
                        "ps": ["あ"],
                    },
                    {
                        "typed": True,
                        "page": "本: PDF 2ページ",
                        "link": "m.pdf#page=2",
                        "ps": [{"t": [["x"]], "h": True}],
                    },
                    {
                        "page": f"web: {head}",
                        "link": "https://example.com#s1",
                        "ps": ["い"],
                    },
                    {"page": "kept: PDF 1ページ", "link": "", "ps": ["う"]},
                ],
                "video": ["場面", True],
            },
            [c.out / "00_第1章_一章.mp4"],
        )

    def test_leaves_out_text_for_sharing(self, target, course):
        # arrange
        c = course(
            {"main": {"type": "pdf", "path": "m.pdf", "url": "https://example.com/m.pdf"}},
            {"main": [unit(1, [{"p": "あ"}])]},
        )

        # act
        actual = target(c, {"scripts": ["video", "book"]}, c.chapters[0], True, [])

        # assert
        assert actual == {
            "id": "ch01",
            "title": "第1章 一章",
            "file": None,
            "part": "",
            "html": "",
            "summary": "要 約 文",
            "source": [
                {"link": "https://example.com/m.pdf#page=1", "label": "原典を開く(PDF 1ページ)"}
            ],
            "book": [],
            "video": [],
        }


class TestIntro:
    @pytest.fixture
    def target(self):
        from sciolib.page import intro

        return intro

    def cfg(self, **over):
        from sciolib.page import HEADER, INTRO

        return {"header": list(HEADER), "intro": list(INTRO), "texts": {}, **over}

    def test_explains_every_feature(self, target):
        # arrange
        c = SimpleNamespace(
            title="試験",
            apply={"mode": "add", "label": "補足"},
            chapters=[{"kind": "howto"}],
            sources={"main": {"url": "https://example.com"}, "local": {}},
        )
        chapters = [
            {"title": "はじめに", "html": "<p>例</p>", "book": [{"ocr": 90}, {"typed": True}, {}]}
        ]
        parts = [
            "<h2>試験とは</h2><p>説明</p>",
            "「補足」と付いた箇所",
            "2 本で合計 約20分(1x)",
            "速度はヘッダーの「再生速度」",
            "文字起こしと原典の本文をまとめて",
            "(頼みかたの例は「はじめに」の動画の下)",
            "原典の本文を含む、本人用です",
            '<ul><li><a href="https://example.com" target="_blank" rel="noopener">main</a></li></ul>',
            "「OCR」の印が付いた 1 か所",
            "「書き起こし」の印が付いた 1 か所",
        ]

        # act
        actual = target(c, self.cfg(texts={"about": "説明"}), chapters, 2, 1200)

        # assert
        assert [x for x in parts if x not in actual] == []

    def test_leaves_out_missing_features(self, target):
        # arrange
        c = SimpleNamespace(title="試験", apply={}, chapters=[{"kind": "chapter"}], sources={})

        # act
        actual = [
            target(c, self.cfg(header=[], texts={"links": "自前"}), [{"book": []}], 0, 0),
            target(c, self.cfg(intro=["links", "rights"]), [{"book": []}], 0, 0),
        ]

        # assert
        assert actual == [
            (
                '<div class="intro"><p>ここに並ぶ動画は、資料を要約して解説したものです。正確な記述は原典を見てください。</p>'
                "<p><strong>全部見るのにかかる時間の目安:</strong> 動画ができると、ここに出ます。</p>"
                "<p>自前</p></div>"
            ),
            "",
        ]


class TestMake:
    VIDEO = "00_第1章_一章.mp4"

    @pytest.fixture
    def target(self):
        from sciolib.page import make

        return make

    @pytest.fixture
    def made(self, course, monkeypatch):
        """章の中身を作る処理を差し替えた教材。file は章の動画の名前(None なら、まだない)"""

        def make(file=self.VIDEO, page=None):
            from sciolib import page as mod

            c = course({"main": {"type": "pdf", "path": "a.pdf"}}, page=page)
            c.linked = []

            def chapter(c, cfg, d, share, videos):
                videos += [c.out / file] if file else []
                return {"title": "第1章 一章", "file": file, "video": [1, 2], "book": [1]}

            monkeypatch.setattr(mod, "chapter", chapter)
            monkeypatch.setattr(mod, "link_sources", lambda c: c.linked.append(True))
            monkeypatch.setattr(mod, "intro", lambda *a: "案内")
            monkeypatch.setattr(mod, "dur", lambda f: 600)
            monkeypatch.setattr(mod, "book_problems", lambda *a: ["本文が足りない"])
            return c

        return make

    def test_writes_page_with_own_template(self, target, made, capsys):
        # arrange
        c = made()
        (c.root / "page.html").write_text(
            "{{TITLE}}|{{INTRO}}|{{accent}}|{{bg}}|{{width}}|{{CSS}}|{{DATA}}", encoding="utf-8"
        )
        (c.root / "page.css").write_text("b{}", encoding="utf-8")
        (c.out / "視聴と感想.html").write_text("", encoding="utf-8")
        (c.out / "old.mp4").write_bytes(b"video")

        # act
        actual = target(c)

        # assert
        assert (
            actual.read_text(encoding="utf-8").split('"chapters"')[0],
            c.linked,
            [x[:24] for x in capsys.readouterr().out.splitlines()],
        ) == (
            '試験 視聴と感想|案内|#0969da|#f6f8fa|1280|b{}\n|{"title":"試験","key":"kyozai",',
            [True],
            [
                "注意: 資料の説明がない(course.yaml",
                "注意: 本文が足りない",
                "視聴ページ: 1 章、動画 1 本(約10分)、",
                "注意: output/ に、前の名前のページ(視",
                "注意: output/ に、いまの章立てにない動",
            ],
        )

    @pytest.mark.parametrize(
        ("options", "file", "name", "linked", "videos"),
        [
            ({"draft": True}, None, "視聴と感想_下書き.html", [True], "動画 0 本、"),
            ({"share": True}, VIDEO, "視聴と感想_本文なし.html", [], "動画 1 本(約10分)、"),
        ],
    )
    def test_writes_draft_and_shared_page(
        self, target, made, capsys, options, file, name, linked, videos
    ):
        # arrange
        c = made(file, {"texts": {"about": "説明"}})

        # act
        actual = target(c, **options)

        # assert
        assert (
            actual,
            "<h1>試験 視聴と感想</h1>" in actual.read_text(encoding="utf-8"),
            c.linked,
            capsys.readouterr().out,
        ) == (
            c.out / name,
            True,
            linked,
            f"視聴ページ: 1 章、{videos}場面 2、原典の本文 1 か所 → {c.out / name}\n",
        )

    def test_writes_copy_for_screenshots(self, target, made, capsys):
        # arrange
        c = made()
        to = c.out / ".howto.html"

        # act
        actual = target(c, draft=True, to=to)

        # assert
        assert (
            actual[0],
            actual[1]["key"],
            to.exists(),
            (c.out / "index.html").exists(),
            capsys.readouterr().out,
        ) == (to, "kyozai", True, False, "")

    @pytest.mark.parametrize(
        ("file", "empty", "message"),
        [
            (VIDEO, True, "course.yaml の chapters が空"),
            (None, False, "動画がまだない章がある(下書きなら --draft): 第1章 一章"),
        ],
    )
    def test_stops_without_chapters_or_videos(self, target, made, file, empty, message):
        # arrange
        c = made(file)
        if empty:
            c.chapters = []

        # act
        with pytest.raises(SystemExit) as e:
            target(c)

        # assert
        assert message in str(e.value)
