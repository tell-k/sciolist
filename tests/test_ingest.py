import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from PIL import Image

HEAD = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)

MOVED = "PDF に変えたときに、書体や改ページが変わることがある"


def tsv(text, conf):
    """1 語だけの、tesseract の TSV"""
    return f"{HEAD}\n5\t1\t1\t1\t1\t1\t0\t10\t5\t5\t{conf}\t{text}"


def put(c, sid, kind, units):
    """取り込んだ結果(source.json)を置く"""
    d = c.work / "sources" / sid
    d.mkdir(parents=True, exist_ok=True)
    (d / "source.json").write_text(
        json.dumps({"id": sid, "type": kind, "units": units, "figs": {}}), encoding="utf-8"
    )
    return d


class Book:
    """pdfplumber.open の代わり"""

    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture
def mod():
    from sciolib import ingest

    return ingest


@pytest.fixture
def book(monkeypatch):
    """pdfplumber.open が、渡したページを返すようにする"""

    def make(pages):
        import pdfplumber

        monkeypatch.setattr(pdfplumber, "open", lambda path: Book(pages))

    return make


class TestFolder:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import folder

        return folder

    def test_returns_work_folder(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}})

        # act
        actual = target(c, "s")

        # assert
        assert actual == c.root / "work/sources/s"


class TestForm:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import form

        return form

    def test_maps_type_to_form(self, target):
        # act
        actual = [target({"type": "office"}), target({"type": "text"}), target({"type": "?"})]

        # assert
        assert actual == ["pdf", "web", None]


class TestPaged:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import paged

        return paged

    def test_points_to_converted_pdf(self, target, course):
        # arrange
        pdf, office = {"type": "pdf", "path": "a.pdf"}, {"type": "office", "path": "a.pptx"}
        c = course({"p": pdf, "o": office})

        # act
        actual = [target(c, "p"), target(c, "o")]

        # assert
        assert actual == [pdf, {"type": "office", "path": "work/sources/o/doc.pdf"}]


class TestLoad:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import load

        return load

    def test_reads_source_json(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}}, {"s": [{"n": 1}]})

        # act
        actual = target(c, "s")

        # assert
        assert actual["units"] == [{"n": 1}]

    def test_dies_before_ingest(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}})

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s")

        # assert
        assert str(e.value) == "誤り: 資料 s をまだ取り込んでいない(sciolist.py ingest)"


class TestWidth:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import width

        return width

    def test_counts_fullwidth_as_one(self, target):
        # act
        actual = target("要求ab")

        # assert
        assert actual == 3


class TestClean:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import clean

        return clean

    def test_fixes_radicals_and_spaces(self, target):
        # act
        actual = target(" \u2fa7い\uf0b7\u3000 a\tb ")

        # assert
        assert actual == "長い・ a b"


class TestJoin:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import join

        return join

    def test_joins_wrapped_lines(self, target):
        # act
        actual = target(["1.2要求と API", " ", "design-", "doc の", "話"])

        # assert
        assert actual == "1.2 要求とAPI design-docの話"


class TestPdfPage:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import pdf_page

        return pdf_page

    def test_returns_lines_and_tables_in_order(self, target):
        # arrange
        class Table:
            def __init__(self, bbox, rows):
                self.bbox, self.rows = bbox, rows

            def extract(self, **kw):
                return self.rows

        class Sheet:
            height = 200

            def __init__(self, objs):
                self.objs = objs

            def filter(self, keep):
                return Sheet([o for o in self.objs if keep(o)])

            def find_tables(self):
                return [
                    Table((0, 50, 100, 90), [["項目", "", "値"], [None, "", "1"], ["", "", ""]]),
                    Table((10, 60, 50, 80), [["x", "y"]]),  # 入れ子
                    Table((0, 120, 100, 160), [["囲み"]]),  # 1 列
                ]

            def extract_text_lines(self, x_tolerance):
                return [
                    {"top": o["top"], "text": o["text"], "chars": [o, {"size": 10}]}
                    for o in self.objs
                    if o["object_type"] == "char"
                ]

        def char(text, top, size):
            return {
                "object_type": "char",
                "text": text,
                "x0": 10,
                "x1": 20,
                "top": top,
                "bottom": top + 10,
                "size": size,
            }

        rect = {"object_type": "rect", "width": 50, "height": 30}
        page = Sheet([char("題", 10, 14), char("表の中", 60, 9), char("囲み", 130, 9), rect])

        # act
        actual = target(page)

        # assert
        assert actual == [
            {"l": "題", "y": 0.05, "s": 14},
            {"t": [["項目", "値"], ["", "1"]]},
            {"l": "囲み", "y": 0.65, "s": 10},
        ]


class TestOcrMissing:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ocr_missing

        return ocr_missing

    @pytest.mark.parametrize(
        ("exe", "langs", "expected"),
        [
            ("/bin/tesseract", "List:\neng\njpn\njpn_vert\n", None),
            ("/bin/tesseract", "eng\njpn\n", "tesseract の言語データがない: jpn_vert"),
            (None, "", "tesseract がない"),
        ],
    )
    def test_tells_what_is_missing(self, target, mod, monkeypatch, exe, langs, expected):
        # arrange
        monkeypatch.setattr(mod.shutil, "which", lambda name: exe)
        monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=langs))

        # act
        actual = target()

        # assert
        assert (actual and actual.split("(")[0]) == expected


