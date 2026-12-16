# problem-editor

競技プログラミングの問題を、AI エージェント（Claude Code / Codex / Antigravity CLI）と一緒に準備するためのツールです。
最初の出力先は yukicoder です。設計の議論は [doc/](doc/README.md) にあります。

`pe` コマンドがテストケースの生成・検査と、解の判定を決定的に行います。エージェントは問題文や解、ジェネレータを書き、`pe check` が通るまで直します。

## 環境構築

必要なもの: g++（C++20）、Python 3.11 以上、[uv](https://docs.astral.sh/uv/)、git。

### Nix（flake）を使う場合

```sh
git clone https://github.com/rainbou-kpr/problem-editor.git
cd problem-editor
nix develop          # g++ / python3 / uv が入ったシェルに入る
uv sync
uv run pe --version
```

direnv を使っているなら、`.envrc` に `use flake` と書いておくと、ディレクトリに入るだけでシェルが有効になります。

> git 管理下では、flake はコミット（または `git add`）されていないファイルを見ません。`flake.nix` を変えたら `git add` してください。

### Ubuntu などに直接インストールする場合

```sh
sudo apt update
sudo apt install -y g++ git curl
curl -LsSf https://astral.sh/uv/install.sh | sh   # uv（Python も uv が用意する）
exec $SHELL -l                                     # PATH を読み直す

git clone https://github.com/rainbou-kpr/problem-editor.git
cd problem-editor
uv sync
uv run pe --version
```

g++ は 10 以上（`-std=gnu++20` が通るもの）が必要です。Ubuntu 22.04 以降の標準パッケージで足ります。

### どこからでも `pe` を使えるようにする

コンテスト用のリポジトリは別に作るので、`pe` を PATH に入れておくと便利です。

```sh
uv tool install --editable /path/to/problem-editor
pe --version
```

## 使い方

```sh
pe init ~/work/OUPC2026          # コンテスト用リポジトリを作る（AGENTS.md, contest.toml など）
cd ~/work/OUPC2026
pe new sum_of_array               # problems/sum_of_array/ にひな形を作る
cd problems/sum_of_array
pe check                          # テストを作り、全部の解を走らせて期待どおりか確かめる
```

ひな形は「配列の和」を例にした、そのまま `pe check` が通る問題です。`--judge special` でスペシャルジャッジ、`--judge reactive` でリアクティブ（数当て）のひな形になります。

| コマンド | 内容 |
|---|---|
| `pe init [dir]` | コンテスト用リポジトリを初期化する |
| `pe new <slug> [--judge normal\|special\|reactive]` | 問題のひな形を作る |
| `pe gen` | `testset.toml` に従ってテストを作り、validator にかけ、想定解で出力を作る |
| `pe run [解...]` | 解を全ケースで実行し、期待判定（ファイル名の接頭辞）と合うか確かめる |
| `pe statement` | 問題文のテンプレートを展開して `build/statement.md` を作る |
| `pe lint` | 展開した問題文を表記基準（[doc/style-guide.md](doc/style-guide.md)）で検査する |
| `pe check` | `gen`・`run`・`lint` をまとめて行う |
| `pe export` | yukicoder に上げる形を `build/yukicoder/` に作る |
| `pe sync-agents` | コンテスト側の AGENTS.md と skills を最新にする |
| `pe agent <skill> --agent claude\|codex\|agy` | skill を別のエージェントに非対話で実行させる |
| `pe upload [--dry-run]` | `pe check` が通ることを確かめてから、yukicoder に API で差分だけ送る |

すべてのコマンドに `--json` があり、問題があれば exit code 1 を返します。

### 問題ディレクトリ

```
problem.toml     タイトル、時間制限（秒）、メモリ制限（MiB）、ジャッジ種別、制約の値 [constraints]
testset.toml     テストケースの作り方（group ごとに manual か gen）
sol/             解。main.* が想定解。接頭辞 ac_ / alt_ / wa_ / tle_ / mle_ / re_ で期待判定を表す
gen/             ジェネレータ（testlib）。第 1 引数にケース番号が渡される
manual/          手書きの入力。sample_*.in をサンプルにする
validator.cpp    入力の検査（testlib）
checker.cpp      スペシャルジャッジ（judge = "special"）
interactor.cpp   リアクティブの judge（judge = "reactive"）
build/           生成物（tests/, results/ など。git 管理外）
```

- `[constraints]` の値は `build/include/constraints.h` に `constexpr` として書き出され、validator・generator・checker から `#include "constraints.h"` で使えます。
- checker と interactor は yukicoder と同じ呼ばれ方（`judge <入力> <想定出力> <提出コード> <スコア>`、提出の出力は stdin）をします。`#include "yukicoder.h"` して `registerYukicoderChecker` / `registerYukicoderInteractor` を呼べば testlib の `inf` / `ans` / `ouf` が使えます。手元で通ったソースはそのまま yukicoder に上げられます。

### 問題文

`statement/main.md` に Jinja2 のテンプレートとして書きます。

- `problem.toml` の `[constraints]` の値は `{{ N_MAX }}` で埋め込めます。表記基準どおりの形（`2 \times 10^5`、`10^{18}` など）になります。数値そのものは `{{ N_MAX | raw }}` です。計算するときは `{{ (N_MAX | raw) + 1 }}` のように `raw` を付けてください。
- `{{ subtask_list }}` は「小課題」の節の箇条書きになります（`[[subtask]]` の `description` を使う）。
- サンプル（区切り線 `---`、入力例、出力例）は末尾に自動で付きます。説明は `manual/sample_01.md` のように入力と同じ名前で書きます。部分点がある問題では「このケースは小課題 $1, 2$ の制約を満たします。」も自動で付きます。
- リアクティブ問題ではサンプルを自動で付けないので、「入出力例」を自分で書きます。
- TeX の `{#` は Jinja2 のコメントの始まりと解釈されるので避けてください。

### 部分点

`problem.toml` に小課題を書きます（配点の合計は 100）。小課題は `testset.toml` の group の集まりです。

```toml
[[subtask]]
name = "small"
score = 30
groups = ["small"]

[[subtask]]
name = "full"
score = 70
groups = ["small", "large", "max"]

[solutions.expect]
"partial_n2.cpp" = { score = 30 }   # 部分点解は期待得点を書く
```

validator は小課題ごとに `--group <小課題名>` 付きでも実行されるので、`validator.group()` で小課題の制約を検査してください。`pe run` は解ごとの得点を表示し、期待得点と比べます。

### yukicoder へのアップロード

1. yukicoder の Web UI で問題の枠を作り（API では作れません）、問題 ID を `problem.toml` の `[yukicoder] problem_id` に書きます。
2. トークンを環境変数に入れます。アカウントの API キーか、問題の管理画面で発行する編集トークン（`ypt_...`、その問題にしか使えない）です。エージェントに作業させるときは編集トークンを使ってください。
   ```sh
   export YUKICODER_TOKEN=ypt_...
   ```
3. `pe upload --dry-run` で何が送られるかを確かめてから、`pe upload` を実行します。

送るもの:
- 問題の設定（タイトル、時間制限、メモリ制限、ジャッジ種別、誤差）と問題文（Markdown）
- テストケース（`00_sample_01.txt` のような名前で in / out に同じ名前で置く）。変わったものだけ送り、手元にないものはサーバから消します。
- 小課題（group の番号をファイル名の接頭辞として指定）
- checker / interactor と validator。`constraints.h` と `yukicoder.h` を展開して 1 ファイルにし、C++23（gnu 拡張）として送ります。
- `[yukicoder] ai_models` に書いた AI のモデル名（yukicoder の `aiReviewModels` に追記）

送ったあと、yukicoder 上で validator を全ケースにかけた結果と、ジャッジコードのコンパイル結果を待って報告します。

### 小数の出力

`problem.toml` に `eps = 1e-6` と書くと、絶対誤差か相対誤差のどちらかが `eps` 以下なら正解とする checker（`build/generated/eps_checker.cpp`）が作られ、スペシャルジャッジとして判定します。yukicoder にもこの checker を送ります（yukicoder の誤差設定は API で変えられないため使いません）。

### エージェントと skills

`pe init` は、コンテストのリポジトリに AGENTS.md と skills（`.agents/skills/`、Claude Code 用に `.claude/skills/` の symlink）を置きます。problem-editor を更新したら `pe sync-agents` で取り込みます。

| skill | 内容 |
|---|---|
| `write-problem` | アイデアから問題文・解・validator・ジェネレータを書き、`pe check` を通す |
| `verify-statement` | 問題文だけを読んで、テストケースと合っているかを独立に検証する |
| `hack-solution` | 嘘解を書き、落ちなければ落とすケースを足す |
| `review-statement` | 表記基準と曖昧さの観点で問題文をレビューする |

作った人とは別のモデルに検証させるときは `pe agent` を使います。

```sh
pe agent verify-statement --agent agy       # 問題文とテストだけを渡して検証させる
pe agent hack-solution --agent codex --prompt "貪欲解を中心に"
```

`verify-statement` は問題文とテストケースだけを置いた作業ディレクトリで動くので、想定解や validator を見ずに検証します。

### 判定について

- 時間は CPU 時間（user + sys）で判定します。
- メモリは最大 RSS で判定します。制限はかけず、制限の 4 倍を超えたら止めます。
- 時間制限の 2 倍 + 1 秒を超えたら止めます。

## 開発

```sh
uv run pytest
```
