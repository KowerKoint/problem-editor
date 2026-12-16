# problem-editor 設計メモ（たたき台）

状態: 議論中。決まったことは「決定事項」の表に、迷っていることは「論点」に書く。

## 決定事項

| 日付 | 決定 |
|---|---|
| 2026-12-16 | 最初の出力先は yukicoder。OUPC（大阪大学プログラミングコンテスト）で使う。 |
| 2026-12-16 | 環境構築は `flake.nix`（devShell）と、Ubuntu などへ手でインストールする方法の両方をルートの README.md に書く。 |
| 2026-12-16 | 既存の作問ツールを使うか比較した（[tools-comparison.md](tools-comparison.md)）。結論は下の「自作する」。 |
| 2026-12-16 | yukicoder API との連携は最初から作る。 |
| 2026-12-16 | 問題文は日本語だけ。表記の統一基準を [style-guide.md](style-guide.md) で作る（過去の OUPC を参考にする）。 |
| 2026-12-16 | agy は Google Antigravity の CLI のこと。 |
| 2026-12-16 | テストの実行は自作する（rime / kuroe は使わない）。Rime に慣れた人はもう少なく、2025 年は Polygon を使った。作業の大半を AI にさせるので、AI が扱いやすい形を優先する。ディレクトリ構成と期待判定の書き方は rime に寄せる。 |
| 2026-12-16 | statements-manager も使わない。問題文の処理（制約の埋め込み、サンプルの挿入）も自作する。 |
| 2026-12-16 | 大きい数は $10^4$ 以上から指数表記にする（例: $2 \times 10^5$）。サンプルの前に区切り線 `---` を入れる。ストーリーは自由に書いてよい。 |
| 2026-12-16 | ツールのリポジトリ（このリポジトリ）と、コンテストごとの非公開リポジトリを分ける。 |
| 2026-12-16 | CLI は Python（uv）で書く。 |
| 2026-12-16 | 問題文はテンプレート（Jinja2）で書き、制約の値は `problem.toml` から埋め込む。埋め込まずに値を直接書いた問題文もあり得るので、問題文とテストケース（validator）が合っているかをエージェントに検証させる仕組みを用意する。 |
| 2026-12-16 | checker とリアクティブの judge は testlib で書き、yukicoder の呼び出し方に合わせる層をかませる（[yukicoder.md](yukicoder.md) の「testlib との関係」）。 |
| 2026-12-16 | リアクティブ問題のローカル検証も最初から作る。 |
| 2026-12-16 | Polygon 形式の入出力は当面作らない。 |
| 2026-12-16 | 小数の誤差判定は、`eps` から生成した checker（testlib の `doubleCompare`。絶対誤差か相対誤差）で行い、スペシャルジャッジとして扱う。手元と yukicoder で同じ checker を使う。yukicoder の誤差設定は API で変えられなかったため使わない。 |
| 2026-12-16 | 部分点に対応する（下の「部分点」）。yukicoder の「スコア問題」（ジャッジがスコアファイルに点を書く形式）は対象外。 |

## 実装の状況（2026-12-16）

| 機能 | 状況 |
|---|---|
| `pe init` / `pe new`（normal / special / reactive のひな形） | 済 |
| `pe gen`（manual と testlib ジェネレータ、validator、重複の検出、想定解での出力作成） | 済 |
| `pe run`（期待判定の照合、TLE / MLE / RE / JF、並列実行、JSON） | 済 |
| `pe check`（gen と run をまとめて実行） | 済 |
| 部分点（小課題、validator の `--group`、得点の照合） | 済 |
| 問題文のテンプレート（Jinja2）と `pe lint` | 済（KaTeX での表示確認は未） |
| yukicoder への出力と API 連携（`pe export` / `pe upload`） | 済（実物の yukicoder では未確認。偽サーバでのテストのみ） |
| skills（write-problem / verify-statement / hack-solution / review-statement）、`pe sync-agents`、`pe agent` | 済（Claude・Codex・agy の 3 つで verify-statement を実際に動かして確認） |