class TestOcrRead:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ocr_read

        return ocr_read

    def test_joins_words_into_paragraphs(self, target):
        # arrange
        rows = [
            "1\t1\t0\t0\t0\t0\t0\t0\t100\t1000\t-1\t",  # 字のない行
            "5\t1\t1\t1\t1\t1\t10\t100\t20\t20\t90\t要求",
            "5\t1\t1\t1\t1\t2\t40\t100\t20\t20\t80\tとは",
            "5\t1\t1\t1\t2\t1\t10\t130\t20\t20\t70\t何か",
            "5\t1\t2\t1\t1\t1\t10\t500\t20\t20\t60\tABC",
            "5\t1\t3\t1\t1\t1\t10\t700\t20\t20\t95\t ",  # 空白だけ
            "壊れた行",
        ]

        # act
        actual = target("\n".join([HEAD, *rows]), 1000)

        # assert
        assert actual == (
            [{"p": "要求とは何か", "y": 0.1}, {"p": "ABC", "y": 0.5}],
            pytest.approx(660 / 9),
            9,
        )

    def test_returns_zero_for_blank_page(self, target):
        # act
        actual = target("level\tpage_num", 1000)

        # assert
        assert actual == ([], 0, 0)


class TestOcrPage:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ocr_page

        return ocr_page

    @pytest.fixture
    def page(self, mod, monkeypatch):
        """横書きと縦書きで読んだ結果を決めた、3 ページ目"""

        def make(jpn, jpn_vert):
            got = {"jpn": jpn, "jpn_vert": jpn_vert}
            monkeypatch.setattr(
                mod.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=got[cmd[4]])
            )
            image = SimpleNamespace(original=Image.new("RGB", (10, 20)))
            return SimpleNamespace(page_number=3, to_image=lambda resolution: image)

        return make

    def test_keeps_better_reading_and_caches_it(self, target, page, tmp_path):
        # arrange
        cache = tmp_path / "ocr"
        expected = {
            "blocks": [{"p": "よこがき", "y": 0.5}],
            "conf": 90,
            "vert": False,
            "key": "k",
        }

        # act
        actual = target(page(tsv("よこがき", 90), tsv("た", 95)), str(cache), "k")

        # assert
        assert (actual, json.loads((cache / "003.json").read_text(encoding="utf-8"))) == (
            expected,
            expected,
        )

    def test_reads_again_when_file_changed(self, target, page, tmp_path):
        # arrange
        (tmp_path / "003.json").write_text('{"key": "old"}', encoding="utf-8")

        # act
        actual = target(page(tsv("よ", 90), tsv("たてがき", 85)), str(tmp_path), "new")

        # assert
        assert actual == {
            "blocks": [{"p": "たてがき", "y": 0.5}],
            "conf": 85,
            "vert": True,
            "key": "new",
        }

    def test_uses_cache_for_same_file(self, target, tmp_path):
        # arrange
        (tmp_path / "003.json").write_text('{"key": "k", "conf": 77}', encoding="utf-8")

        # act
        actual = target(SimpleNamespace(page_number=3), str(tmp_path), "k")

        # assert
        assert actual == {"key": "k", "conf": 77}


class TestPdfPart:
    @pytest.fixture
    def target(self, mod, monkeypatch):
        monkeypatch.setattr(mod, "pdf_page", lambda page: page.items)
        monkeypatch.setattr(mod, "ocr_page", lambda page, cache, key: page.read)
        return mod.pdf_part

    @pytest.fixture
    def leaf(self):
        """PDF の 1 ページ"""

        class Leaf:
            width, height, box = 100, 200, None

            def __init__(self, items=(), images=(), read=None):
                self.items, self.images, self.read = list(items), list(images), read

            def crop(self, box):
                self.box = box
                return self

            def to_image(self, resolution):
                return SimpleNamespace(original=Image.new("L", (4, 4)))

        return Leaf

    def test_cuts_out_figures(self, target, leaf, book, tmp_path):
        # arrange
        items = [
            {"l": "図 1 全体の構成", "y": 0.5, "s": 10},
            {"l": "図 2 に示すとおり、要求は三つに分かれる。", "y": 0.6, "s": 10},
            {"l": "図 3 流れ", "y": 0.7, "s": 10},
            {"t": [["a", "b"]]},
        ]
        big = {"x0": -5, "top": 80, "x1": 120, "bottom": 95, "width": 125, "height": 15}
        small = {"x0": 0, "top": 0, "x1": 5, "bottom": 5, "width": 5, "height": 5}
        pages = [leaf(items, [big, small]), leaf([{"l": "(cid:12)(cid:13)", "y": 0.1, "s": 10}])]
        book(pages)

        # act
        actual = target(("a.pdf", [1, 2], str(tmp_path), None))

        # assert
        assert (actual, pages[0].box, [f.name for f in tmp_path.iterdir()]) == (
            [
                (
                    1,
                    items,
                    [("1", "全体の構成")],
                    [
                        "1 ページの図 3 は画像として入っていない(スライドに載せるときは page と box で範囲を指定する)"
                    ],
                    None,
                ),
                (
                    2,
                    pages[1].items,
                    [],
                    ["2 ページに読み取れない字がある(ページの画像を見て確かめる)"],
                    None,
                ),
            ],
            (0, 80, 100, 95),
            ["fig_1.png"],
        )

    def test_reads_scanned_page_by_ocr(self, target, leaf, book):
        # arrange
        read = {"blocks": [{"p": "あ" * 20}], "conf": 90}
        book([leaf(read=read), leaf(read={"blocks": [{"p": "短い"}], "conf": 90})])

        # act
        actual = target(("a.pdf", [1, 2], "", {"cache": "c", "key": "k"}))

        # assert
        assert [(i, len(warn), read) for i, _, _, warn, read in actual] == [
            (1, 0, read),
            (2, 1, None),
        ]

    @pytest.mark.parametrize(
        ("ocr", "expected"),
        [({"missing": "tesseract がない"}, [0, 1]), (None, [1, 1])],
    )
    def test_marks_scanned_page_when_ocr_missing(self, target, leaf, book, ocr, expected):
        # arrange
        book([leaf(images=[{}]), leaf()])

        # act
        actual = target(("a.pdf", [1, 2], "", ocr))

        # assert
        assert [(len(warn), read) for *_, warn, read in actual] == [
            (expected[0], ocr),
            (expected[1], None),
        ]


