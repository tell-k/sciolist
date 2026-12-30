import sys
from types import SimpleNamespace

import pytest
import yaml


class FakePage:
    """Playwright のページの代わり。撮った画像の名前と、検索に入れた語を覚える"""

    def __init__(self):
        self.shots, self.filled = [], []
        self.mouse = SimpleNamespace(move=lambda x, y: None)
        self.keyboard = SimpleNamespace(press=lambda key: None)

    def screenshot(self, path, clip=None):
        self.shots.append((path.rsplit("/", 1)[1], bool(clip)))

    def fill(self, selector, word):
        self.filled.append(word)

    def __getattr__(self, name):  # goto、evaluate、wait_for_timeout、set_viewport_size
        return lambda *a, **k: None


@pytest.fixture
def browser(monkeypatch):
    """playwright.sync_api の偽物を入れる。chrome=False なら、Google Chrome の起動に失敗する"""

    def make(chrome=True):
        page = FakePage()

        def launch(channel=None, args=None):
            if channel and not chrome:
                raise RuntimeError("Chrome がない")
            context = SimpleNamespace(add_init_script=lambda js: None, new_page=lambda: page)
            return SimpleNamespace(new_context=lambda **k: context, close=lambda: None)

        class Playwright:
            def __enter__(self):
                return SimpleNamespace(chromium=SimpleNamespace(launch=launch))

            def __exit__(self, *a):
                return False

        monkeypatch.setitem(
            sys.modules, "playwright.sync_api", SimpleNamespace(sync_playwright=Playwright)
        )
        return page

    return make


class TestFeatures:
    @pytest.fixture
    def target(self):
        from sciolib.howto import features

        return features

    def test_collects_features_of_page(self, target):
        # arrange
        cfg = {"header": ["rate"]}

        # act
        actual = [
            target(cfg, [{"book": [1], "source": []}, {"book": [], "source": [1]}]),
            target(cfg, [{"book": [], "source": []}]),
        ]

        # assert
        assert actual == [{"rate", "book", "source"}, {"rate"}]


class TestManuscript:
    @pytest.fixture
    def target(self):
        from sciolib.howto import manuscript

        return manuscript

    def summary(self, d):
        return {
            "sections": [
                (s["title"], [(t["title"], len(t["slides"])) for t in s["topics"]])
                for s in d["sections"]
            ],
            "page_html": "page_html" in d,
            "needs": "needs" in yaml.safe_dump(d),
            "title": "試験の教材" in yaml.safe_dump(d, allow_unicode=True),
        }

    def test_keeps_slides_of_existing_features(self, target):
        # act
        actual = target(SimpleNamespace(title="試験の教材"), {"rate", "search", "source", "export"})

        # assert
        assert self.summary(actual) == {
            "sections": [
                ("見る、探す", [("目次と視聴の印", 1), ("再生速度", 1), ("検索と原典", 2)]),
                ("書いて、AIと深掘りする", [("感想を書く", 1), ("感想DL", 2)]),
            ],
            "page_html": True,
            "needs": False,
            "title": True,
        }

    def test_drops_slides_of_missing_features(self, target):
        # act
        actual = target(SimpleNamespace(title="試験の教材"), set())

        # assert
        assert self.summary(actual) == {
            "sections": [
                ("動画を見る", [("目次と視聴の印", 1)]),
                ("感想を残す", [("感想を書く", 1)]),
            ],
            "page_html": False,
            "needs": False,
            "title": True,
        }