実装で決めたこと:
- 時間は CPU 時間（user + sys）で判定する。時間制限の 2 倍 + 1 秒（実時間）で止める。
- メモリは最大 RSS で判定する。Python から直接 fork すると Python のメモリが混ざるので、小さな C++ の計測ヘルパ（`src/pe/assets/runner/runner.cpp`）を挟む。メモリ制限の 4 倍で止める。
- ジェネレータには第 1 引数にケース番号を渡す（testlib の乱数の種になる）。
- テストのファイル名は `<group の番号>_<group 名>_<連番>.in`（例: `00_sample_01.in`）。
- checker と interactor は yukicoder と同じ引数で起動する。testlib の exit code 3（`_fail`）はジャッジ自身の誤り（JF）として報告する。

## 目的

- 競プロの問題 1 問を「アイデア → 問題文 → 解 → テスト → レビュー → アップロード」まで、エージェント（Claude Code / Codex / agy）に手伝わせながら少ない手間で準備する。
- 最初の出力先は yukicoder。後で AtCoder 形式や Polygon にも出せるよう、内部の形式は yukicoder に寄せすぎない。

## 基本方針

1. **正しさはスクリプトで確かめる。エージェントは書く役。**
   想定出力は必ず想定解を実行して作る。エージェントが手で `.out` を書くことはさせない。
   「全解が期待どおりの判定になる」「全入力が validator を通る」といった検査は CLI が決定的に行う。
2. **エージェントは差し替え可能にする。**
   手順は 1 か所（`.agents/skills/`）に書き、Claude / Codex / agy それぞれが読める場所へリンクする。
3. **別のモデルに検証させる。**
   想定解を書いたエージェントとは別のエージェントに、別解・嘘解・撃墜ケースを作らせる。
4. **人間が決めるのは問題の中身と最終確認。** 制約、想定解法、難易度は人間が決める。

## 構成案

```
problem-editor/
├── doc/                  # この設計メモ
├── tools/                # CLI 本体（pe コマンド）
├── templates/            # 新規問題のひな形、testlib.h、checker のラッパー
├── .agents/skills/       # エージェント向け手順書（正本。Codex と agy が直接読む。agents.md を参照）
│   ├── write-statement/
│   ├── write-generator/
│   ├── write-validator/
│   ├── verify-statement/ # 問題文だけを読んでテストケースと合っているか確かめる
│   ├── hack-solution/    # 嘘解・撃墜ケースを作る
│   └── review-problem/
├── AGENTS.md             # 全エージェント共通の指示
├── CLAUDE.md             # @AGENTS.md と Claude だけの注意
├── .claude/skills/<name> -> ../../.agents/skills/<name>
└── problems/
    └── <slug>/           # 1 問 = 1 ディレクトリ
```

### 1 問のディレクトリ

```
problems/<slug>/
├── problem.toml          # タイトル、TL/ML、ジャッジ種別、yukicoder の問題 ID など
├── statement/
│   └── ja.md             # 問題文（制約は problem.toml の値を埋め込めるようにする）
├── editorial/ja.md       # 解説
├── sol/
│   ├── main.cpp          # 想定解（出力を作るのはこれ）
│   ├── alt_*.cpp         # 別解（AC になるべき）
│   ├── wa_*.cpp          # 嘘解（どこかで WA になるべき）
│   └── tle_*.py          # 遅い解（どこかで TLE になるべき）
├── gen/
│   ├── random.cpp        # testlib のジェネレータ
│   └── ...
├── testset.toml          # どのジェネレータをどの引数で何回回すか
├── manual/               # 手書きの入力（サンプル、コーナーケース）
├── validator.cpp
├── checker.cpp           # スペシャルジャッジの時だけ
└── build/                # 生成物（git 管理外）
    ├── tests/            # *.in / *.out
    └── yukicoder/        # test_in/, test_out/, statement.md, ...
```

解の判定は、ファイル名の接頭辞か `problem.toml` に書いた期待判定で決める。

### CLI（`pe`）の案