class TestPdfBlocks:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import pdf_blocks

        return pdf_blocks

    def test_joins_wrapped_lines_and_keeps_tables(self, target):
        # arrange
        items = [
            {"l": "表 1 一覧", "y": 0.1, "s": 10},
            {"t": [["a\nb", "c"]]},
            {"t": [["x", "y"]]},
            {"l": "  ", "y": 0.2, "s": 10},
            {"l": "あいうえおか", "y": 0.3, "s": 10},
            {"l": "きく。", "y": 0.4, "s": 10},
            {"l": "次", "y": 0.5, "s": 10},
        ]

        # act
        actual = target(items, 5)

        # assert
        assert actual == [
            {"p": "表1 一覧", "y": 0.1},
            {"t": [["a b", "c"]], "h": True},
            {"t": [["x", "y"]], "h": False},
            {"p": "あいうえおかきく。", "y": 0.3},
            {"p": "次", "y": 0.5},
        ]


class TestIngestPdf:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ingest_pdf

        return ingest_pdf

    @pytest.fixture
    def read(self, mod, monkeypatch, book):
        """PDF を読んだ結果を決める。pdf_part に渡された仕事の一覧を返す"""

        def make(pages, missing=None):
            class Pool:
                def __init__(self, workers):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def map(self, fn, jobs):
                    return map(fn, jobs)

            jobs = []
            book([None] * len(pages))
            monkeypatch.setattr(mod, "ProcessPoolExecutor", Pool)
            monkeypatch.setattr(mod, "ocr_missing", lambda: missing)
            monkeypatch.setattr(mod, "pdf_part", lambda job: jobs.append(job) or pages)
            return jobs

        return make

    def test_makes_units_from_pages(self, target, read, course, tmp_path):
        # arrange
        cfg = {"type": "pdf", "path": "a.pdf"}
        c = course({"s": cfg})
        (c.root / "a.pdf").write_bytes(b"%PDF")
        text = [
            {"l": "第1章 要求", "y": 0.1, "s": 18},
            {"l": "本文です。", "y": 0.3, "s": 10},
            {"l": "- 5 -", "y": 0.95, "s": 8},
        ]
        good = {"blocks": [{"p": "読めた本文の段落", "y": 0.5}, {"p": "題", "y": 0.1}]}
        jobs = read(
            [
                (1, text, [("1", "構成")], ["一"], None),
                (2, [], [], [], None),
                (3, [], [], [], {**good, "conf": 90, "vert": True}),
                (4, [], [], ["四"], {"blocks": [{"p": "でたらめ"}], "conf": 40, "vert": False}),
            ]
        )

        # act
        actual = target(c, "s", cfg, tmp_path)

        # assert
        assert (actual, jobs[0][1], jobs[0][3]["cache"]) == (
            (
                [
                    {
                        "n": 1,
                        "label": "PDF 1ページ(紙面 p.5)",
                        "link": "#page=1",
                        "head": "第1章 要求",
                        "y": 0.1,
                        "blocks": [{"p": "第1章 要求", "y": 0.1}, {"p": "本文です。", "y": 0.3}],
                    },
                    {
                        "n": 2,
                        "label": "PDF 2ページ",
                        "link": "#page=2",
                        "head": "",
                        "y": 0,
                        "blocks": [],
                    },
                    {
                        "n": 3,
                        "label": "PDF 3ページ",
                        "link": "#page=3",
                        "head": "題",
                        "y": 0,
                        "blocks": good["blocks"],
                        "ocr": 90,
                        "vert": True,
                    },
                    {
                        "n": 4,
                        "label": "PDF 4ページ",
                        "link": "#page=4",
                        "head": "",
                        "y": 0,
                        "blocks": [],
                        "ocr": 40,
                        "vert": False,
                    },
                ],
                {"1": {"unit": 1, "title": "構成", "image": "fig_1.png"}},
                ["一", "四"],
            ),
            [1, 2, 3, 4],
            str(c.work / "ocr/s"),
        )

    def test_reads_converted_pdf_without_ocr(self, target, read, tmp_path):
        # arrange
        jobs = read([(1, [], [], [], None)])

        # act
        target(None, "s", {"type": "image"}, tmp_path, tmp_path / "doc.pdf")

        # assert
        assert jobs == [(str(tmp_path / "doc.pdf"), [1], str(tmp_path), None)]

    def test_dies_on_scanned_page_without_tesseract(self, target, read, tmp_path):
        # arrange
        lost = {"missing": "tesseract がない"}
        read([(1, [], [], [], lost)], lost["missing"])
        (tmp_path / "a.pdf").write_bytes(b"%PDF")

        # act
        with pytest.raises(SystemExit) as e:
            target(None, "s", {"type": "pdf"}, tmp_path, tmp_path / "a.pdf")

        # assert
        assert str(e.value) == (
            "誤り: 資料 s に、文字の入っていないページ(スキャン)が 1 ページある。"
            "OCR で本文を作るのに tesseract がない"
        )


