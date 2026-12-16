# {{NAME}} の作問リポジトリ

<!-- pe:begin（この区間は pe sync-agents が上書きする。リポジトリ固有の注意は区間の外に書く） -->
競技プログラミングの問題を準備するリポジトリです。問題は `problems/<slug>/` に 1 問ずつあり、`pe` コマンド（problem-editor）で検証します。

## 守ること

- **想定出力（`.out`）を手で書かない。** 出力は必ず `pe gen` が想定解を実行して作る。
- ファイルを変更したら `pe check --json` を実行し、`ok: true` になるまで直す。失敗の理由は JSON の `errors` / `problems` / `issues` に書かれている。
- 制約の値は `problem.toml` の `[constraints]` にだけ書く。C++ からは `#include "constraints.h"` で、問題文からは `{{ 名前 }}` で使う。数値を直接書かない。
- 解のファイル名の接頭辞で期待判定が決まる: `main`（想定解）, `ac_` / `alt_`（AC）, `wa_`, `tle_`, `mle_`, `re_`。部分点解は `partial_` で始め、`problem.toml` の `[solutions.expect]` に `{ score = 30 }` のように期待得点を書く。
- 部分点がある問題では `problem.toml` の `[[subtask]]` に小課題を書き、validator で `validator.group()`（小課題名）ごとの制約を検査する。
- 問題文は `.agents/style-guide.md` の表記基準に従う。サンプルは自動で付くので書かない。サンプルの説明は `manual/sample_XX.md` に書く。
- 小数を出力する問題は `problem.toml` に `eps` を書く（誤差つきの checker が自動で作られる）。
- リアクティブ問題の解は、judge からの読み込みに失敗したらすぐ終了する（yukicoder では終了した judge に書き込んでもエラーにならず、TLE になる）。
- `pe upload`（yukicoder への送信）は、人間に頼まれたときだけ実行する。先に `pe upload --dry-run` の結果を見せる。
- AI として作問・テスト・レビューに関わったら、`problem.toml` の `[yukicoder] ai_models` に自分のモデル名を追記する（既存の名前は消さない）。
- API トークンや未公開の問題の内容を、外部のサービスに送らない。

## skills

`.agents/skills/` にある（Claude Code からは `.claude/skills/` 経由で見える）。

| skill | 使う場面 |
|---|---|
| `write-problem` | 問題のアイデアから、問題文・解・validator・ジェネレータを書いて `pe check` を通す |
| `verify-statement` | 問題文だけを読んで、テストケースが問題文と合っているかを独立に確かめる |
| `hack-solution` | 嘘解や遅い解を考えて書き、落ちなければ落とすケースを足す |
| `review-statement` | 問題文を表記基準と曖昧さの観点でレビューして直す |

別のエージェントに任せるときは `pe agent <skill> --agent claude|codex|agy` を使う（作った人とは別のモデルに検証させる）。

## 問題ディレクトリの構成

```
problem.toml      タイトル、時間制限（秒）、メモリ制限（MiB）、ジャッジ種別、制約の値、小課題
testset.toml      テストケースの作り方（group ごとに manual か gen）
statement/main.md 問題文（Jinja2）
sol/              解（main.* が想定解）
gen/              ジェネレータ（testlib。第 1 引数はケース番号）
manual/           手書きの入力（sample_*.in がサンプル、sample_*.md がその説明）
validator.cpp     入力の検査（testlib）
checker.cpp       スペシャルジャッジ（#include "yukicoder.h" して registerYukicoderChecker）
interactor.cpp    リアクティブ（registerYukicoderInteractor）
build/            生成物（git 管理外）
```

## コマンド

| コマンド | 内容 |
|---|---|
| `pe new <slug> [--judge normal\|special\|reactive]` | 問題のひな形を作る |
| `pe gen` | テストケースを作り、validator にかけ、想定解で出力を作る |
| `pe run [解...]` | 解を全ケースで実行し、期待判定と合うか確かめる |
| `pe lint` | 問題文を展開して表記基準で検査する（`build/statement.md` ができる） |
| `pe check` | `pe gen`・`pe run`・`pe lint` をまとめて行う |
| `pe agent <skill> --agent <名前>` | skill を別のエージェントに実行させる |
| `pe upload --dry-run` | yukicoder に送る内容を確かめる（送信は人間の指示があるときだけ） |

どのコマンドも `--json` で機械向けの結果を出し、問題があれば exit code 1 を返す。
<!-- pe:end -->
