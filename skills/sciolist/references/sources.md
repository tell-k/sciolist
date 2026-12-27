# 資料を受け取る

## 渡し方

1 つでも、いくつでも、フォルダごとでもよい。種類が混ざってもよい。

```bash
sciolist.py add <教材> guide.pdf 研修.pptx https://example.com/article
sciolist.py add <教材> ~/資料フォルダ
```

`add` は、種類を見分けて `sources/` に写し、`course.yaml` の `sources` に書く内容を出す。**元のファイルは動かさない。`course.yaml` は書き換えない**ので、出た内容を写して、`title`、`cite`、`terms` を埋める。

- 文書は、1 つのファイルが 1 つの資料になる。
- フォルダを渡されたら、`add` の結果(資料の数、飛ばしたもの)をユーザーに見せてから進む。関係のないファイルが混ざっていることがある。
- 資料が複数あるときの章立ては `planning.md`。資料の順ではなく、理解する順に並べる。

## 種類

| `type` | 渡せるもの | 番号の数え方 | 原典へのリンク |
|---|---|---|---|
| `pdf` | PDF | ページ | PDF のページ |
| `web` | Web ページの URL | 見出し | ページの見出し |
| `office` | pptx、ppt、odp、docx、doc、odt、rtf | スライド、またはページ | PDF に変えたもののページ |
| `text` | Markdown(md)、テキスト(txt) | 見出し | HTML に変えたものの見出し |

### `office`

- LibreOffice で PDF に変えて読む。なければ、入れるか、PDF に書き出してもらう。
- 変えるときに、書体や改ページが変わることがある。`shot` で何ページか見て、文字の重なりや欠けがあれば、PDF に書き出したものをもらう。
- docx のページは、Word で見たときのページと違うことがある。
- pptx の発表者ノートも読む。視聴ページの原典の本文にも入るので、見せてよいかをユーザーに確かめる。だめなら `embed_text: false` にする。非表示のスライドは読まない。
- 表計算(xlsx など)は読めない。見せたい範囲を PDF に書き出してもらう。

### `text`

- 見出しで区切る。区切りが細かすぎる、粗すぎるときは、`sources` に `split: 2`(`##` までで区切る)のように書く。
- txt は、「第1章」「1. 」「■」などで始まる短い行を見出しとみなす。見つからなければ、およそ 1500 字ごとに区切る。話の切れ目に合わないときは、`sources/` に写したファイルに `## 見出し` を足して `.md` にし、`path` も直す。もらった文章そのものは変えない。
- 文中の画像は、同じフォルダの中にあるものだけを図として使える。外の URL の画像は入らない。
- HTML のタグは使わず、中の文字だけを読む。

## Linux で動かすとき

Claude Code のクラウド環境など。LibreOffice と日本語の書体が要る。

```bash
apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk libreoffice-writer libreoffice-impress
```

- LibreOffice が要るのは `office` だけ。
- macOS の音声は使えないので、`external_api: deny` では声を作れない。
