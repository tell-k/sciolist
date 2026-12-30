import os
from types import SimpleNamespace

import pytest
import yaml

PDF = {"type": "pdf", "path": "sources/book.pdf", "title": "本"}
SRC = {
    "type": "pdf",
    "units": [{"n": 3, "label": "PDF 3ページ"}],
    "figs": {"2": {"image": "fig_2.png", "title": "図の題", "unit": 3}},
}


def chapter(**over):
    """検査を通る、いちばん小さい原稿"""
    return {
        "n": 1,
        "kind": "chapter",
        "label": "第1章",
        "title": "一章",
        "source": [{"id": "main"}],
        "summary": "要約",
        "opening": "はじめに",
        "sections": [
            {
                "title": "節",
                "say": "節の話",
                "topics": [{"title": "話題", "slides": [{"say": "説明", "heading": "見出し"}]}],
            }
        ],
        "outro_say": "まとめ",
        "outro_bye": "では",
        **over,
    }


def section(*slides, **over):
    return {"title": "節", "say": "節の話", "topics": [{"title": "話題", "slides": slides}], **over}


@pytest.fixture
def c(tmp_path, monkeypatch):
    """教材の代わり。資料 main(PDF)を取り込み済みにする"""
    from sciolib import ingest

    monkeypatch.setattr(ingest, "load", lambda c, sid: SRC)
    return SimpleNamespace(
        root=tmp_path,
        work=tmp_path / "work",
        title="教材",
        label="教材",
        apply={},
        sources={"main": PDF},
        ch=lambda d: tmp_path / f"ch{d['n']:02d}",
    )


class TestUnfold:
    @pytest.fixture
    def target(self):
        from sciolib.text import unfold

        return unfold

    def test_removes_spaces_between_wide_chars_in_prose(self, target):
        # arrange
        d = {"n": 1, "title": "あ い", "sections": [{"say": "あ\n  い a b"}]}

        # act
        actual = target(d)

        # assert
        assert actual == {"n": 1, "title": "あ い", "sections": [{"say": "あい a b"}]}


class TestTag:
    @pytest.fixture
    def target(self):
        from sciolib.text import tag

        return tag

    def test_returns_label_for_each_kind_of_slide(self, target, c):
        # arrange
        slides = [{"apply": True}, {"ref": 42}, {"ref": "第3章"}, {"extra": True}, {}]

        # act
        actual = [target(c, x) for x in slides]

        # assert
        assert actual == ["置き換えて考えると", "原典 p.42", "原典 第3章", "原典にはない紹介", None]


class TestPrepare:
    @pytest.fixture
    def target(self):
        from sciolib.text import prepare

        return prepare

    def test_labels_slides(self, target, c):
        # arrange
        c.apply = {"mode": "add", "label": "現場では"}
        d = {"sections": [section({"say": "a", "apply": True}, {"say": "b"})]}

        # act
        actual = target(c, d)

        # assert
        assert actual["sections"][0]["topics"][0]["slides"] == [
            {"say": "a", "label": "現場では"},
            {"say": "b"},
        ]

    def test_drops_applied_slides_when_mode_is_none(self, target, c):
        # arrange
        c.apply = {"mode": "none"}
        d = {
            "sections": [
                section({"say": "a", "apply": True}, title="消える節"),
                section({"say": "b"}, title="残る節"),
            ]
        }

        # act
        actual = target(c, d)

        # assert
        assert [s["title"] for s in actual["sections"]] == ["残る節"]