| コマンド | やること |
|---|---|
| `pe new <slug>` | ひな形から問題ディレクトリを作る |
| `pe gen` | `testset.toml` に従って入力を作り、想定解で出力を作る |
| `pe validate` | 全入力を validator にかける |
| `pe run` | 全解を全ケースで実行し、期待判定と合うか表にする |
| `pe check` | 上 3 つと問題文の検査（制約の不一致、サンプルが tests にあるか、KaTeX で崩れないか）をまとめて行う |
| `pe export yukicoder` | `build/yukicoder/` にアップロード用の形を作る（ファイル名の変換、サンプルの埋め込み） |
| `pe upload yukicoder` | API で差分をアップロードする（sha256 で比較） |

エージェントには「ファイルを書いたら `pe check` を回して、通るまで直す」を共通のループとして渡す。

## エージェントの使い方

想定している流れ:

1. 人間: アイデア、制約、想定解法を `problem.toml` と短いメモに書く
2. エージェント A: 問題文の下書き、想定解、validator、ジェネレータ
3. `pe check` が通るまで A が直す
4. エージェント B（別のモデル）: 問題文だけを読んで独立に解く（誤読チェック）。嘘解を書いて落ちるか確かめ、落ちなければケースを追加する
5. エージェント C: 問題文と解説のレビュー（曖昧さ、表記揺れ、制約の書き漏れ）
6. 人間: 最終確認して `pe upload`

Claude / Codex / agy を非対話で呼ぶ部分（4 のように別モデルに投げる部分）は `tools/agents/` に薄いラッパーを置く。

## 部分点

- `problem.toml` の `[[subtask]]` に name・score・groups（testset.toml の group 名）を書く。配点の合計は 100 点。sample 以外の group はどれかの小課題に入れる。
- yukicoder にはファイル名の接頭辞（`01_small_` など）として送る（`PUT /v1/problems/{id}/subtask`）。
- validator は各ケースについて、小課題ごとに `validator --group <小課題名>` でも実行する（testlib の `validator.group()`）。
  - 属する小課題の制約を満たさなければエラー
  - 属さない小課題の制約を満たしていれば、入れ忘れの可能性として警告（validator がその小課題を区別している場合だけ）
  - 各ケースが制約を満たす小課題は `build/tests.json` の `satisfies` に記録する。サンプルの説明の「このケースは小課題 $1, 2$ の制約を満たします。」はこれから作る。
- 部分点解はファイル名を `partial_` で始め、`[solutions.expect]` に `"partial_n2.cpp" = { score = 30 }` と期待得点を書く。小課題の全ケースが AC ならその小課題の点が入るとして得点を計算し、期待と比べる。

## yukicoder との同期（`pe upload`）

- 送る前に `pe check` を実行し、通らなければ送らない（`--skip-check` で省ける）。
- テストケースは差分だけ送る。yukicoder は保存時に内容を正規化することがあるので、送った内容とサーバ側の sha256 の組を `build/yukicoder_state.json` に覚えておき、どちらも変わっていなければ送らない。
- 手元にないテストケースはサーバから消す（手元が正本）。`--dry-run` で事前に確認できる。
- 小課題の prefixes には group の番号（`01` など）を使う。yukicoder はファイル名の最後の `_` より前を `_` で区切ったトークンで照合するので、`_` を含む group 名では一致しないため。
- checker・interactor・validator は、`constraints.h` と `yukicoder.h` を展開して 1 ファイルにして送る。testlib.h は yukicoder 側にあるものを使う。
- 問題の枠は API で作れないので、Web UI で作って ID を `problem.toml` に書く。
- `aiReviewModels`（作問に使った AI のモデル名）は yukicoder の API 仕様で記録が求められているので、`[yukicoder] ai_models` から追記する。

## skills と `pe agent`

- skills の正本は `src/pe/assets/agents/skills/`、表記基準の正本は `src/pe/assets/agents/style-guide.md`（`doc/style-guide.md` はそこへの symlink）。
- `pe init` / `pe sync-agents` がコンテストのリポジトリに配る: `.agents/skills/<name>/`（Codex・agy が読む）、`.claude/skills/<name>` → `.agents/skills/<name>` の symlink（Claude Code 用）、`.agents/style-guide.md`、`AGENTS.md` の管理区間（`<!-- pe:begin -->`〜`<!-- pe:end -->`。区間の外はコンテスト側で自由に書ける）、`CLAUDE.md`（`@AGENTS.md`）。
- `pe agent <skill> --agent claude|codex|agy [--model M]` で skill を非対話で実行する。
  - `verify-statement` は、問題文とテストケースだけを置いた `build/verify/ws/` で実行する（想定解や validator を見せない）。結果は `build/verify/report-<agent>.json`。
  - それ以外はコンテストのリポジトリで実行する。ログは `build/agents/`。
  - エージェントの出力はパイプではなくファイルに書かせる（agy は stdout がパイプだと終了しなかった）。