class TestSourceFile:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import source_file

        return source_file

    def test_returns_path(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}})
        (c.root / "a.pdf").write_bytes(b"%PDF")

        # act
        actual = target(c, "s", {"path": "a.pdf"})

        # assert
        assert actual == c.root / "a.pdf"

    def test_dies_without_file(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}})

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s", {})

        # assert
        assert str(e.value) == f"誤り: 資料 s のファイルがない: {c.root}"


class TestSoffice:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import soffice

        return soffice

    def test_finds_libreoffice(self, target, mod, monkeypatch):
        # arrange
        monkeypatch.setattr(
            mod.shutil, "which", lambda name: "/bin/lo" if name == "libreoffice" else None
        )

        # act
        actual = target()

        # assert
        assert actual == "/bin/lo"

    def test_dies_without_libreoffice(self, target, mod, monkeypatch):
        # arrange
        monkeypatch.setattr(mod.shutil, "which", lambda name: None)
        monkeypatch.setattr(mod.os.path, "exists", lambda path: False)

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert str(e.value).startswith("誤り: この種類の資料を読むには LibreOffice が要る")


class TestPptxExtra:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import pptx_extra

        return pptx_extra

    def test_reads_notes_and_hidden_slides(self, target, tmp_path):
        # arrange
        from pptx import Presentation

        deck = Presentation()
        noted, hidden, _ = (deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(3))
        noted.notes_slide.notes_text_frame.text = " メモ "
        hidden._element.set("show", "0")
        deck.save(str(tmp_path / "a.pptx"))

        # act
        actual = target(tmp_path / "a.pptx")

        # assert
        assert actual == (["メモ", ""], [2])


class TestBullets:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import bullets

        return bullets

    def test_puts_mark_on_next_line(self, target):
        # arrange
        table = {"t": [["a"]], "h": False}

        # act
        actual = target([{"p": "•"}, {"p": "項目"}, {"p": "文"}, {"p": "■"}, table])

        # assert
        assert actual == [{"p": "・項目"}, {"p": "文"}, table]


class TestIngestOffice:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ingest_office

        return ingest_office

    @pytest.fixture
    def office(self, mod, monkeypatch, course, tmp_path):
        """資料を置き、LibreOffice と PDF の読み取りを差し替える。(教材, 設定, 置き場所) を返す"""

        def make(name, cfg=None, notes=(), hidden=(), made=True, slow=False):
            cfg = {"type": "office", "path": name, **(cfg or {})}
            c = course({"s": cfg})
            (c.root / name).write_bytes(b"x")

            def run(cmd, **kw):
                if slow:
                    raise subprocess.TimeoutExpired(cmd, 300)
                if made:
                    Path(cmd[6], Path(name).stem + ".pdf").write_bytes(b"%PDF")
                return SimpleNamespace(stderr="", stdout="変換に失敗")

            units = [{"n": 1, "blocks": [{"p": "•"}, {"p": "項目"}]}, {"n": 2, "blocks": []}]
            monkeypatch.setattr(mod, "soffice", lambda: "soffice")
            monkeypatch.setattr(mod.subprocess, "run", run)
            monkeypatch.setattr(mod, "ingest_pdf", lambda *args: (units, {}, []))
            monkeypatch.setattr(mod, "pptx_extra", lambda path: (list(notes), list(hidden)))
            return c, cfg, tmp_path

        return make

    def test_reads_slides_with_notes(self, target, office):
        # arrange
        c, cfg, dst = office("a.pptx", notes=["メモ\n\n 続き", ""], hidden=[3])

        # act
        units, figs, warns = target(c, "s", cfg, dst)

        # assert
        assert (
            units,
            figs,
            [w.split("(")[0].split("。")[0] for w in warns],
            (dst / "doc.pdf").is_file(),
        ) == (
            [
                {
                    "n": 1,
                    "label": "スライド 1",
                    "blocks": [
                        {"p": "・項目"},
                        {"p": "発表者ノート: メモ", "y": 1},
                        {"p": "続き", "y": 1},
                    ],
                },
                {"n": 2, "label": "スライド 2", "blocks": []},
            ],
            {},
            ["非表示のスライドは読まない: 3 枚目", "発表者ノートを読んだ", MOVED],
            True,
        )

    @pytest.mark.parametrize(
        ("name", "cfg", "notes", "expected"),
        [
            (
                "a.pptx",
                {"notes": False},
                ["メモ", ""],
                ["スライド 2", "発表者ノートは読んでいない"],
            ),
            (
                "a.pptx",
                {},
                ["メモ"],
                ["スライド 2", "発表者ノートは、スライドと枚数が合わないので読んでいない"],
            ),
            ("a.pptx", {}, ["", ""], ["スライド 2", MOVED]),
            ("a.docx", {}, [], ["2ページ", MOVED]),
        ],
    )
    def test_leaves_notes_out(self, target, office, name, cfg, notes, expected):
        # arrange
        c, cfg, dst = office(name, cfg, notes)

        # act
        units, _, warns = target(c, "s", cfg, dst)

        # assert
        assert [
            units[1]["label"],
            warns[0].split("(")[0].split("。")[0],
            len(units[0]["blocks"]),
        ] == [*expected, 1]

    def test_dies_on_timeout(self, target, office):
        # arrange
        c, cfg, dst = office("a.docx", slow=True)

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s", cfg, dst)

        # assert
        assert str(e.value).startswith("誤り: 資料 s を PDF にできない(5 分待っても終わらない)")

    def test_dies_when_not_converted(self, target, office):
        # arrange
        c, cfg, dst = office("a.docx", made=False)

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s", cfg, dst)

        # assert
        assert str(e.value) == f"誤り: 資料 s を PDF にできない: {c.root / 'a.docx'}\n変換に失敗"


