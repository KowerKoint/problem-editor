# problem-editor の開発

競技プログラミングの作問ツール `pe`（Python, uv）のリポジトリ。設計は `doc/`、決定事項は `doc/design.md` の表にある。

- 環境: `nix develop`（または README の Ubuntu 手順）。テストは `uv run pytest`。
- コード: `src/pe/`。コンテスト側に配るファイル（テンプレート、testlib.h、yukicoder.h、計測ヘルパ）は `src/pe/assets/`。
- 文書とメッセージは日本語。問題文の表記は `doc/style-guide.md` に従う。
- 設計を変えたら `doc/design.md` の決定事項と論点を更新する。
- 正しさの検査はツールが決定的に行い、エージェントは書く役、という方針（`doc/design.md` の基本方針）を崩さない。