class TestFigure:
    @pytest.fixture
    def target(self):
        from sciolib.text import figure

        return figure

    def test_uses_given_image(self, target, c):
        # arrange
        (c.root / "a.png").write_bytes(b"x")
        f = {"img": "a.png", "title": "題", "credit": "自作", "from": 1, "to": 2}

        # act
        fig, made = target(c, chapter(), f)

        # assert
        assert ({**fig, "image": fig["image"][:4]}, made) == (
            {"from": 1, "to": 2, "title": "題", "source": "自作", "image": "fig_"},
            ("file", c.root / "a.png"),
        )

    def test_uses_figure_of_source(self, target, c):
        # act
        fig, made = target(c, chapter(), {"n": 2})

        # assert
        assert ({**fig, "image": fig["image"][:4]}, made) == (
            {"title": "図の題", "source": "出典: 本 図 2(PDF 3ページ)", "image": "fig_"},
            ("file", c.work / "sources/main/fig_2.png", None),
        )

    def test_uses_part_of_page(self, target, c):
        # arrange
        f = {"source": "main", "page": 3, "box": [0, 0, 1, 0.5]}

        # act
        fig, made = target(c, chapter(source=[]), f)

        # assert
        assert ({**fig, "image": fig["image"][:4]}, made) == (
            {"title": "", "source": "出典: 本(PDF 3ページ)", "image": "fig_"},
            ("page", PDF, 3, [0, 0, 1, 0.5]),
        )

    @pytest.mark.parametrize(
        ("f", "source", "expected"),
        [
            ({"img": "none.png"}, [{"id": "main"}], "画像がない"),
            ({"n": 2}, [], "どの資料の図か分からない"),
            ({"n": 9}, [{"id": "main"}], "資料 main に図 9 がない(あるのは 2。"),
            ({"page": 3}, [{"id": "main"}], "n(図番号)、page と box"),
            ({"n": 2, "crop": [0.5, 0, 0.2, 1]}, [{"id": "main"}], "範囲は [左, 上, 右, 下]"),
        ],
    )
    def test_dies_when_figure_is_not_found(self, target, c, f, source, expected):
        # act
        with pytest.raises(SystemExit) as e:
            target(c, chapter(source=source), f)

        # assert
        assert expected in str(e.value)


class TestWriteFigure:
    @pytest.fixture
    def target(self):
        from sciolib.text import write_figure

        return write_figure

    @pytest.fixture
    def image(self):
        from PIL import Image

        return Image.new("RGB", (100, 80))

    def test_crops_page_of_pdf(self, target, c, image, monkeypatch):
        # arrange
        from PIL import Image
        from sciolib import ingest

        monkeypatch.setattr(ingest, "pdf_image", lambda c, cfg, page, dpi: image)

        # act
        target(c, ("page", PDF, 3, [0, 0, 0.5, 0.5]), c.root / "out.png")

        # assert
        assert Image.open(c.root / "out.png").size == (50, 40)

    def test_copies_image_as_it_is(self, target, c, image):
        # arrange
        from PIL import Image

        image.save(c.root / "a.png")

        # act
        target(c, ("file", c.root / "a.png"), c.root / "out.png")

        # assert
        assert Image.open(c.root / "out.png").size == (100, 80)


class TestQuizSayQ:
    @pytest.fixture
    def target(self):
        from sciolib.text import quiz_say_q

        return quiz_say_q

    def test_reads_question_and_choices(self, target):
        # arrange
        q = {"q": "<b>何</b>か", "choices": ["甲", "乙"]}

        # act
        actual = [target(2, q), target(2, {**q, "say_q": "読み方"})]

        # assert
        assert actual == ["第2問。何か A、甲。B、乙。", "読み方"]


class TestQuizSayA:
    @pytest.fixture
    def target(self):
        from sciolib.text import quiz_say_a

        return quiz_say_a

    def test_reads_answer_and_reason(self, target):
        # act
        actual = target({"answer": 2, "why": "<b>理由</b>"})

        # assert
        assert actual == "正解は、B。理由"


