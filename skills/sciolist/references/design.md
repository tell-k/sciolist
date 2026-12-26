# スライドのデザイン

動画を作る前に見本を見せて、ユーザーに決めてもらう。決めたあとでも変えられる。

## 決めかた

1. 資料の見た目を調べる。PDF は表紙・見出し・表の色と書体、Web ページは発行元の配色。ロゴや商標は使わない。
2. 案を 2〜3 個作って見本を並べる。音声は作らないので、費用はかからない(1 案 10 秒ほど)。
   ```bash
   sciolist.py preview <教材> --name a --set accent=#156082
   sciolist.py preview <教材> --name b --set accent=#8a3ffc --set font=zenmaru --set radius=18
   ```
   `work/preview/<名前>.png` に、表紙・中扉・スライド・クイズ・おさらい・締めが 1 枚に並ぶ。`--set` は `course.yaml` を書き換えない。
   同じ教材の `preview` は 1 つずつ実行する(同じフォルダに書き出すため)。
3. 見本の画像をユーザーに見せ、どれがよいか、直したいところはどこかを尋ねる。
4. 決まった値を `course.yaml` の `design` に書き、`approved.design` に日付を入れる。

## `design` の項目

主色(`accent`)だけ書けば、残りは主色と文字の色から計算する。気に入らない色だけを個別に書く。

| 項目 | 意味 | 既定 |
|---|---|---|
| `accent` | 主色。題、罫、札 | `#2457a6` |
| `ink` | 文字の色 | `#1b2340` |
| `font` | `bizud`(BIZ UDPゴシック)/ `noto`(Noto Sans JP)/ `zenmaru`(Zen Maru Gothic、丸ゴシック) | `bizud` |
| `radius` | 角の丸み(px)。0 で四角、20 前後でやわらかい印象 | 6 |
| `sub` | 上端の帯の右側、「解説」の札 | 主色を暗くした色 |
| `mark` | 強調の下線 | 主色を薄くした色 |
| `tint` / `pale` | 表の見出し / 地の色 | 主色を薄くした色 |
| `alert` | 冒頭のページ画像で、見出しを囲む線 | `#d83320` |
| `muted` / `faint` / `line` / `dash` | 補足の文字 / もっと薄い文字 / 枠線 / 点線 | 計算 |
| `palette` | セクションの色。`{blue: "#0b4ea2", teal: …}`。`blue` は主色になる | 10 色 |
| `style` | digesta に同梱のスタイル(`cozy`、`civic`、`breeze` など)か、教材の `styles/<名前>/` に置いた自作のスタイルを使う | なし |

- 白い字が読みにくい色を選ぶと、注意が出る。
- `style` を書くと、ほかの項目は使われない。冒頭で資料のページを見せる表紙は、sciolist のスタイルだけの機能で、`style` を書くと出ない。

## あとから変える

`course.yaml` の `design` を直して、`preview` → `build`。ナレーションの音声は作り直さない(Gemini は呼ばない)。映像は全部描き直すので、1 本あたり数分かかる。

色や書体で済まない変更は、`styles/sciolist/` を `styles/<別の名前>/` にコピーして直し、`design.style` にその名前を書く。`styles/sciolist/` は毎回作り直されるので、直接は直さない。