class TestCapture:
    @pytest.fixture
    def target(self):
        from sciolib.howto import capture

        return capture

    @pytest.fixture
    def course(self, tmp_path, monkeypatch):
        """page.make が、3 章のページの写しを作ったことにする"""

        def make(header, said):
            from sciolib import page

            c = SimpleNamespace(work=tmp_path / "work", out=tmp_path)
            data = {
                "key": "k",
                "header": header,
                "chapters": [
                    {"id": f"ch{n:02d}", "video": [{"s": said}] if n == 2 else []}
                    for n in (1, 2, 3)
                ],
            }

            def fake(c, draft, to):
                to.write_text("<html>", encoding="utf-8")
                return to, data

            monkeypatch.setattr(page, "make", fake)
            return c

        return make

    def test_shoots_every_feature_with_chrome(self, target, course, browser, capsys):
        # arrange
        c, page = course(["rate", "search"], "この章の目的は"), browser()

        # act
        target(c, {"id": "ch02", "title": "第2章 進め方"})

        # assert
        assert (
            page.shots,
            page.filled,
            capsys.readouterr().out,
            (c.out / ".howto.html").exists(),
        ) == (
            [
                ("top.png", False),
                ("toc.png", True),
                ("header.png", True),
                ("search.png", True),
                ("source.png", True),
                ("note.png", True),
            ],
            ["目的", ""],
            f"画面を撮った: {c.work / 'howto'}(検索の例: 「目的」)\n",
            False,
        )

    def test_shoots_without_chrome_and_optional_features(self, target, course, browser, capsys):
        # arrange
        c, page = course([], "話"), browser(chrome=False)

        # act
        target(c, {"id": "ch02", "title": "第2章 進め方"})

        # assert
        assert (page.shots, capsys.readouterr().out) == (
            [("top.png", False), ("toc.png", True), ("source.png", True), ("note.png", True)],
            (
                "注意: Google Chrome がないので、画面の中の動画が黒く写ることがある\n"
                f"画面を撮った: {c.work / 'howto'}(検索の例: 「第2章 」)\n"
            ),
        )


class TestMake:
    @pytest.fixture
    def target(self):
        from sciolib.howto import make

        return make

    @pytest.fixture
    def course(self, tmp_path, monkeypatch):
        """章の種類と、動画があるかどうかを渡して教材を作る。capture が写した章は shot に入る"""

        def make(*chapters):
            from sciolib import howto, page

            c = SimpleNamespace(
                title="試験",
                src=tmp_path,
                shot=[],
                chapters=[{"n": n, "kind": kind, "file": file} for n, kind, file in chapters],
            )
            monkeypatch.setattr(page, "config", lambda c: {"header": []})
            monkeypatch.setattr(
                page,
                "chapter",
                lambda c, cfg, d, share, videos: {
                    "id": f"ch{d['n']:02d}",
                    "file": d["file"],
                    "book": [],
                    "source": [],
                },
            )
            monkeypatch.setattr(howto, "capture", lambda c, target: c.shot.append(target["id"]))
            return c

        return make

    def test_writes_manuscript(self, target, course, capsys):
        # arrange
        c = course((90, "howto", "a.mp4"), (1, "chapter", None), (2, "column", "b.mp4"))

        # act
        target(c)

        # assert
        f = c.src / "ch90.yaml"
        assert (c.shot, capsys.readouterr().out, f.read_text(encoding="utf-8")[:11]) == (
            ["ch02"],
            f"作成: {f}\n",
            "# 使い方の動画の原稿",
        )

    def test_keeps_manuscript_when_only_shooting(self, target, course, capsys):
        # arrange
        c = course((90, "howto", None), (1, "chapter", "a.mp4"))

        # act
        target(c, shots_only=True)

        # assert
        f = c.src / "ch90.yaml"
        assert (c.shot, capsys.readouterr().out, f.exists()) == (
            ["ch01"],
            f"原稿はそのまま: {f}\n",
            False,
        )

    @pytest.mark.parametrize(
        ("chapters", "message"),
        [
            ([(1, "chapter", "a.mp4")], "使い方の章を足す"),
            ([(90, "howto", "a.mp4"), (1, "chapter", None)], "画面に写す動画がまだない"),
        ],
    )
    def test_stops_without_howto_chapter_or_video(self, target, course, chapters, message):
        # arrange
        c = course(*chapters)

        # act
        with pytest.raises(SystemExit) as e:
            target(c)

        # assert
        assert message in str(e.value)
