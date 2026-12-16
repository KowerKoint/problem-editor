# yukicoder 側の仕様メモ

出典: https://yukicoder.me/wiki/ 以下と https://yukicoder.me/api/swagger.yaml （2026-12-16 時点で確認）。
未確認の点は「要確認」と書く。

## テストケース

- `in` と `out` に分けて置く。入力と出力のファイル名は一致させる。
- ファイル名に使える文字は `A-Za-z0-9._` だけ。他の文字はアップロード時に消える（`case-01.txt` は `case01.txt` になる）。
- ファイル名の順にジャッジされ、TLE が出ると打ち切られる。慣例の名前は `1_sample01.txt`, `2_small01.txt`, `9_large01.txt`。
- 出力ファイルがないケースはジャッジされない。スペシャルジャッジでも空ファイルを置く。
- zip でダウンロードすると `test_in/` と `test_out/` に分かれている（`GET /v1/problems/{id}/testcase.zip`）。アップロードはファイル単位の multipart で、API の説明では 1 リクエスト 30 MiB までだが、実際は合計 20 MB（プロトコルのデータ含む）を超えると HTTP 413 になる（下の「実物で確かめたこと」）。
- 1 ファイルあたりのサイズ上限: 要確認。

## 問題文

- HTML か Markdown で書く。許可されたタグ以外は保存時に消える。
- 数式は KaTeX（2022-04 以降）で `$...$`。MathJax にしかない環境（`eqnarray` など）は崩れる。
- サンプルの書き方の決まり: 要確認（既存問題の Markdown を見て決める）。
- 解説（editorial）も HTML か Markdown。

## ジャッジ

| 種類 | 中身 |
|---|---|
| 通常 | 完全一致（浮動小数は許容誤差を設定できる） |
| スペシャルジャッジ | `argv[1]`=入力, `argv[2]`=想定出力, `argv[3]`=提出コード, `argv[4]`=スコアファイル（得点問題のみ）。提出の出力は **stdin** に来る。exit 0 で AC、それ以外で WA。 |
| リアクティブ | 応答プログラムが回答プログラムと stdin/stdout でやりとりする。約 1 万往復で数秒かかる。 |

- 公式の Wiki には、スペシャルジャッジで testlib を使う方法は書かれていない（下の「testlib との関係」）。
- validator: 入力を stdin から読み、exit 0 なら正しい入力。C++ は testlib が使える（`registerValidation`）。
- 時間制限は ms 単位。メモリ上限は 512 MB まで。

## API（作問者向け）

ベース URL は `https://yukicoder.me/api`。認証は `Authorization: Bearer <token>`。トークンはアカウントの API キーか、問題ごとの編集トークン `ypt_...`。

| 用途 | エンドポイント |
|---|---|
| テストケース | `GET/POST/DELETE /v1/problems/{id}/file/{in\|out}`（`?detail=1` で sha256 が返る）、`PATCH .../{name}/{newName}` |
| 問題文・設定 | `GET/PUT/PATCH /v1/problems/{id}/edit`（`markdown` か `html`） |
| ジャッジコード | `GET/PUT /v1/problems/{id}/code`（`langId`, `source`） |
| validator | `GET/PUT /v1/problems/{id}/validator` |
| 部分点 | `GET/PUT /v1/problems/{id}/subtask`（prefix ごとに配点、合計 100） |
| 解説 | `GET/PUT /v1/problems/{id}/editorial` |
| 解答提出 | `POST /v1/problems/{id}/submit`、想定解の印は `PUT /v1/submissions/{sid}/solution` |
| 言語 ID | `GET /v1/languages` |

- 新しい問題を作る API は見つからない。問題の枠は Web UI で作り、その ID を手元の設定に書く運用になる。
- 問題ごとの編集トークン `ypt_...` を使えば、エージェントに渡す権限をその問題だけに絞れる。

## API を使ってみて分かった細部（swagger.yaml より）

- テストケースは保存時に正規化されることがある（主に改行と空白）。取得すると正規化後の内容が返るので、差分は保存後の内容を基準に取る。
- 小課題の `prefixes` は、ファイル名の最後の `_` より前を `_` で区切ったトークンのどれかと一致すれば含まれる（`01_sample_01.txt` ならトークンは `01` と `sample`）。
- 問題文は `PATCH /edit` に `markdown` で送り、`html` は空文字列にする（`html` が空でないとそちらが優先される）。
- `aiReviewModels`: AI に問題をテスト・レビューさせたら、そのモデル名を入れるよう求められている。既存の名前は消さずに追記する。
- C++ の言語 ID は `cpp23_gnu`（gcc 15.3）など。一覧は `GET /v1/languages`。
- validator はテストケースの変更から 10 秒後に自動で走る。結果は `status` が Pending / WJ / Judge 以外になり、かつ `latestCheck > testCaseLatest` になるまで待つ。

## 実物で確かめたこと（2026-12-16、テスト用の問題 14438）

