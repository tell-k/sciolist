# 章の原稿(`src/chNN.yaml`)の書き方

1 章 1 ファイル。題名と資料の範囲は `course.yaml` の `chapters` に書いてあるので、ここには書かない。

## 素材

- 本文: `work/sources/<名前>/unit_NNN.txt`(NNN は `ingest` の一覧の番号)。`from`〜`to` を全部読む。
- 図: `work/sources/<名前>/fig_*.png` を見る。中身を推測で書かない。
- 文字にならなかったページ: `sciolist.py shot <教材> <名前> <番号>` で画像を見る。

## 内容の決まり

1. **資料で確認できることだけを、資料の内容として書く。** 数値、規格の番号、固有名詞、項目の数は本文と一致させる。本文にない事例や主張を足さない。
2. **本文を写さない。** 自分の言葉で要約する。
3. **解説側の補足は `apply: true` のスライドに分ける。** 札の文言は `course.yaml` の `apply.label` から入る。中身は `apply.context` に沿って書く。実在しない事例や、特定の会社の事情を作らない。1 セクションに 1 枚が目安。`mode: none` なら書かない。
4. 範囲の全部の節に触れる。軽重はつけてよい。
5. ナレーションは、スライドの読み上げにしない。スライドは要点、ナレーションはその説明。
6. 資料の図は、対応するスライドにそのまま載せる。字が細かすぎるときは一部を拡大する。表は `table` で作り直すか、範囲を切り抜いて載せる。

## 文体

- 「です・ます」の話し言葉。1 文を短く。耳で聞いて分かる語順にする。記号や括弧に頼らない。
- 見る人に課す言い方(「〜しましょう」「必ず押さえてください」)を続けない。
- 中身のない前置きと締め(「いかがでしたか」「非常に重要です」「〜が鍵となります」)、「重要」の連発、比喩、擬人化を避ける。
- 誰の主張かが分かるように言う(「ガイドブックは〜としています」)。毎文でなくてよい。
- 英字の略語や、数え方(3つ、5点)は、読みを `yomi` に書く。全部の章で使う語は `digesta.md` の用語集に書く。

## 形

```yaml
summary: >-                 # 3〜4 文の要約
opening: >-                 # オープニング。2〜3 文
sections:                   # 1〜3 個
  - title: …                # 18 字まで
    short: …                # 9 字まで(右上の進み具合)
    sub: ガイドブック 1.2〜1.3
    color: blue             # blue teal orange coral green magenta sky navy yellow。purple はクイズ
    deco: [chat, target]    # 飾りの絵 2〜3 個
    say: …                  # 扉のナレーション。1〜2 文
    topics:                 # 2〜3 個
      - title: …            # 12 字まで
        icons: [flag]
        slides:             # 1〜3 枚
          - heading: 見出し<mark>強調</mark>    # 24 字まで。言いたいことを言い切る
            points: [箇条, 箇条]                # 4 個まで、1 個 34 字まで
            note: 下に出る注記(任意)
            say: >-                             # 2〜4 文、190 字まで
          - layout: flow                        # 手順や流れ。dir: v で縦並び
            heading: …
            steps: [{t: 題, d: 説明}, {t: 題, d: 説明}]   # 2〜5 個
            say: >-
          - layout: table                       # 比較。列 2〜3、行 2〜5
            heading: …
            cols: [列, 列]
            rows: [[セル, セル], [セル, セル]]
            say: >-
          - apply: true                         # 読み手の仕事への置き換え
            heading: …
            points: […]
            say: >-
recap:                      # おさらい
  say: >-
  items:                    # ちょうど 3 個
    - {icon: list, text: …<mark>…</mark>…, sub: 補足}    # text は 22 字まで
quiz:                       # 3 問が目安。kind: howto と next では省く
  - q: 問題文(60 字まで)
    choices: [選択肢, 選択肢, 選択肢]   # 34 字まで
    answer: 2               # 1 から数える。正解の位置をばらす
    why: 画面に出す短い解説(70 字まで)
    say_a: 解説のナレーション(任意)
outro_say: >-               # 締めの一言。その章の内容に触れた感想。決まり文句で済ませない
outro_bye: '…<br><mark>…</mark>'   # 締めのカードの文。2 行まで
page_html: |                # 任意。視聴ページの動画の下に出す HTML(リンク集、写して使う文。<pre> にはコピーのボタンが付く)
yomi:
  3つ: みっつ
```

絵の名前: calendar check bulb target chart trend people person clock flag warning question note rocket doc gear cloud server laptop phone mail chat search money home wrench shield arrow cycle thermo pin mic list numbered

YAML の注意: 「: 」や「 #」を含む文は `'…'` で囲む。長い文は `>-`。

### 図

スライドに `figs` を書くと、そのスライドの上に重ねて出る。`from` と `to` は、スライドの長さに対する割合(省くと最初から最後まで)。箇条書きを先に見せたいときは `from: 0.3` のようにする。

```yaml
figs:
  - {n: 3, from: 0.3}                                         # 資料の図 3
  - {n: 3, crop: [0.4, 0, 1, 0.5]}                            # 図 3 の一部を拡大([左, 上, 右, 下] を 0〜1 で)
  - {page: 14, box: [0.08, 0.4, 0.92, 0.8], title: 基本方針}  # PDF のページの一部(画像になっていない図や表)
  - {img: work/my.png, title: …, credit: …}                   # 用意した画像
  - {source: other, n: 1}                                     # 別の資料の図
```

`box` は `shot` の画像を見て決め、`preview` か完成した動画で、切れていないかを確かめる。

## 分量

- スライド 14〜18 枚、うち `flow` と `table` が 3〜6 枚。ナレーション 2,300〜2,900 字で 7〜9 分になる。
- 短い章は短いままでよい。10 分は目安で、少し超えてもよい。

## クイズ

- 動画と資料の内容から、答えが 1 つに決まる問題にする。
- 1 問は、用語の暗記でなく、場面に当てはめる問題にする。
- 誤答は、ふざけたものにも、どれも正しく見える引っかけにもしない。
- 問題文と選択肢は読み上げられる。耳で聞いて分かる長さにする。

## 確かめる

`sciolist.py check <教材> <番号>` で、誤りと注意がなくなるまで直す。そのあと、数値・固有名詞・項目の数を本文と 1 つずつ突き合わせる。
