import pytest

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def doc(tmp_path):
    """資料のフォルダに a.png があり、その外に out.png がある Markdown の場所"""
    d = tmp_path / "sources"
    d.mkdir()
    (d / "a.png").write_bytes(PNG)
    (tmp_path / "out.png").write_bytes(PNG)
    return d / "doc.md"


class TestRead:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import read

        return read

    def test_reads_each_encoding(self, target, tmp_path):
        # arrange
        files = []
        for i, raw in enumerate(
            ["\ufeffあ\r\nい\rう".encode(), "あ".encode("utf-16"), "あ".encode("cp932")]
        ):
            files.append(tmp_path / f"{i}.txt")
            files[-1].write_bytes(raw)

        # act
        actual = [target(f) for f in files]

        # assert
        assert actual == ["あ\nい\nう", "あ", "あ"]

    @pytest.mark.parametrize("raw", [b"\x81", b"\xff\xfe\x00"])
    def test_stops_on_unknown_encoding(self, target, tmp_path, raw):
        # arrange
        f = tmp_path / "a.txt"
        f.write_bytes(raw)

        # act
        with pytest.raises(SystemExit) as e:
            target(f)

        # assert
        assert "文字コードが分からない" in str(e.value)


class TestLocalImage:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import local_image

        return local_image

    def test_returns_only_image_in_same_folder(self, target, doc):
        # act
        actual = [
            target(doc, src)
            for src in ("a.png?x=1#top", "", "https://example.com/a.png", "../out.png", "no.png")
        ]

        # assert
        assert actual == [(doc.parent / "a.png").resolve(), None, None, None, None]


class TestParse:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import parse

        return parse

    def test_drops_frontmatter(self, target):
        # act
        actual = [t.content for t in target("---\ntitle: x\n---\n本文") if t.type == "inline"]

        # assert
        assert actual == ["本文"]


class TestImages:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import images

        return images

    def test_lists_local_images_of_markdown(self, target, doc):
        # arrange
        doc.write_text("![a](a.png) ![a](a.png) ![b](https://example.com/b.png)", encoding="utf-8")
        txt = doc.with_suffix(".txt")
        txt.write_text("![a](a.png)", encoding="utf-8")

        # act
        actual = [target(doc), target(txt)]

        # assert
        assert actual == [[(doc.parent / "a.png").resolve()], []]


class TestBare:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import bare

        return bare

    def test_keeps_only_text(self, target):
        # act
        actual = target("<!-- 注 --><script>x()</script><div>A &amp; <b>B</b></div>")

        # assert
        assert actual == "A &amp;  B"


class TestMarkdown:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import markdown

        return markdown

    def test_renders_headings_text_and_images(self, target, doc):
        # arrange
        text = (
            "# 題\n\n<div>囲み</div>\n\n<!-- 注 -->\n\n"
            "行<br>次<span>字</span> ![絵](a.png) ![図](no.png) ![](x.png)\n"
        )

        # act
        actual = target(doc, text)

        # assert
        assert actual == (
            (
                '<h1 id="s1">題</h1>\n<p>囲み</p>\n'
                '<p>行<br>次字 <img src="data:image/png;base64,iVBORw0KGgo=" alt="絵" /> (画像: 図) </p>\n'
            ),
            1,
            [
                "入れられなかった画像が 2 個ある(同じフォルダの中のファイルだけを使う): no.png、x.png"
            ],
        )

    def test_returns_no_warning_without_lost_image(self, target, doc):
        # act
        actual = target(doc, "本文")

        # assert
        assert actual == ("<p>本文</p>\n", 0, [])


class TestPlain:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import plain

        return plain

    def test_splits_by_heading_lines(self, target):
        # arrange
        long = "折り返しで切れた長い行は、次の行とつないで一つの段落にするので、ここで"
        text = (
            f"前書き\n\n第1章 はじめに\n\n1. 箇条書き\nabc\ndef\n{long}\n終わる。\n\n■ まとめ\n本文"
        )

        # act
        actual = target(text)

        # assert
        assert actual == (
            (
                "<p>前書き</p>\n"
                '<h2 id="s2">第1章 はじめに</h2>\n<p>1. 箇条書き</p>\n<p>abc</p>\n<p>def</p>\n'
                f"<p>{long}終わる。</p>\n"
                '<h2 id="s3">■ まとめ</h2>\n<p>本文</p>\n'
            ),
            [],
        )

    def test_splits_by_length_without_headings(self, target):
        # arrange
        first, long, last = "い" * 25 + "。", "あ" * 1500 + "。", "短い文。"

        # act
        actual = target(f"{first}\n\n{long}\n\n{last}\n")

        # assert
        assert actual == (
            (
                f'<h2 id="s1">{"い" * 24}…</h2>\n<p>{first}</p>\n<p>{long}</p>\n'
                f'<h2 id="s2">{last}</h2>\n<p>{last}</p>\n'
            ),
            [
                "見出しが見つからないので、およそ 1500 字ごとに区切った。話の切れ目に合わないときは、写したファイルに「## 見出し」を足して .md にする"
            ],
        )


class TestMake:
    @pytest.fixture
    def target(self):
        from sciolib.textdoc import make

        return make

    @pytest.mark.parametrize(
        ("name", "text", "body", "warns"),
        [
            ("a.md", "# 題\n\n本文", '<h1 id="s1">題</h1>\n<p>本文</p>\n', 0),
            ("a.md", "本文", '<h2 id="s1">本文</h2>\n<p>本文</p>\n', 1),
            ("a.txt", "# 題", '<h2 id="s1"># 題</h2>\n<p># 題</p>\n', 1),
        ],
    )
    def test_writes_html(self, target, tmp_path, name, text, body, warns):
        # arrange
        (tmp_path / name).write_text(text, encoding="utf-8")
        dst = tmp_path / "doc.html"

        # act
        actual = target(tmp_path / name, "<題>", dst)

        # assert
        html = dst.read_text(encoding="utf-8")
        assert (len(actual), "<title>&lt;題&gt;</title>" in html, html.split("<main>\n")[1]) == (
            warns,
            True,
            f"{body}</main></html>\n",
        )

    def test_stops_on_empty_file(self, target, tmp_path):
        # arrange
        (tmp_path / "a.txt").write_text(" \n", encoding="utf-8")

        # act
        with pytest.raises(SystemExit) as e:
            target(tmp_path / "a.txt", "題", tmp_path / "doc.html")

        # assert
        assert "中身がない" in str(e.value)
