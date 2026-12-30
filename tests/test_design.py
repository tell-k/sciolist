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

    def test_adds_fonts_of_theme(self, target):
        # act
        actual, _ = target({}, ["  A.ttf: [a, A, 700]"])

        # assert
        assert actual["FONTS"].splitlines()[-1] == "  A.ttf: [a, A, 700]"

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


class TestFill:
    @pytest.fixture
    def target(self):
        from sciolib.design import fill

        return fill

    def test_replaces_names_with_values(self, target):
        # act
        actual = target("a { color:{{ink}}; border-radius:{{r1}}px; }", {"ink": "#000000", "r1": 4})

        # assert
        assert actual == "a { color:#000000; border-radius:4px; }"

    def test_stops_on_unknown_name(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target("a { color:{{pink}}; }", {"ink": "#000000", "accent": "#111111"})

        # assert
        assert str(e.value) == "誤り: テーマに知らない値 {{pink}} がある(使える値: accent, ink)"


class TestThemeFonts:
    @pytest.fixture
    def target(self):
        from sciolib.design import theme_fonts

        return theme_fonts

    def test_returns_lines_for_style_yaml(self, target):
        # arrange
        css = '/* fonts:\n  "N[wght].ttf": [n, N Serif, 700, "N[wght].ttf"]\n*/\nh1 {}'

        # act
        actual = target(css)

        # assert
        assert actual == ['  "N[wght].ttf": ["n", "N Serif", 700, "N[wght].ttf"]']

    @pytest.mark.parametrize(
        "css",
        [
            "h1 {}",
            "/* ただのコメント */ h1 {}",
            "/* a: b: c */ h1 {}",
            "/**/ h1 {}",
            "/* 試作: 書籍に寄せた見た目 */ h1 {}",
        ],
    )
    def test_returns_nothing_without_fonts(self, target, css):
        # act
        actual = target(css)

        # assert
        assert actual == []

    @pytest.mark.parametrize(
        "fonts",
        [
            "[a, b]",
            "{A.ttf: [a, A]}",
            "{A.ttf: a}",
            "{../A.ttf: [a, A, 700]}",
            "{A.ttf: [a, A, 700, ../B.ttf]}",
            "{A.ttf: [../a, A, 700]}",
            "{A.ttf: [1, A, 700]}",
            '{A.ttf: [a, "A\\"}", 700]}',
            "{A.ttf: [a, 1, 700]}",
            "{A.ttf: [a, A, bold]}",
            "{A.ttf: [a, A, 7000]}",
            "{1: [a, A, 700]}",
        ],
    )
    def test_stops_on_bad_shape(self, target, fonts):
        # act
        with pytest.raises(SystemExit) as e:
            target(f"/* fonts: {fonts} */")

        # assert
        assert str(e.value).startswith("誤り: テーマの fonts は {ファイル名: [")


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
                    "theme.css",
                ]
            ),
            "filled": True,
            "warned": True,
        }

    def test_writes_theme_with_values_and_fonts(self, target, course):
        # arrange
        c = course({})
        (c.root / "themes").mkdir()
        (c.root / "themes/a.css").write_text(
            "/* fonts:\n  A-Bold.ttf: [a, A Serif, 700]\n*/\nh1 { color:{{accent}}; }\n",
            encoding="utf-8",
        )

        # act
        target(c, {"theme": "themes/a.css", "accent": "#112233"})

        # assert
        d = c.root / "styles/sciolist"
        assert (
            (d / "theme.css").read_text("utf-8").splitlines()[-1],
            '  "A-Bold.ttf": ["a", "A Serif", 700]' in (d / "style.yaml").read_text("utf-8"),
        ) == ("h1 { color:#112233; }", True)

    def test_stops_when_theme_is_missing(self, target, course):
        # arrange
        c = course({})

        # act
        with pytest.raises(SystemExit) as e:
            target(c, {"theme": "themes/none.css"})

        # assert
        assert (
            str(e.value) == f"誤り: design の theme のファイルがない: {c.root / 'themes/none.css'}"
        )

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

        from sciolib import design

        def make(dd, html=None, style="sciolist", found=(), box=None):
            c = course({"main": {"type": "pdf", "path": "sources/a.pdf"}})
            (c.work / "preview").mkdir(parents=True)
            seen = []

            class Page:
                def goto(self, url):
                    seen.append(url.split("/")[-1])

                def screenshot(self, path, **kw):
                    Image.new("RGB", (8, 8), "#123456").save(path)

                def evaluate(self, js, *a):
                    if js == design.CHECK:
                        return list(found)
                    if js == design.BOX:
                        return box or {**design.BOXES, "solid": False}
                    return None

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
            monkeypatch.setattr(
                "sciolib.design.style", lambda c, cfg, where: ({"style": style}, [])
            )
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

    def test_stops_on_problems_after_saving_sheet(self, target, stage):
        # arrange
        slides = [{}]
        box = {"hole": [0, 0, 10, 10], "cap": [44, 886, 1832, 172], "solid": True}
        c, _seen = stage(
            {"sections": [{"topics": [{"slides": slides}]}]}, found=["h1: 字が小さすぎる"], box=box
        )

        # act
        with pytest.raises(SystemExit) as e:
            target(c, "d", {})

        # assert
        out = c.work / "preview/d.png"
        assert (str(e.value).splitlines(), out.exists()) == (
            [
                f"誤り: 見本に直すところがある({out}):",
                "- thumb: h1: 字が小さすぎる",
                "- opening: h1: 字が小さすぎる",
                "- chapter: h1: 字が小さすぎる",
                "- スライド 1-1-1: h1: 字が小さすぎる",
                "- 枠: h1: 字が小さすぎる",
                (
                    "- 枠: #hole を動かしている([44, 104, 1344, 756] → [0, 0, 10, 10])。"
                    "動画や字幕とずれるので、位置と大きさは変えない"
                ),
                (
                    "- 枠: スライドの窓(html、body、#hole)に地の色を塗っている。"
                    "スライドが隠れるので、透明のままにする"
                ),
                "- outro: h1: 字が小さすぎる",
            ],
            True,
        )

    def test_does_not_check_other_styles(self, target, stage):
        # arrange
        slides = [{}]
        c, _seen = stage(
            {"sections": [{"topics": [{"slides": slides}]}]}, style="cozy", found=["h1: 小さい"]
        )

        # act
        actual = target(c, "e", {})

        # assert
        assert actual.name == "e.png"