class TestFrames:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib.ingest import frames

        heif = SimpleNamespace(register_heif_opener=lambda: None)
        monkeypatch.setitem(sys.modules, "pillow_heif", heif)
        return frames

    def test_returns_all_pages_of_tiff_on_white(self, target, tmp_path):
        # arrange
        clear = Image.new("RGBA", (4, 2), (0, 0, 0, 0))
        clear.save(tmp_path / "a.tiff", save_all=True, append_images=[clear])
        clear.save(tmp_path / "a.png")

        # act
        actual = [*target(tmp_path / "a.tiff"), *target(tmp_path / "a.png")]

        # assert
        assert [(im.mode, im.getpixel((0, 0))) for im in actual] == [("RGB", (255, 255, 255))] * 3

    def test_dies_on_broken_image(self, target, tmp_path):
        # arrange
        (tmp_path / "a.png").write_bytes(b"x")

        # act
        with pytest.raises(SystemExit) as e:
            list(target(tmp_path / "a.png"))

        # assert
        assert str(e.value).startswith(f"誤り: 画像を読めない: {tmp_path / 'a.png'}")


class TestIngestImage:
    @pytest.fixture
    def target(self, mod, monkeypatch):
        monkeypatch.setattr(mod, "frames", lambda path: [Image.new("RGB", (4, 4))])
        return mod.ingest_image

    def test_makes_pdf_of_images_in_folder(self, target, course, tmp_path):
        # arrange
        c = course({"s": {"type": "image"}})
        for name in ("pics/10.png", "pics/2.PNG", "pics/memo.txt"):
            (c.root / name).parent.mkdir(exist_ok=True)
            (c.root / name).write_bytes(b"x")

        # act
        units, _, _ = target(c, "s", {"path": "pics"}, tmp_path)

        # assert
        assert ([u["head"] for u in units], units[1], (tmp_path / "doc.pdf").is_file()) == (
            ["2.PNG", "10.png"],
            {"n": 2, "label": "画像 2", "link": "#page=2", "head": "10.png", "y": 0, "blocks": []},
            True,
        )

    def test_reads_single_file(self, target, course, tmp_path):
        # arrange
        c = course({"s": {"type": "image"}})
        (c.root / "a.png").write_bytes(b"x")

        # act
        units, _, _ = target(c, "s", {"path": "a.png"}, tmp_path)

        # assert
        assert [u["head"] for u in units] == ["a.png"]

    def test_dies_without_images(self, target, course, tmp_path):
        # arrange
        c = course({"s": {"type": "image"}})

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s", {}, tmp_path)

        # assert
        assert str(e.value) == f"誤り: 資料 s の画像がない: {c.root}"