- 問題の編集トークン（`ypt_...`）で、問題の更新、テストケースの送信と削除、ジャッジコードと validator の登録ができた。
- yukicoder 上に `testlib.h` がある。`constraints.h` と `yukicoder.h` を展開して 1 ファイルにした checker・interactor・validator が、`cpp23_gnu` でコンパイルでき、実行もできた。
- 保存時の正規化があっても、2 回目のアップロードでは変わっていないファイルを送らなかった。
- 提出 API は編集トークンで使える。ただし、提出結果の取得（`GET /v1/submissions/{id}`）はサイトサポーター限定で、それ以外では 403 になる。判定はブラウザで確認する。
- コードブロック（```）の中の数式は表示されない（`<pre><code>` の中の `$N$` がそのまま出る）。他の問題と同じく `<pre>` だけで書けば表示される。`pe export` は数式を含むコードブロック（入力形式など）を `<pre>` に変える。サンプルのコードブロックはそのまま。
- スペシャルジャッジ（提出 1206221 / 1206222）とリアクティブ（1206223 / 1206225）の判定は期待どおりだった。リアクティブのジャッジも、スペシャルジャッジと同じ引数（入力・想定出力・提出コード・スコアファイル、提出の出力は stdin）で起動される。
- 見出し `###` と HTML の表は問題なく表示された。
- `validator.group()` を使う validator も yukicoder 上でコンパイル・実行できた（yukicoder は `--group` を渡さないので、group は空文字列になり、問題全体の制約で検査される）。
- 誤差の設定（`epsMode` / `eps`）は API で変更できなかった。`abs` + `0.1` のような単純な値でも 403「不正な誤差許容設定です」になる（2026-12-16 時点。`epsMode = "-"` にするのは通る）。swagger の説明では `all` は「両方」。
- 部分点: 小課題の設定（prefixes・配点）は送ったとおりに保存され、Web の設定画面でも 30% / 70% と表示された。提出のケースごとの判定も期待どおり（partial 解は small が AC、large 以降が WA）。ただし得点は、全ケース AC の提出も含めてすべて 0 点と表示された。コンテスト外の通常問題では満点が決まっていないためと考えられる（API の説明でも「スコア問題以外は 0」）。コンテストでの得点は floor(★ × %)（例: ★3 の問題で 30% → 90 点、全 AC → 300 点。同一スコア設定のコンテストでは % がそのまま得点）と yukicoder に書かれていた。設定は正しく入っているので、コンテストに置けば効く想定。
- 誤差つき checker（`eps` から生成）は期待どおり判定された（1206229・1206230 が AC、1206231 が全ケース WA）。
- テストケースのアップロードは、1 リクエストの合計が 20 MB（プロトコルのデータ含む）を超えると HTTP 413 になった（「運営に連絡いただければアップできるかもしれません」とのこと）。pe は 15 MB ずつに分けて送り、413 ならさらに半分に分けて送り直す。1 ファイルが 19 MB を超えるケースは送れないのでエラーにする。
- validator を送り直した直後の GET が、前の validator の結果（RE）を返したことがある。テストケースを送ってから 10 秒後に前の validator が自動で走り、`latestCheck > testCaseLatest` を満たしていたため、新しい結果と取り違えた。pe は、送り直す前の `latestCheck` より新しい結果を待つ。ジャッジコードの結果には時刻がないので、コンパイル中（WJ など）を一度見てから結果を使う（30 秒見えなければその時点の結果を使い、警告を出す）。
- 提出を短い間隔で続けると 403 になることがある（3 件目で発生。30 秒あけると通った）。
- リアクティブで judge が先に終了したあと、解が質問を続けると **TLE** になった（提出 1206224）。終了した judge に書き込んでもエラーにならないため。pe も手元で同じ挙動にした（judge の終了後も解の出力を読み捨てる）。

## testlib との関係

| 用途 | testlib | 根拠 |
|---|---|---|
| validator | そのまま使える（`registerValidation`） | https://yukicoder.me/wiki/validate_testcases |
| スペシャルジャッジ | **そのままでは使えない**。呼び出し方が testlib（`checker in out ans`）と違う | https://yukicoder.me/wiki/howtojudge |
| リアクティブ | Wiki に呼び出し方の記載がない | https://yukicoder.me/wiki/reactive |

- yukicoder はジャッジを `judge <入力> <想定出力> <提出コード> <スコアファイル>` で呼び、提出の出力を stdin に流す。
- 第三者のつなぎ込みとして https://github.com/riantkb/testlib_for_yukicoder がある。
  - `registerTestlibForYukicoder(argc, argv)` という関数で `inf=argv[1]`, `ans=argv[2]`, `ouf=stdin` を設定する。
  - リアクティブも同じ引数で呼ばれる前提で書かれている（judge の stdout が提出の stdin につながる）。これは公式の文書ではなく、コードから読み取ったもの。README 自身も「かなり不完全」と書いている。

### この環境での方針

- checker とリアクティブの judge は testlib で書き、先頭で `registerYukicoder(argc, argv)`（testlib_for_yukicoder と同じ仕組みの自前のヘッダ）を呼ぶ。
- **ローカルの runner も yukicoder とまったく同じ呼び方でジャッジを起動する。** そうすれば `-DIS_NOT_YUKICODER` のような切り替えが要らず、手元で動いたジャッジのソースをそのまま yukicoder に上げられる。
- リアクティブで本当にこの呼び方をされるかは、yukicoder 上で小さなテスト問題を作って確かめる（要確認）。
