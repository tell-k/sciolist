"""Markdown とテキストを、1 枚の HTML にする(ingest が、Web ページと同じように読む)"""

import base64
import itertools
import mimetypes
import re
from html import escape, unescape
from pathlib import Path
from urllib.parse import unquote

from .common import die

MD = (".md", ".markdown")
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# 見出しらしい行。前が空行のときだけ使う。番号で始まる行は、箇条書きと区別するため、次も空行のときだけ
HEAD = re.compile(
    r"^(第 ?[0-9０-９一二三四五六七八九十]+ ?[章部節編回]|[0-9０-９]+([.．][0-9０-９]+)*[.．]?[ 　]+\S|[■◆●【])"
)
CSS = """body{max-width:860px;margin:40px auto;padding:0 24px;font:17px/1.9 "Hiragino Sans","Noto Sans CJK JP","Yu Gothic",sans-serif;color:#222}
h1,h2,h3{line-height:1.5;margin:1.6em 0 .6em}h1{font-size:1.7em}h2{font-size:1.35em;border-bottom:1px solid #ccc}img{max-width:100%}
table{border-collapse:collapse}th,td{border:1px solid #bbb;padding:6px 12px}pre{background:#f5f5f5;padding:14px;overflow:auto}blockquote{border-left:4px solid #ccc;margin-left:0;padding-left:16px}"""


def read(path):
    raw = path.read_bytes()
    for enc in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            pass
    die(f"文字コードが分からない(UTF-8 にして渡す): {path}")


def local_image(doc, src):
    """文中の画像のうち、資料と同じフォルダの中にあるもの"""
    if not src or re.match(r"[a-z][a-z0-9+.-]*:|/|#", src, re.IGNORECASE):
        return None
    f = (doc.parent / unquote(src.split("?")[0].split("#")[0])).resolve()
    return (
        f
        if f.is_relative_to(doc.parent.resolve()) and f.suffix.lower() in IMAGES and f.is_file()
        else None
    )


def parser():
    from markdown_it import MarkdownIt

    return MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])


def parse(text):
    return parser().parse(re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL))


def images(doc):
    """Markdown が使っている、同じフォルダの中の画像"""
    if doc.suffix.lower() not in MD:
        return []
    found = (
        local_image(doc, str(x.attrGet("src") or ""))
        for t in parse(read(doc))
        for x in t.children or []
        if x.type == "image"
    )
    return list(dict.fromkeys(filter(None, found)))


def bare(s):
    """HTML のタグを外して、中の文字だけにする"""
    s = re.sub(r"<!--.*?-->|<(script|style)\b.*?</\1\s*>", "", s, flags=re.DOTALL | re.IGNORECASE)
    return escape(unescape(re.sub(r"<[^>]*>", " ", s)).strip())


def markdown(doc, text):
    """(HTML, 見出しの数, 注意)。書かれている HTML のタグは使わず、中の文字だけを残す"""
    tokens, n, lost = parse(text), 0, []
    for t in tokens:
        if t.type == "heading_open":
            n += 1
            t.attrSet("id", f"s{n}")
        elif t.type == "html_block":
            body = bare(t.content)
            t.content = f"<p>{body}</p>\n" if body else ""
        for x in t.children or []:
            if x.type == "html_inline":
                x.content = "<br>" if re.match(r"<br\b", x.content, re.IGNORECASE) else ""
            elif x.type == "image":
                src = str(x.attrGet("src") or "")
                if f := local_image(doc, src):
                    x.attrSet(
                        "src",
                        f"data:{mimetypes.guess_type(f.name)[0]};base64,{base64.b64encode(f.read_bytes()).decode()}",
                    )
                else:
                    lost.append(src)
                    x.type, x.content = (
                        "text",
                        f"(画像: {x.content})" if x.content else "",
                    )
    warns = []
    if lost:
        warns.append(
            f"入れられなかった画像が {len(lost)} 個ある(同じフォルダの中のファイルだけを使う): "
            + "、".join(x[:60] for x in lost[:5])
        )
    md = parser()
    return md.renderer.render(tokens, md.options, {}), n, warns


def plain(text):
    """見出しの印がない文書。(HTML, 注意)"""
    secs, cur, blank, buf = [], ["", []], True, ""  # cur は [見出し, 段落の一覧]
    lines = [*(x.strip() for x in text.split("\n")), "", ""]
    for line, after in itertools.pairwise(lines):
        if (
            line
            and blank
            and len(line) <= 40
            and line[-1] not in "。、"
            and HEAD.match(line)
            and not (after and line[0].isdigit())
        ):
            secs.append(cur)
            cur = [line, []]
            continue
        if line:
            buf += (" " if buf and buf[-1].isascii() and line[0].isascii() else "") + line
        # 長い行が文の途中で終わっていたら、折り返しとみなして次の行とつなぐ
        if buf and (not line or len(line) < 30 or line[-1] in "。.!?！？」）)"):
            cur[1].append(buf)
            buf = ""
        blank = not line
    secs = [s for s in [*secs, cur] if s[0] or s[1]]
    warns = []
    if sum(bool(s[0]) for s in secs) < 2:
        ps, secs = [p for h, body in secs for p in [h, *body] if p], []
        for p in ps:
            if not secs or sum(map(len, secs[-1][1])) >= 1500:
                secs.append([p[:24] + ("…" if len(p) > 24 else ""), []])
            secs[-1][1].append(p)
        warns = [
            "見出しが見つからないので、およそ 1500 字ごとに区切った。話の切れ目に合わないときは、写したファイルに「## 見出し」を足して .md にする"
        ]
    out = ""
    for i, (h, ps) in enumerate(secs, 1):
        out += (f'<h2 id="s{i}">{escape(h)}</h2>\n' if h else "") + "".join(
            f"<p>{escape(p)}</p>\n" for p in ps
        )
    return out, warns


def make(doc, title, dst):
    """doc を dst の HTML にして、注意を返す"""
    text = read(doc)
    if not text.strip():
        die(f"中身がない: {doc}")
    body, n, warns = markdown(doc, text) if doc.suffix.lower() in MD else ("", 0, [])
    if not n:
        body, more = plain(text)
        warns += more
    Path(dst).write_text(
        f'<!doctype html>\n<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title>\n'
        f"<style>{CSS}</style>\n<main>\n{body}</main></html>\n",
        encoding="utf-8",
    )
    return warns
