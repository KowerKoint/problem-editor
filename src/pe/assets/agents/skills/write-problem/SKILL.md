---
name: write-problem
description: 競技プログラミングの問題を pe の形式で作る・直すときに使う。問題のアイデア（設定・制約・想定解法）から problem.toml、想定解、validator、ジェネレータ、testset.toml、問題文を書き、pe check が通るまで直す。
---

# 問題を書く

人間から受け取るもの: 問題の設定、制約、想定解法（足りなければ書き始める前に質問する）。
完成の条件: `pe check --json` が `ok: true` を返し、下の「確認すること」をすべて満たす。

## 手順

1. ひな形を作る: `pe new <slug> [--judge normal|special|reactive] --title "<タイトル>"`。
   ひな形の例（配列の和など）は、すべて今回の問題の内容に置き換える。
2. `problem.toml`
   - `time_limit`（秒）と `memory_limit`（MiB）。時間制限は想定解の最大実行時間の 2〜3 倍以上を目安にする。
   - `[constraints]` に、問題文・validator・ジェネレータで使う値をすべて書く（`N_MIN`, `N_MAX` など）。
   - 小数を出力するなら `eps`。部分点があるなら `[[subtask]]`（`description` に追加の制約）。
3. 想定解 `sol/main.cpp`。素朴解も `sol/ac_naive.py` などとして書いておくと、小さいケースで想定解と突き合わせられる（大きいケースで遅いなら `tle_naive.py` にして期待判定を TLE にする）。
4. `validator.cpp`（testlib）。問題文の制約を **すべて** 検査する。空白・改行の形式も厳密に読む（`readSpace`, `readEoln`, `readEof`）。
   グラフの連結性・木であること・相異なることなど、構造の条件も忘れない。部分点があれば `validator.group()` で小課題ごとの制約を検査する。
5. ジェネレータ `gen/*.cpp`（testlib, `registerGen(argc, argv, 1)`）と `testset.toml`。
   - 第 1 引数はケース番号。オプションは `opt<T>("name", 既定値)` で受け取り、`testset.toml` の `args` で渡す。
   - ランダムだけでなく、境界（N が最小・最大、値が最小・最大）、特殊な構造（全部同じ値、ソート済み、パス・スター、答えが 0 になるケースなど）を入れる。
   - 想定される嘘解（貪欲、オーバーフロー、off-by-one）を落とすケースを意識する。
6. サンプル `manual/sample_XX.in` と説明 `manual/sample_XX.md`。サンプルの出力は書かない（`pe gen` が作る）。
7. 問題文 `statement/main.md` を `.agents/style-guide.md` に従って書く。
   - 見出しは `### 問題文` → `### 制約` →（`### 小課題`）→ `### 入力` → `### 出力`。サンプルの節は書かない（自動で付く）。
   - 制約の値は `{{ N_MAX }}` のように埋め込む（`2 \times 10^5` の形に展開される）。
8. `pe check --json` を実行し、`gen.errors`、`run.solutions[].problems`、`lint.issues` が空になるまで直す。

## 確認すること

- 問題文の制約と validator が 1 対 1 に対応している（問題文にあって validator にない制約、またはその逆がない）。
- 想定解が時間制限の半分以内で動く（`pe run` の警告を見る）。
- 嘘解を最低 1 つ `sol/wa_*.cpp` として書き、落ちることを確かめた。
- `problem.toml` の `[yukicoder] ai_models` に自分のモデル名を追記した。

## してはいけないこと

- `build/` 以下のファイルや `.out` を手で書く・直す。
- 制約の値を問題文・validator・ジェネレータに直接書く。
- `pe check` が通らないまま完成とする。