class TestTranscript:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import transcript

        return transcript

    @pytest.fixture
    def typed(self, course):
        """src/text_s.md を書いた教材"""

        def make(text):
            c = course({"s": {"type": "pdf"}})
            c.src.mkdir()
            (c.src / "text_s.md").write_text(text, encoding="utf-8")
            return c

        return make

    def test_replaces_page_with_typed_text(self, target, typed):
        # arrange
        c = typed("## 2\n# 見出し\n- 項目\n| a | b |\n|---|:-:|\n| 1 | 2 |\n\n| x | y |\n本文\n")
        units = [
            {"n": 1, "head": "一", "blocks": []},
            {"n": 2, "head": "二", "blocks": [{"p": "誤字"}], "ocr": 60, "vert": False},
        ]
        warns = ["2 ページはほとんど文字を取り出せない", "1 ページに読み取れない字がある"]

        # act
        actual = target(c, "s", units, warns)

        # assert
        assert (actual[0], list(actual[1]), units) == (
            ["1 ページに読み取れない字がある"],
            [2],
            [
                {"n": 1, "head": "一", "blocks": []},
                {
                    "n": 2,
                    "head": "見出し",
                    "blocks": [
                        {"p": "見出し", "y": 0},
                        {"p": "・項目", "y": 0},
                        {"t": [["a", "b"], ["1", "2"]], "h": True},
                        {"t": [["x", "y"]], "h": False},
                        {"p": "本文", "y": 0},
                    ],
                    "typed": True,
                },
            ],
        )

    def test_keeps_units_without_file(self, target, course):
        # arrange
        c = course({"s": {"type": "pdf"}})

        # act
        actual = target(c, "s", [{"n": 1}], ["注意"])

        # assert
        assert actual == (["注意"], {})

    def test_dies_on_unknown_page(self, target, typed):
        # arrange
        c = typed("## 3\n本文\n")

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s", [{"n": 1}], [])

        # assert
        assert str(e.value) == f"誤り: {c.src / 'text_s.md'}: ない番号が書いてある: [3](1〜1)"


class TestPdfImage:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import pdf_image

        return pdf_image

    @pytest.fixture
    def c(self, course):
        c = course({"s": {"type": "pdf"}})
        Image.new("RGB", (40, 20), "white").save(c.root / "a.pdf")
        return c

    def test_renders_page(self, target, c):
        # act
        actual = target(c, {"path": "a.pdf"}, 1, dpi=72)

        # assert
        assert (actual.mode, actual.size) == ("RGB", (40, 20))

    def test_dies_on_page_out_of_range(self, target, c):
        # act
        with pytest.raises(SystemExit) as e:
            target(c, {"path": "a.pdf"}, 2)

        # assert
        assert str(e.value) == "誤り: PDF に 2 ページはない(全 1 ページ)"


class TestIngestText:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ingest_text

        return ingest_text

    def test_reads_text_as_web_page(self, target, mod, monkeypatch, course, tmp_path):
        # arrange
        c = course({"s": {"type": "text"}})
        (c.root / "memo.md").write_text("# 題", encoding="utf-8")
        calls = []
        monkeypatch.setattr(mod.textdoc, "make", lambda *args: calls.append(args) or ["前"])
        monkeypatch.setattr(
            mod, "ingest_web", lambda *args: calls.append(args[4]) or (["u"], {}, ["後"])
        )

        # act
        actual = target(c, "s", {"path": "memo.md"}, tmp_path)

        # assert
        assert (actual, calls) == (
            (["u"], {}, ["前", "後"]),
            [
                (c.root / "memo.md", "memo", tmp_path / "doc.html"),
                (tmp_path / "doc.html").as_uri(),
            ],
        )


class TestIngestWeb:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import ingest_web

        return ingest_web

    @pytest.fixture
    def tab(self, mod, monkeypatch):
        """digesta のブラウザの代わり。got はページから取り出した中身、tops は見出しの位置"""

        class Tab:
            url = "https://example.com/a#top"

            def __init__(self, got, tops):
                self.got, self.tops, self.done = got, tops, []

            def goto(self, url, **kw):
                self.done.append(url)

            def wait_for_timeout(self, ms):
                pass

            def evaluate(self, js, arg=None):
                return (
                    self.got
                    if js == mod.WEB_JS
                    else self.tops[arg - 1]
                    if "innerHeight" in js
                    else None
                )

            def screenshot(self, path, timeout=None):
                if path.endswith("fig_2.png"):
                    raise RuntimeError("時間切れ\n詳しい説明")

            def locator(self, selector):
                return SimpleNamespace(first=self)

            def close(self):
                self.done.append("close")

            def stop(self):
                self.done.append("stop")

        def make(got, tops):
            from sciolib import common

            tab = Tab(got, tops)
            browser = SimpleNamespace(browser=lambda *args: (tab, tab, tab), web_url=lambda u: u)
            monkeypatch.setattr(sys, "path", list(sys.path))
            monkeypatch.setattr(common, "digesta_dir", lambda: Path("/digesta"))
            monkeypatch.setitem(sys.modules, "digestlib.browser", browser)
            return tab

        return make

    def test_reads_headings_and_figures(self, target, tab, tmp_path):
        # arrange
        table = {"t": [["a"]], "h": False}
        got = {
            "units": [
                {"head": "記事", "id": "", "blocks": ["はじめに"]},
                {"head": "第 1 節", "id": "sec 1", "blocks": [table]},
                {"head": "まとめ", "id": "", "blocks": []},
            ],
            "figs": [{"unit": 1, "title": "図A"}, {"unit": 2, "title": "図B"}],
        }
        page = tab(got, [0.2, -0.1, 0.97])
        url = "https://example.com/a"

        # act
        units, figs, warns = target(None, "s", {"url": url}, tmp_path)

        # assert
        assert (units, figs, [w.split("。")[0] for w in warns], page.done) == (
            [
                {
                    "n": 1,
                    "label": "記事",
                    "link": url,
                    "head": "記事",
                    "y": 0.2,
                    "blocks": [{"p": "はじめに"}],
                },
                {
                    "n": 2,
                    "label": "第1節",
                    "link": url + "#sec%201",
                    "head": "第 1 節",
                    "y": 0,
                    "blocks": [table],
                },
                {
                    "n": 3,
                    "label": "まとめ",
                    "link": url + "#:~:text=" + quote("まとめ"),
                    "head": "まとめ",
                    "y": 0,
                    "blocks": [],
                },
            ],
            {"1": {"unit": 1, "title": "図A", "image": "fig_1.png"}},
            ["図 2(図B)を撮れなかった: 時間切れ", "本文がほとんど取れていない"],
            [url, "close", "stop"],
        )

    def test_links_only_anchor_for_local_file(self, target, tab, tmp_path):
        # arrange
        tab({"units": [{"head": "題", "id": "s1", "blocks": []}], "figs": []}, [0.1])

        # act
        actual = target(None, "s", {}, tmp_path, "file:///doc.html")

        # assert
        assert actual == (
            [{"n": 1, "label": "題", "link": "#s1", "head": "題", "y": 0.1, "blocks": []}],
            {},
            [],
        )