class TestBuild:
    @pytest.fixture
    def target(self):
        from sciolib.text import build

        return build

    def test_builds_smallest_episode(self, target, c):
        # act
        actual = target(c, chapter())

        # assert
        assert actual == (
            {
                "label": "教材",
                "number": "第1章",
                "series": "教材 解説",
                "date": "",
                "badge": "解説",
                "opening_bubble": "一章",
                "chapters": [{"title": "節", "short": "節", "color": "blue", "deco": ["doc"]}],
                "outro": {
                    "headline": "第1章の解説はここまで",
                    "thanks": "本",
                    "bye": "では",
                    "deco": ["doc", "check"],
                },
            },
            [
                {
                    "chapter": 1,
                    "topics": [
                        {"title": "話題", "icons": ["doc"], "slides": [{"heading": "見出し"}]}
                    ],
                }
            ],
            {"opening": "はじめに", "ch1": "節の話", "t1-1.1": "説明", "outro": "まとめ"},
        )

    def test_builds_figures_recap_and_quiz(self, target, c):
        # arrange
        d = chapter(
            sections=[
                section({"say": "図", "figs": [{"n": 2}]}, sub="副題"),
                section({"say": "流れ", "layout": "flow"}),
            ],
            recap={"say": "おさらい", "items": [{"text": "甲", "sub": "補足"}, {"text": "乙"}]},
            quiz=[{"q": "何か", "choices": ["甲", "乙"], "answer": 1, "why": "理由"}],
        )
        media = {}

        # act
        ep, cuts, narr = target(c, d, media)

        # assert
        image = next(iter(media))
        assert {
            "sub": ep["chapters"][0]["sub"],
            "recap": ep["chapters"][1]["recap"],
            "quiz": ep["chapters"][2]["sub"],
            "figure": cuts[0]["topics"][0]["slides"][0],
            "flow": cuts[1]["topics"][0]["slides"][0],
            "countdown": [x["layout"] for x in cuts[2]["topics"][0]["slides"]],
            "narr": list(narr),
            "media": media,
        } == {
            "sub": "副題",
            "recap": [
                {"icon": "check", "text": "甲", "sub": "補足"},
                {"icon": "check", "text": "乙"},
            ],
            "quiz": "第1章のふりかえり(1問)",
            "figure": {
                "kind": "html",
                "html": "slides/x.html",
                "figs": [
                    {"title": "図の題", "source": "出典: 本 図 2(PDF 3ページ)", "image": image}
                ],
                "layout": "text",
            },
            "flow": {"kind": "html", "html": "slides/x.html", "layout": "flow"},
            "countdown": ["quiz", "countdown", "answer"],
            "narr": [
                "opening",
                "ch1",
                "t1-1.1",
                "ch2",
                "t2-1.1",
                "recap2",
                "ch3",
                "t3-1.1",
                "t3-1.3",
                "outro",
            ],
            "media": {image: ("file", c.work / "sources/main/fig_2.png", None)},
        }


class TestSpeed:
    @pytest.fixture
    def target(self):
        from sciolib.text import speed

        return speed

    def test_reads_speed_of_narration(self, target, c):
        # arrange
        (c.root / "digesta.md").write_text("---\nnarration_speed: 1.2\n---\n", encoding="utf-8")

        # act
        actual = target(c)

        # assert
        assert actual == 1.2


