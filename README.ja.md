# sciolist

[English](README.md) | 日本語

資料(PDF・PowerPoint・Word・Markdown・テキスト・Web ページ)から、章ごとのナレーション付き解説動画と、見ながら検索したり感想を書いたりできる視聴ページを作る [Agent Skill](https://agentskills.io/)。名前は「知ったかぶり」を意味する英語。動画を見ただけで分かった気にならないように、どこからでも原典に戻れる作りにしている。

- **解説動画**: 1 章 5〜10 分。資料の先頭のページ、要点のスライド、資料の図、おさらい、3 秒のカウントダウン付きクイズ
- **使い方と「次に読むもの」の動画**: 最初と最後に付ける。要らなければ `course.yaml` の `extras` で外せる
- **視聴ページ**: 目次と視聴の印、動画、感想、文字起こしと原典の本文、全体検索、原典の該当箇所へのリンク、感想の Markdown でのダウンロード。1 枚の HTML で、サーバーは要らない

## 作る前に確かめること

資料と見る人によって正解が変わることは、決め打ちにせず、作る前に尋ねる。了承がそろうまで、音声の合成とビルドには進まない。どれも、あとから変えられる。

| | 確かめること | あとから変えると |
|---|---|---|
| 題材 | 資料の話を、見る人のどんな仕事に置き換えて説明するか(置き換えなしも選べる) | そのスライドだけ作り直す |
| 章立て | 何本に、どう分けるか | 並べ替えは作り直しなし |
| デザイン | 見本の画像を見て、色・書体・雰囲気を決める | 音声はそのまま、映像だけ作り直す |
| ページの構成 | 下書きのページを見て、項目と並びを決める | 動画はそのまま |

## 必要なもの

- Agent Skills に対応したエージェント([Claude Code](https://code.claude.com/) で確認)
- macOS か Linux
- [uv](https://docs.astral.sh/uv/)、ffmpeg
- [digesta](https://github.com/tell-k/digesta) 0.20.0 以降(動画のビルドに使う)
- Gemini の API キー(ナレーションと BGM。digesta の設定をそのまま使う)。使わないときは macOS の音声で、BGM なしになる(Linux では必須)
- LibreOffice(PowerPoint や Word を渡すときだけ)
- Google Chrome(使い方の動画に載せる画面の撮影に使う。なくても動く)

## 入れかた

```
/plugin marketplace add tell-k/agent-skills
/plugin install digesta@tell-k
/plugin install sciolist@tell-k
```

ほかのエージェントでは:

```
npx skills add tell-k/digesta
npx skills add tell-k/sciolist
```

## 使いかた

```
/sciolist:sciolist my-course handbook.pdf https://example.com/guide
```

資料は、1 つでも、いくつでも、フォルダごとでもよい。「このハンドブックを解説動画にして」のように頼んでもよい。

## 外部への送信と費用

- ナレーションの原稿と BGM の指示が、Google の Gemini API に送られる。教材ごとに、最初に確かめる。資料そのものは送らない。
- 音声合成は、数枚ずつまとめて 1 本 3〜5 回ほど。ビルドの前に回数を数え、上限を超えそうになると止まる。

## 資料の権利

動画には資料の図とページの画像が、視聴ページには本文が入る。自分の学習用と、人に渡すときとで、許される範囲は違う。資料の利用条件を確かめてから使う。`page --share` で、本文を抜いた視聴ページを作れる。

## いまの制限

- 読める資料は PDF と Web ページだけ([#9](https://github.com/tell-k/sciolist/issues/9))
- 日本語の教材だけ。手引き、画面の文言、読みの処理が日本語向けになっている(資料は英語でもよい)
- ログインが要る Web ページは読めない

## ライセンス

MIT