class TestIngest:
    @pytest.fixture
    def target(self, mod, monkeypatch):
        now = datetime(2026, 12, 30, 10, tzinfo=timezone(timedelta(hours=9)))
        clock = SimpleNamespace(now=lambda: SimpleNamespace(astimezone=lambda: now))
        monkeypatch.setattr(mod, "datetime", clock)
        return mod.ingest

    @pytest.fixture
    def reader(self, mod, monkeypatch, course):
        """資料の種類と、読んだ結果を決めた教材"""

        def make(kind, units, figs=None, warns=()):
            monkeypatch.setattr(mod, f"ingest_{kind}", lambda *args: (units, figs or {}, [*warns]))
            return course({"s": {"type": kind}})

        return make

    def test_writes_source_json_and_unit_texts(self, target, reader, capsys):
        # arrange
        table = {"t": [["a", "b"], ["1", "2"]], "h": True}
        units = [{"n": 1, "label": "PDF 1ページ", "head": "題", "blocks": [{"p": "本文"}, table]}]
        figs = {"1": {"unit": 1, "title": "図", "image": "fig_1.png"}}
        c = reader("pdf", units, figs, ["気をつける"])
        dst = c.work / "sources/s"
        dst.mkdir(parents=True)
        (dst / "old.txt").write_text("前の結果", encoding="utf-8")

        # act
        actual = target(c, "s")

        # assert
        assert {
            "returned": actual,
            "files": sorted(f.name for f in c.work.rglob("*") if f.is_file()),
            "json": json.loads((dst / "source.json").read_text(encoding="utf-8")),
            "text": (dst / "unit_001.txt").read_text(encoding="utf-8"),
            "out": capsys.readouterr().out,
        } == {
            "returned": (units, figs),
            "files": ["source.json", "unit_001.txt"],
            "json": {
                "id": "s",
                "type": "pdf",
                "fetched": "2026-12-30T10:00:00+09:00",
                "units": units,
                "figs": figs,
            },
            "text": "[PDF 1ページ]\n本文\n| a | b |\n| 1 | 2 |\n",
            "out": f"資料 s: 1 ページ、表 1 個、図 1 個 → {dst}\n  注意: 気をつける\n",
        }

    def test_lists_images_not_typed_yet(self, target, reader, capsys):
        # arrange
        units = [{"n": n, "label": f"画像 {n}", "head": "", "blocks": []} for n in (1, 2)]
        c = reader("image", units)
        c.src.mkdir()
        (c.src / "text_s.md").write_text("## 1\n文字\n", encoding="utf-8")

        # act
        target(c, "s")

        # assert
        assert capsys.readouterr().out.split("\n")[1].split("(")[0] == (
            "  注意: 文字をまだ書き起こしていない画像: 2"
        )

    def test_counts_headings_for_web(self, target, reader, capsys):
        # arrange
        c = reader("web", [{"n": 1, "label": "題", "head": "題", "blocks": []}])

        # act
        target(c, "s")

        # assert
        assert capsys.readouterr().out == (
            f"資料 s: 1 見出し、表 0 個、図 0 個 → {c.work / 'sources/s'}\n"
        )

    @pytest.mark.parametrize(
        ("page", "ask", "expected"),
        [
            (
                {"blocks": [{"p": "本文"}], "ocr": 90, "vert": True},
                30,
                (
                    "OCR で本文を作ったページ: 1 ページ(うち縦書き 1)。誤りがありうる。"
                    "視聴ページに、その旨とページ番号が出る"
                ),
            ),
            (
                {"blocks": [], "ocr": 40, "vert": False},
                30,
                (
                    "OCR の信頼度が低いページ(80 未満。かっこの中が信頼度。"
                    "50 未満は読めていないので、本文に入れていない): 1(40)\n"
                    "    → shot で画像を見て src/text_s.md に書き起こし、もう一度 ingest する"
                    "(書き方は references/sources.md)。尋ねずに進めてよい"
                ),
            ),
            (
                {"blocks": [], "ocr": 40, "vert": False},
                0,
                (
                    "OCR の信頼度が低いページ(80 未満。かっこの中が信頼度。"
                    "50 未満は読めていないので、本文に入れていない): 1(40)\n"
                    "    → shot で画像を見て src/text_s.md に書き起こし、もう一度 ingest する"
                    "(書き方は references/sources.md)。1 ページあるので、始める前に、"
                    "枚数と見込みの時間(1 ページ 20〜40 秒)をユーザーに伝えて尋ねる"
                ),
            ),
        ],
    )
    def test_warns_about_ocr(self, target, reader, mod, monkeypatch, capsys, page, ask, expected):
        # arrange
        monkeypatch.setattr(mod, "OCR_ASK", ask)
        c = reader("pdf", [{"n": 1, "label": "PDF 1ページ", "head": "", **page}])

        # act
        target(c, "s")

        # assert
        assert capsys.readouterr().out.split("  注意: ")[1:] == [expected + "\n"]

    def test_dies_on_unknown_type(self, target, course):
        # arrange
        c = course({"s": {"type": "movie"}})

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "s")

        # assert
        assert str(e.value) == (
            "誤り: 資料 s の type は pdf / office / image / web / text のどれか(いまは 'movie')"
        )