## リポジトリの分け方（案）

- **problem-editor**（このリポジトリ）: CLI、テンプレート、skills、AGENTS.md の元。公開してもよい内容だけを置く。
- **コンテストのリポジトリ**（例: `OUPC2026`、非公開）: `problems/<slug>/` と、コンテスト全体の設定（yukicoder のコンテスト ID など）。API トークンは置かない（環境変数か、git 管理外のファイルで渡す）。
- エージェントはコンテストのリポジトリで動くので、skills と AGENTS.md がそちらからも読める必要がある。案:
  - `pe init` でコンテストのリポジトリに AGENTS.md と `.agents/skills/` を作り、`pe sync-agents` で problem-editor の最新版に更新する（コピーするので、リポジトリ単体で動く）。
  - problem-editor は flake input か `uv tool install git+...` で入れる。

## 問題文とテストの整合性の検証

テンプレートで値を埋め込んでいれば、制約の値の食い違いは起きにくい。ただし、値を直接書いた問題文や、入力形式の書き間違いは防げない。そこで次の 2 段で検証する。

1. **機械で検査する**（`pe check`）
   - `problem.toml` の値と、問題文に書かれた範囲が一致するか（埋め込みを使っていない箇所は数式からなるべく抜き出す）
   - サンプルが validator を通るか
   - サンプルの出力が想定解の出力と一致するか
2. **エージェントで検証する**（skill `verify-statement`）。問題文だけを渡し、次を確かめさせる。
   - 問題文の入力形式と制約だけから、入力のパーサと検査器を独立に書かせ、全テストケースにかける。validator と判定が食い違ったら報告する。
   - 問題文だけから素朴解を書かせ、小さいケースで想定解と比べる（誤読しやすい箇所を見つけるため）。
   - 制約の端（最小値、最大値）のケースがテストに含まれているかを確認する。
   - 結果は決まった形式（JSON）で返させ、`pe` が集計する。

## コンパイルの高速化

- `bits/stdc++.h`・`testlib.h`・`yukicoder.h` のプリコンパイル済みヘッダ（PCH）を `~/.cache/problem-editor/pch/<コンパイラ・フラグ・ヘッダの中身のハッシュ>/` に作り、`-I` で先に探させる。使えないとき（先にコードや `#define` がある、など）は GCC が普通のヘッダに戻るので、結果は変わらない。`PE_NO_PCH=1` で無効にできる。
- `pe gen` の最初に、問題で使うソース（ジェネレータ、validator、ジャッジ、解）をまとめて並列にコンパイルする。`pe run` も解とジャッジを並列にコンパイルする。
- testlib を使うソースは、時間の 7 割が testlib 自身の関数のコード生成（ヘッダに本体があるため）で、PCH では減らせない。-O1 にしても 1 割ほどしか変わらなかった。
- 効果（コンパイル済みのものがない状態からの `pe check`、12 コア）: 普通の問題 35.7 秒 → 17.0 秒、リアクティブ 19.5 秒 → 5.6 秒。テスト全体 370 秒 → 179 秒。

## 論点

1. **yukicoder の実物での確認**（テスト用の問題 14438。分かったことは [yukicoder.md](yukicoder.md) の「実物で確かめたこと」）
   - 部分点: コンテスト外では得点が 0 点と表示される。コンテストでは floor(★ × %) になる（yukicoder の説明より）。実際のコンテストで念のため確認する
2. **testlib を使うソースのコンパイル**は、PCH と並列化のあとも 1 ファイル 4〜5 秒かかる（下の「コンパイルの高速化」）。testlib.h を改造して関数の本体を別のオブジェクトに分ければさらに速くなるが、yukicoder 側の testlib.h と食い違うおそれがあるので、今はしない。