class TestCheck:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import ingest
        from sciolib.text import check

        monkeypatch.setattr(ingest, "span", lambda c, d: [])
        return check

    def test_estimates_length_of_valid_script(self, target, c):
        # arrange
        c.apply = {"mode": "add", "label": "現場では"}
        quiz = {"q": "何か", "choices": ["甲", "乙"], "answer": 1, "why": "理由"}
        raw = chapter(
            sections=[
                section(
                    {"say": "置き換え", "apply": True},
                    {"say": "流れ", "layout": "flow", "steps": ["a", "b"]},
                    {"say": "表", "layout": "table", "cols": ["a", "b"], "rows": [["c", "d"]]},
                    color="teal",
                )
            ],
            recap={"say": "おさらい", "items": [{"text": "甲"}, {"text": "乙"}, {"text": "丙"}]},
            quiz=[quiz, quiz, quiz],
        )

        # act
        e, w, chars, sec, got = target(c, raw)

        # assert
        assert (e, w, chars, round(sec), list(got[2])[-1]) == (
            [],
            ["quiz の正解の位置が全部同じ"],
            134,
            60,
            "outro",
        )

    def test_warns_about_references_and_length_of_next(self, target, c, monkeypatch):
        # arrange
        from sciolib import text

        monkeypatch.setattr(text, "speed", lambda c: 0.001)
        raw = chapter(
            kind="next",
            sections=[section({"say": "紹介", "ref": 42})],
            page_html="<ul><li><a href='x'>原典</a>の本</li><li>別の本(原典 p.42)</li></ul>",
        )

        # act
        e, w, *_ = target(c, raw)

        # assert
        assert (e, w) == (
            [],
            [
                "page_html の一覧に「原典 p.…」か「原典にはない紹介」がない: 原典の本",
                "10 分をだいぶ超えそう(目安。分けるか、削るかを考える)",
            ],
        )

    def test_returns_errors_of_next(self, target, c):
        # arrange
        raw = chapter(kind="next", sections=[section({"say": "紹介"})])

        # act
        actual = target(c, raw)

        # assert
        message = (
            "話題「話題」: 紹介するものが原典のどこに載っているかを ref に書く(例 ref: p.42)。"
            "ユーザーが求めて足した、原典にないものは extra: true。1 枚にどちらか 1 つ"
        )
        assert actual == ([message], [], 0, 0, None)

    def test_returns_errors_of_apply_without_label(self, target, c):
        # arrange
        c.apply = {"mode": "add"}

        # act
        actual = target(c, chapter())

        # assert
        assert actual == (
            ["course.yaml の apply.label(置き換えのスライドの札)がない"],
            ["置き換えのスライド(apply: true)が 1 枚もない"],
            0,
            0,
            None,
        )

    def test_returns_errors_and_warnings_of_broken_script(self, target, c):
        # arrange
        raw = chapter(
            summary="",
            sections=[
                {},
                {
                    "title": "あ" * 19,
                    "say": "節の話",
                    "color": "pink",
                    "topics": [
                        {},
                        {
                            "title": "い" * 13,
                            "slides": [
                                {"apply": True},
                                {
                                    "say": "う" * 191,
                                    "ref": "p.1",
                                    "label": "札",
                                    "heading": "え" * 25,
                                    "layout": "bad",
                                },
                                {"say": "流れ", "layout": "flow", "steps": ["a"]},
                                {"say": "表", "layout": "table"},
                                {"say": "表", "layout": "table", "rows": [["a", "b"], ["c"]]},
                                {"say": "点", "points": ["お" * 35, "b", "c", "d", "e"]},
                            ],
                        },
                    ],
                },
            ],
            recap={"items": [{"text": "か" * 23}]},
            quiz=[
                {"q": "何か"},
                {"q": "き" * 61, "choices": ["く" * 35, "b"], "answer": 3, "why": "け" * 71},
            ],
            outro_say="おつかれさまでした。",
            outro_bye="次は、第2章です",
        )

        # act
        e, w, *rest = target(c, raw)

        # assert
        at = f"話題「{'い' * 13}」"
        errors = [
            "summary がない",
            "section 1 に title がない",
            "section 1 に say がない",
            "section 1 に topics がない",
            "section 2 の color が不正: pink",
            "section 2 の話題「None」に title か slides がない",
            f"{at}に say のないスライドがある",
            f"{at}: ref と extra を書けるのは",
            f"{at}の layout が不正: bad",
            f"{at}の flow の steps は 2〜5 個",
            f"{at}の table に rows がない",
            f"{at}の table の列の数がそろっていない",
            "置き換えのスライド(apply: true)があるが",
            "recap は say と、ちょうど 3 個の items を書く",
            "quiz に choices, answer, why がない: 何か",
            "quiz の answer が範囲の外",
        ]
        warnings = [
            "section 2 の title が長い(19 字、18 字まで)",
            "section 2 の short が長い(9 字まで)",
            f"{at}の題が長い(13 字、12 字まで)",
            f"{at}の say が長い(191 字、190 字まで)",
            f"{at}: 置き換えの札は label でなく",
            f"{at}の heading が長い(25 字、24 字まで)",
            f"{at}の points が 5 個(4 個まで)",
            f"{at}の point が長い(35 字、34 字まで)",
            "recap の text が長い(23 字、22 字まで)",
            "quiz の q が長い(61 字、60 字まで)",
            "quiz の選択肢が長い(35 字、34 字まで)",
            "quiz の why が長い(71 字、70 字まで)",
            "締めで次の動画を案内している",
            "締めが「おつかれさまでした」だけになっている",
        ]
        assert (
            [x[: len(y)] for x, y in zip(e, errors, strict=True)],
            [x[: len(y)] for x, y in zip(w, warnings, strict=True)],
            rest,
        ) == (errors, warnings, [0, 0, None])