class TestOutline:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import outline

        return outline

    def test_prints_heads_with_size_and_figures(self, target, capsys):
        # arrange
        units = [
            {"n": 1, "head": "題", "blocks": [{"p": "あいう"}, {"t": []}]},
            {"n": 2, "head": "次", "blocks": []},
        ]

        # act
        target(units, {"1": {"unit": 1}, "2": {"unit": 1}})

        # assert
        assert capsys.readouterr().out == "    1  題  [3 字、図 1, 2]\n    2  次  [0 字]\n"


class TestSpan:
    @pytest.fixture
    def target(self):
        from sciolib.ingest import span

        return span

    @pytest.fixture
    def c(self, course):
        units = [
            {"n": 1, "blocks": [{"p": "前"}, {"p": "第2節 A"}, {"t": [["a"]]}]},
            {"n": 2, "blocks": []},
            {"n": 3, "blocks": [{"p": "後"}, {"p": "第 9 節"}, {"p": "次の章"}]},
        ]
        return course({"s": {"type": "pdf"}}, {"s": units})

    def test_cuts_pages_at_heading_and_until(self, target, c):
        # arrange
        source = {"id": "s", "from": 1, "to": 3, "heading": "第 2 節", "until": "第9節"}

        # act
        actual = target(c, {"n": 1, "source": [source]})

        # assert
        assert actual == [
            {"sid": "s", "unit": {"n": 1, "blocks": [{"p": "第2節 A"}, {"t": [["a"]]}]}},
            {"sid": "s", "unit": {"n": 3, "blocks": [{"p": "後"}]}},
        ]

    def test_dies_on_bad_range(self, target, c):
        # act
        with pytest.raises(SystemExit) as e:
            target(c, {"n": 1, "source": [{"id": "s", "from": 4}]})

        # assert
        assert str(e.value) == "誤り: ch01: 資料 s の範囲 4〜4 がおかしい(1〜3)"


class TestOpeningShot:
    @pytest.fixture
    def target(self, mod, monkeypatch):
        monkeypatch.setattr(mod, "pdf_image", lambda c, cfg, page: Image.new("RGB", (1000, 2000)))
        return mod.opening_shot

    @pytest.fixture
    def pdf(self, course):
        """2 ページの PDF を取り込んだ教材"""

        def make(cfg=None):
            c = course({"s": {"type": "pdf", "path": "a.pdf", **(cfg or {})}})
            blocks = [{"t": [["a"]]}, {"p": "1.2 要求", "y": 0.5}]
            put(c, "s", "pdf", [{"n": 1, "label": "PDF 1ページ", "y": 0.1, "blocks": blocks}])
            return c

        return make

    def test_returns_none_without_source(self, target):
        # act
        actual = target(None, {"source": []}, None)

        # assert
        assert actual is None

    def test_copies_shot_of_web_heading(self, target, course, tmp_path):
        # arrange
        c = course({"w": {"type": "web", "url": "https://example.com", "title": "記事"}})
        d = put(c, "w", "web", [{"n": 1, "y": 0.3}, {"n": 2, "y": 0.4}])
        (d / "shot_2.png").write_bytes(b"png")

        # act
        actual = target(c, {"source": [{"id": "w", "from": 2}]}, tmp_path / "a/open.png")

        # assert
        assert (actual, (tmp_path / "a/open.png").read_bytes()) == ((0.4, "出典: 記事"), b"png")

    def test_crops_page_around_heading(self, target, pdf, tmp_path):
        # arrange
        d = {"kind": "chapter", "source": [{"id": "s", "heading": "1.2 要求"}]}

        # act
        actual = target(pdf(), d, tmp_path / "open.png")

        # assert
        assert (actual, Image.open(tmp_path / "open.png").size) == (
            (0.2, "出典: 試験 PDF 1ページ"),
            (1000, 735),
        )

    def test_shows_top_of_page_for_overview(self, target, pdf, tmp_path):
        # act
        actual = target(
            pdf({"cite": "引用元"}),
            {"kind": "overview", "source": [{"id": "s"}]},
            tmp_path / "o.png",
        )

        # assert
        assert actual == (0, "引用元 PDF 1ページ")
