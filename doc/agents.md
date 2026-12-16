# エージェント（Claude Code / Codex / agy）の設定の置き方

2026-12-16 に各ツールの公式ドキュメントで確認した。未確認の点は最後にまとめた。

## 各ツールが読むもの

| | 指示ファイル | プロジェクトの skills | 非対話の実行 |
|---|---|---|---|
| Claude Code | `CLAUDE.md`。CLAUDE.md がなければ `AGENTS.md` を読む | `.claude/skills/<name>/SKILL.md`（フォルダごとの symlink も可） | `claude -p --output-format json --permission-mode acceptEdits --allowedTools ...` |
| Codex CLI | `AGENTS.md`（合計 32 KiB まで） | `.agents/skills/<name>/SKILL.md`（symlink 可）。`name` と `description` が必須 | `codex exec --json -s workspace-write -m <model> -o out.txt` |
| agy | `AGENTS.md`, `GEMINI.md`, `.agents/rules/*.md`（両方あれば両方読む。1 ファイル 24 KB まで） | `.agents/skills/<name>/SKILL.md`。`description` が必須 | `agy -p --output-format json --mode accept-edits --print-timeout 15m </dev/null` |

出典:
- https://code.claude.com/docs/en/skills
- https://code.claude.com/docs/en/memory
- https://code.claude.com/docs/en/headless
- https://learn.chatgpt.com/docs/agent-configuration/agents-md
- https://learn.chatgpt.com/docs/build-skills
- https://learn.chatgpt.com/docs/non-interactive-mode
- https://antigravity.google/docs/rules
- https://antigravity.google/docs/skills
- https://antigravity.google/docs/cli/headless.md

## このリポジトリでの置き方（案）

```
AGENTS.md                        # 全エージェント共通の指示（正本、24 KB 未満に保つ）
CLAUDE.md                        # 1 行目に @AGENTS.md。Claude だけの注意があればその下に
.agents/skills/<name>/SKILL.md   # skills の正本。Codex と agy はここを直接読む
.claude/skills/<name> -> ../../.agents/skills/<name>   # skill ごとに symlink を張る
```

- `GEMINI.md` は置かない（agy が AGENTS.md と二重に読み込むため）。
- `.claude/skills/` の symlink はスクリプト（`pe setup-agents` か Makefile）で張り直せるようにする。
- frontmatter には `name`（フォルダ名と同じにする）と `description` を必ず書く。Claude 専用のキーはなるべく使わない。

## 非対話実行の注意

- agy は承認を拒否しても exit code 0 を返す。JSON の status か stderr を見て成否を判定する。
- agy にはパイプの先で出力が出なくなる既知の不具合があった（issue #76）。stdin を閉じて回避する。
- agy は事前に対話でのログインが要る。
- Codex の `--full-auto` は廃止されている。`-s workspace-write` を使う。
- Claude の `--bare` を付けると skills が読まれない。

## 実際に動かして分かったこと（2026-12-16）

- Claude Code（`claude -p ... --permission-mode acceptEdits --allowedTools ...`）: verify-statement が 35 秒で完了した。
- agy（`agy -p ... --output-format json --mode auto`）: 作業は終わるのに、stdout がパイプだとプロセスが終了しなかった（既知の不具合と同じ症状）。出力をファイルにすると 149 秒で正常に終了した。
- Codex（`codex exec`）: ChatGPT のログインが切れていると 401 で即座に失敗する（`codex login` が必要）。また、承認を求める設定のままだと非対話では即座に拒否されるので、`-c approval_policy="never"` を付ける。
- Codex: ログインし直したあとは、有料のサブスクリプションなしでも verify-statement が 54 秒で完了した。
- 同じ問題（配列の和のひな形）で、Claude と agy は「$N = 1, A_1 = 1$ のケースがない」などの網羅の穴を指摘したが、Codex は「穴なし」と報告した。モデルによって見落としが違うので、検証は複数のモデルにかける価値がある。
- skill の呼び出し: Claude / agy は `/<name>`、Codex は `$<name>` で始まるプロンプトにする。
- マシンのサスペンド中は、`pe agent` のタイムアウト（monotonic clock）が進まない。

## 未確認

- agy が symlink した skill フォルダを辿るか（上の案では agy 側は実体を読むので影響しない）。
- Codex と agy が Claude 専用の frontmatter キーを無視するか、エラーにするか。
- 別のエージェントから `agy -p` を呼ぶことが Google の利用規約上問題ないか。
