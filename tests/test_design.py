import json
import sys
from types import SimpleNamespace

import pytest
from PIL import Image


class TestRgb:
    @pytest.fixture
    def target(self):
        from sciolib.design import rgb

        return rgb

    def test_returns_three_numbers(self, target):
        # act
        actual = target("#0a10ff")

        # assert
        assert actual == [10, 16, 255]

    def test_stops_on_bad_color(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target("red")

        # assert
        assert str(e.value) == "誤り: design の色は #rrggbb で書く(いまは 'red')"


class TestMix:
    @pytest.fixture
    def target(self):
        from sciolib.design import mix

        return mix

    def test_moves_color_toward_another(self, target):
        # act
        actual = [target("#000000", 0.5), target("#000000", 1, "#102030")]

        # assert
        assert actual == ["#808080", "#102030"]


class TestContrast:
    @pytest.fixture
    def target(self):
        from sciolib.design import contrast

        return contrast

    def test_returns_ratio_in_either_order(self, target):
        # act
        actual = [round(target("#000000", "#ffffff"), 1), round(target("#ffffff", "#000000"), 1)]

        # assert
        assert actual == [21.0, 21.0]


class TestTokens:
    @pytest.fixture
    def target(self):
        from sciolib.design import tokens

        return tokens

    def test_fills_colors_from_accent(self, target):
        # act
        t, warn = target({})

        # assert
        assert {
            "accent": t["accent"],
            "line": t["line"],
            "font": t["font"],
            "radius": [t["r1"], t["r2"]],
            "blue": json.loads(t["PAL"])["blue"]["hex"],
            "theme": json.loads(t["THEME"])["font"],
            "warn": warn,
        } == {
            "accent": "#2457a6",
            "line": "#c8d5e9",
            "font": "BIZ UDPGothic",
            "radius": [4, 6],
            "blue": "#2457a6",
            "theme": "BIZ UDPGothic",
            "warn": [],
        }

    def test_uses_given_values_and_warns_pale_colors(self, target):
        # arrange
        cfg = {
            "accent": "#ffff00",
            "line": "#111111",
            "font": "noto",
            "radius": 1,
            "palette": {"blue": "#0b4ea2", "green": "#ffff00", "sky": "#eeeeee"},
        }

        # act
        t, warn = target(cfg)

        # assert
        assert {
            "line": t["line"],
            "font": t["font"],
            "radius": [t["r1"], t["r2"]],
            "blue": json.loads(t["PAL"])["blue"]["hex"],
            "warn": [w.split(" は、")[0] for w in warn],
        } == {
            "line": "#111111",
            "font": "Noto Sans JP",
            "radius": [0, 1],
            "blue": "#0b4ea2",
            "warn": ["accent #ffff00", "sky #eeeeee"],
        }

    def test_stops_on_unknown_key(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target({"color": "#000000"})

        # assert
        assert str(e.value).startswith("誤り: design に知らない項目がある: color(")

    def test_stops_on_unknown_font(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target({"font": "mincho"})

        # assert
        assert str(e.value) == (
            "誤り: design の font は bizud / noto / zenmaru のどれか(いまは 'mincho')"
        )


class TestStyle:
    @pytest.fixture
    def target(self):
        from sciolib.design import style

        return style

    def test_writes_style_folder(self, target, course, capsys):
        # arrange
        c = course({})

        # act
        actual = target(c, {"accent": "#ffff00"})

        # assert
        assert {
            "returned": actual,
            "files": sorted(p.name for p in (c.root / "styles/sciolist").iterdir()),
            "filled": "{{" not in (c.root / "styles/sciolist/style.yaml").read_text("utf-8"),
            "warned": capsys.readouterr().out.startswith("注意: accent #ffff00 は、"),
        } == {
            "returned": ({"style": "sciolist", "styles_path": "styles"}, ["pict.js"]),
            "files": sorted(
                [
                    "cards.html",
                    "frame.html",
                    "grareco-base.html",
                    "pict.js",
                    "slide.html",
                    "style.yaml",
                ]
            ),
            "filled": True,
            "warned": True,
        }

    def test_writes_to_given_place_without_warning(self, target, course, capsys):
        # arrange
        c = course({})

        # act
        actual = target(c, where=c.work / "preview/a/styles/sciolist")

        # assert
        assert (actual[0]["styles_path"], capsys.readouterr().out) == ("work/preview/a/styles", "")

    def test_uses_named_style(self, target, course, monkeypatch, tmp_path):
        # arrange
        c = course({})
        d = c.root / "styles/hand"
        d.mkdir(parents=True)
        for name in ("style.yaml", "b.js", "rough.js"):
            (d / name).write_text("", encoding="utf-8")
        monkeypatch.setattr("sciolib.design.digesta_dir", lambda: tmp_path / "digesta")

        # act
        actual = target(c, {"style": "hand"})

        # assert
        assert actual == ({"style": "hand", "styles_path": "styles"}, ["rough.js", "b.js"])

    def test_stops_when_named_style_is_missing(self, target, course, monkeypatch, tmp_path):
        # arrange
        c = course({})
        monkeypatch.setattr("sciolib.design.digesta_dir", lambda: tmp_path / "digesta")

        # act
        with pytest.raises(SystemExit) as e:
            target(c, {"style": "hand"})

        # assert
        assert str(e.value).startswith("誤り: design の style 'hand' がない(探した場所: ")


class Cuts:
    """cuts.yaml の代わり。どの章・話題・スライドを引いても、同じスライドを返す"""

    def __init__(self, html):
        self.html = html

    def __getitem__(self, key):
        return self.html if key == "html" else self

    def get(self, key):
        return self.html


class TestPreview:
    @pytest.fixture
    def target(self):
        from sciolib.design import preview

        return preview

    @pytest.fixture
    def stage(self, course, monkeypatch, tmp_path):
        """ブラウザと digesta を偽物にする。make(dd, html) で、教材と、開いた URL の記録を返す"""

        def make(dd, html=None):
            c = course({"main": {"type": "pdf", "path": "sources/a.pdf"}})
            (c.work / "preview").mkdir(parents=True)
            seen = []

            class Page:
                def goto(self, url):
                    seen.append(url.split("/")[-1])

                def screenshot(self, path, **kw):
                    Image.new("RGB", (8, 8), "#123456").save(path)

                def __getattr__(self, name):
                    return lambda *a, **kw: None

            class Ep:
                def __init__(self, root):
                    self.work, self.digest, self.lib = root / "work", root / "digest", root / "lib"

            b = SimpleNamespace(close=lambda: seen.append("close"))
            p = SimpleNamespace(stop=lambda: seen.append("stop"))
            fakes = {
                "digestlib": SimpleNamespace(),
                "digestlib.browser": SimpleNamespace(
                    browser=lambda: (p, b, None), new_page=lambda b, *size: Page()
                ),
                "digestlib.common": SimpleNamespace(Ep=Ep),
                "digestlib.prepare": SimpleNamespace(sync_lib=lambda ep: None),
            }
            for name, mod in fakes.items():
                monkeypatch.setitem(sys.modules, name, mod)
            monkeypatch.setattr(sys, "path", list(sys.path))
            monkeypatch.setattr("sciolib.design.digesta_dir", lambda: tmp_path / "digesta")
            monkeypatch.setattr("sciolib.design.style", lambda c, cfg, where: ({}, []))
            monkeypatch.setattr("sciolib.design.read_yaml", lambda f: Cuts(html))
            monkeypatch.setattr("sciolib.design.text.prepare", lambda c, d: dd)

            def write(c, d, conf, js, root=None):
                root = root or c.root / "ch01"
                root.mkdir()
                return root

            monkeypatch.setattr("sciolib.design.text.write", write)
            return c, seen

        return make

    def test_draws_written_chapter(self, target, stage, monkeypatch):
        # arrange
        slides = [{}, {}, {"label": "置き換え"}, {"figs": [1]}, {"layout": "flow"}]
        slides += [{"layout": "table"}, {"layout": "compare"}]
        c, seen = stage({"sections": [{"topics": [{"slides": slides}]}]})
        c.chapters[0]["written"] = True
        monkeypatch.setattr("sciolib.design.text.check", lambda c, d: [[], [], 0, 0, True])

        # act
        actual = target(c, "a", {"accent": "#000000", "palette": {}})

        # assert
        assert {
            "out": actual == c.work / "preview/a.png",
            "size": Image.open(actual).size,
            "slides": sum(x.startswith("slide.html#") for x in seen),
            "leftover": sorted(p.name for p in (c.work / "preview").iterdir()),
            "kept": (c.root / "ch01").exists(),
            "closed": seen[-2:],
        } == {
            "out": True,
            "size": (1960, 44 + 4 * 370 + 10),
            "slides": 5,
            "leftover": ["a.png"],
            "kept": True,
            "closed": ["close", "stop"],
        }

    def test_draws_sample_with_names_of_first_chapter(self, target, stage, monkeypatch):
        # arrange
        dd = {"sections": [], "quiz": [{}], "recap": {"items": []}}
        c, seen = stage(dd, html="slides/q.html")
        (c.work / "sources/main").mkdir(parents=True)
        wrote = []
        write = sys.modules["sciolib.design"].text.write
        monkeypatch.setattr(
            "sciolib.design.text.write",
            lambda c, d, *a, **kw: wrote.append((d["title"], d["part"])) or write(c, d, *a, **kw),
        )

        # act
        actual = target(c, "b", None)

        # assert
        assert {
            "wrote": wrote,
            "slides": [x for x in seen if x.startswith("q.html#")],
            "recap": "cards.html#id=recap&ch=0&nd=8" in seen,
            "removed": not (c.root / ".preview").exists(),
            "out": actual.name,
        } == {
            "wrote": [("一章", "")],
            "slides": ["q.html#ch=1&topic=0&s=1&nd=6", "q.html#ch=1&topic=0&s=2&nd=6"],
            "recap": True,
            "removed": True,
            "out": "b.png",
        }

    def test_draws_fixed_sample_when_source_is_not_ingested(self, target, stage, monkeypatch):
        # arrange
        c, seen = stage({"sections": []})
        wrote = []
        write = sys.modules["sciolib.design"].text.write
        monkeypatch.setattr(
            "sciolib.design.text.write",
            lambda c, d, *a, **kw: wrote.append(d["title"]) or write(c, d, *a, **kw),
        )

        # act
        target(c, "c", {})

        # assert
        assert (wrote, len([x for x in seen if x.startswith("cards.html#")])) == (
            ["見本の章の題名"],
            5,
        )