class TestDump:
    @pytest.fixture
    def target(self):
        from sciolib.text import dump

        return dump

    def test_keeps_order_and_japanese(self, target):
        # act
        actual = target({"b": "あ", "a": 1})

        # assert
        assert actual == "b: あ\na: 1\n"


class TestPut:
    @pytest.fixture
    def target(self):
        from sciolib.text import put

        return put

    def test_writes_new_file(self, target, tmp_path):
        # act
        target(tmp_path / "a/b.txt", "あ")

        # assert
        assert (tmp_path / "a/b.txt").read_text(encoding="utf-8") == "あ"

    def test_leaves_same_file_untouched(self, target, tmp_path):
        # arrange
        path = tmp_path / "b.txt"
        path.write_text("あ", encoding="utf-8")
        os.utime(path, (1, 1))

        # act
        target(path, "あ")

        # assert
        assert path.stat().st_mtime == 1


class TestWrite:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import ingest, text

        self.figures = []
        self.shot = None
        monkeypatch.setattr(ingest, "opening_shot", lambda c, d, dst: self.shot)
        monkeypatch.setattr(
            text, "write_figure", lambda c, made, dst: self.figures.append(dst.name)
        )
        return text.write

    def read(self, root):
        dg = root / "digest"
        return {
            "shot": yaml.safe_load((dg / "episode.yaml").read_text(encoding="utf-8")).get(
                "page_shot"
            ),
            "conf": yaml.safe_load(
                (root / "digesta.md").read_text(encoding="utf-8").split("---")[1]
            ),
            "yomi": (dg / "narration.md").read_text(encoding="utf-8").split("## 読み\n")[1],
            "js": '<script src="../lib/pict.js"></script>'
            in (dg / "slides/x.html").read_text(encoding="utf-8"),
            "figures": self.figures,
        }

    def test_uses_own_shot_and_shared_bgm(self, target, c):
        # arrange
        (c.root / "shot.png").write_bytes(b"png")
        (c.root / "bgm.wav").write_bytes(b"wav")
        raw = chapter(
            shot={"img": "shot.png", "credit": "自作"},
            yomi={"要求": "ようきゅう"},
            sections=[section({"say": "図", "figs": [{"n": 2}]})],
        )

        # act
        root = target(c, raw)

        # assert
        actual = self.read(root)
        assert {**actual, "figures": len(actual["figures"]), "root": root.name} == {
            "shot": {"y": 0, "source": "自作"},
            "conf": {"file_names": "en", "bgm": "../bgm.wav"},
            "yomi": "- 「: 、\n- 」: 、\n- 『: 、\n- 』: 、\n- 要求: ようきゅう\n",
            "js": True,
            "figures": 1,
            "root": "ch01",
        }

    def test_uses_shot_of_source_and_keeps_made_figures(self, target, c, monkeypatch):
        # arrange
        from sciolib import text

        self.shot = (0.3, "出典: 本")
        (c.root / "bgm.wav").write_bytes(b"wav")
        (c.root / "digesta.md").write_text("---\nbgm: own.wav\n---\n", encoding="utf-8")
        root = c.root / "elsewhere"
        (root / "digest/media").mkdir(parents=True)
        (root / "digest/media/old.png").write_bytes(b"png")
        made = {"old.png": ("page", PDF, 3, None), "new.png": ("page", PDF, 4, None)}
        build = text.build
        monkeypatch.setattr(
            text, "build", lambda c, d, media: media.update(made) or build(c, d, media)
        )

        # act
        target(c, chapter(), style={"style": "business"}, root=root)

        # assert
        assert self.read(root) == {
            "shot": {"y": 0.3, "source": "出典: 本"},
            "conf": {"file_names": "en", "style": "business"},
            "yomi": "- 「: 、\n- 」: 、\n- 『: 、\n- 』: 、\n",
            "js": True,
            "figures": ["new.png"],
        }

    def test_omits_shot_without_source(self, target, c):
        # act
        root = target(c, chapter())

        # assert
        assert self.read(root)["shot"] is None
