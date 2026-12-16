"""yukicoder への出力（pe export）と、API による同期（pe upload）。

API の仕様: https://yukicoder.me/api/swagger.yaml
認証は環境変数 YUKICODER_TOKEN（アカウントの API キーか、問題の編集トークン ypt_...）。
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .lang import assets_include_dir, write_constraints_header
from .problem import Problem, ProblemError
from .statement import write_statement

DEFAULT_API = "https://yukicoder.me/api"
CPP_LANG = "cpp23_gnu"
PY_LANG = "python3"
JUDGE_TYPE = {"normal": 0, "special": 1, "reactive": 2}
# 実物の上限は「合計 20 MB（プロトコルのデータ含む）」で、超えると HTTP 413 になる（2026-12-16 に確認）。
# 余裕を持たせて 1 リクエスト 15 MB にまとめ、それでも 413 なら半分に分けて送り直す。
BATCH_BYTES = 15_000_000
# ジャッジコードを送ったあと、コンパイル中の状態がこの秒数見えなければ、その時点の結果を使う
STALE_GRACE = 30.0
FILE_MAX_BYTES = 19_000_000


# ---------------------------------------------------------------- export


def bundle_source(problem: Problem, src: Path) -> str:
    """#include "..." のうち手元のヘッダ（constraints.h, yukicoder.h）を展開して 1 ファイルにする。

    testlib.h は yukicoder 側にあるので展開しない。
    """
    write_constraints_header(problem)
    dirs = [problem.include_dir, assets_include_dir(), src.parent]
    done: set[str] = set()

    def expand(text: str) -> str:
        out = []
        for line in text.splitlines():
            m = re.match(r'\s*#\s*include\s*"([^"]+)"', line)
            if m and m.group(1) != "testlib.h":
                name = m.group(1)
                path = next((d / name for d in dirs if (d / name).exists()), None)
                if path is None:
                    raise ProblemError(f"{src.name}: #include \"{name}\" が見つかりません")
                if name not in done:
                    done.add(name)
                    body = re.sub(r"^\s*#\s*pragma\s+once\s*$", "", path.read_text(), flags=re.M)
                    out.append(f"// ---- {name} ここから（pe が展開） ----")
                    out.append(expand(body))
                    out.append(f"// ---- {name} ここまで ----")
                continue
            out.append(line)
        return "\n".join(out)

    return expand(src.read_text()) + "\n"


def lang_id(src: Path) -> str:
    return PY_LANG if src.suffix == ".py" else CPP_LANG


def to_yukicoder_markdown(text: str) -> str:
    """yukicoder 向けに問題文の Markdown を直す。

    コードブロック（```）は <pre><code> になり、その中の数式は表示されない（$N$ がそのまま出る）。
    yukicoder の他の問題と同じく、数式を含むコードブロック（入力形式など）は <pre> だけで書く。
    数式を含まないコードブロック（サンプル）はそのまま。
    """

    def repl(m: re.Match) -> str:
        body = m.group(2)
        if "$" not in body:
            return m.group(0)
        return f"{m.group(1)}<pre>{html.escape(body.rstrip(chr(10)), quote=False)}\n</pre>"

    return re.sub(r"(?m)^(\s*)```[^\n]*\n(.*?)^\s*```[ \t]*$", repl, text, flags=re.S)


@dataclass
class Export:
    root: Path
    cases: list[str]  # yukicoder 上のファイル名（in と out で同じ名前）
    payload: dict  # PATCH /edit に送る内容
    subtasks: list[dict]
    judge_code: tuple[str, str] | None  # (langId, source)
    validator: tuple[str, str] | None

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "cases": len(self.cases),
            "problem": {k: v for k, v in self.payload.items() if k != "markdown"},
            "subtasks": self.subtasks,
            "judge_code": self.judge_code[0] if self.judge_code else None,
            "validator": self.validator[0] if self.validator else None,
        }


def export(problem: Problem) -> Export:
    """build/yukicoder/ にアップロードする形を作る。pe gen が済んでいること。"""
    tests = sorted(problem.tests_dir.glob("*.in")) if problem.tests_dir.exists() else []
    if not tests:
        raise ProblemError("テストケースがありません。先に pe gen（または pe check）を実行してください")
    out = problem.build_dir / "yukicoder"
    if out.exists():
        shutil.rmtree(out)
    (out / "test_in").mkdir(parents=True)
    (out / "test_out").mkdir(parents=True)
    names = []
    for t in tests:
        ans = t.with_suffix(".out")
        if not ans.exists():
            raise ProblemError(f"{ans.name} がありません（pe gen をやり直してください）")
        name = f"{t.stem}.txt"
        if not re.fullmatch(r"[A-Za-z0-9._]+", name):
            raise ProblemError(f"{name} は yukicoder のファイル名に使えない文字を含みます")
        shutil.copyfile(t, out / "test_in" / name)
        shutil.copyfile(ans, out / "test_out" / name)
        names.append(name)

    statement = to_yukicoder_markdown(write_statement(problem).read_text())
    (out / "statement.md").write_text(statement)

    judge_type, src = problem.judge_source()
    payload: dict = {
        "title": problem.title,
        "timeLimitMs": round(problem.time_limit * 1000),
        "memoryLimit": problem.memory_limit,
        "judgeType": JUDGE_TYPE[judge_type],
        # 小数の誤差は生成した checker で判定するので、yukicoder の誤差設定は使わない
        # （API では誤差設定を変えられない。"-" にするのは通る）
        "epsMode": "-",
        "eps": "0.0",
        "html": "",
        "markdown": statement,
    }
    (out / "problem.json").write_text(json.dumps({k: v for k, v in payload.items() if k != "markdown"}, ensure_ascii=False, indent=2))

    # 小課題は group の番号（ファイル名の先頭の 2 桁）で指定する。
    # yukicoder はファイル名の最後の _ より前を _ で区切ったトークンで照合するため、
    # _ を含む group 名では一致しない。番号なら確実に一致する。
    group_index = {g.name: f"{i:02d}" for i, g in enumerate(problem.groups)}
    subtasks = [
        {"name": t.name, "prefixes": [group_index[g] for g in t.groups], "score": t.score} for t in problem.subtasks
    ]
    (out / "subtasks.json").write_text(json.dumps(subtasks, ensure_ascii=False, indent=2))

    judge_code = None
    if judge_type != "normal":
        if src is None:
            raise ProblemError(f"judge = {problem.judge} ですがジャッジのソースがありません")
        code = bundle_source(problem, src)
        (out / f"judge{src.suffix}").write_text(code)
        judge_code = (lang_id(src), code)
    validator = None
    if problem.validator is not None:
        code = bundle_source(problem, problem.validator)
        (out / f"validator{problem.validator.suffix}").write_text(code)
        validator = (lang_id(problem.validator), code)
    return Export(out, names, payload, subtasks, judge_code, validator)


# ---------------------------------------------------------------- API


class ApiError(ProblemError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, token: str, base: str | None = None):
        self.token = token
        self.base = (base or os.environ.get("YUKICODER_API") or DEFAULT_API).rstrip("/")

    def request(self, method: str, path: str, *, json_body=None, data: bytes | None = None, content_type=None):
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode()
            content_type = "application/json"
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                body = res.read()
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            hint = {401: "（トークンが正しいか、この問題のものか確認してください）", 403: "（この問題の編集権限がないか、入力が不正です）"}
            raise ApiError(f"{method} {path} が失敗しました: HTTP {e.code} {msg}{hint.get(e.code, '')}", e.code) from None
        except urllib.error.URLError as e:
            raise ApiError(f"{method} {path} に接続できません: {e.reason}") from None
        if not body:
            return None
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return body.decode(errors="replace")

    def upload_files(self, pid: int, which: str, files: list[Path]):
        boundary = uuid.uuid4().hex
        parts = []
        for f in files:
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="newfiles"; filename="{f.name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n".encode()
            )
            parts.append(f.read_bytes())
            parts.append(b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return self.request(
            "POST",
            f"/v1/problems/{pid}/file/{which}",
            data=b"".join(parts),
            content_type=f"multipart/form-data; boundary={boundary}",
        )


@dataclass
class UploadReport:
    ok: bool = True
    dry_run: bool = False
    actions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "dry_run": self.dry_run,
            "actions": self.actions,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _batches(files: list[Path]) -> list[list[Path]]:
    out, cur, size = [], [], 0
    for f in files:
        n = f.stat().st_size + 512
        if n > FILE_MAX_BYTES:
            raise ProblemError(
                f"{f.name} が大きすぎます（{n / 1e6:.1f} MB）。yukicoder の API は 1 回のアップロードが 20 MB まで"
                "（運営に連絡すれば上げられる場合がある）なので、ケースを小さくしてください"
            )
        if cur and size + n > BATCH_BYTES:
            out.append(cur)
            cur, size = [], 0
        cur.append(f)
        size += n
    if cur:
        out.append(cur)
    return out


def _upload_batch(client: Client, pid: int, which: str, batch: list[Path], rep: UploadReport) -> None:
    """batch を送る。大きすぎる（HTTP 413）なら半分に分けて送り直す。"""
    try:
        res = client.upload_files(pid, which, batch)
    except ApiError as e:
        if e.status == 413 and len(batch) > 1:
            mid = len(batch) // 2
            _upload_batch(client, pid, which, batch[:mid], rep)
            _upload_batch(client, pid, which, batch[mid:], rep)
            return
        raise
    saved = (res or {}).get("FileNames") if isinstance(res, dict) else None
    if saved is not None and sorted(saved) != sorted(f.name for f in batch):
        rep.errors.append(f"{which}: 保存されたファイル名が違います: {saved}")


def _sync_cases(client: Client, pid: int, ex: Export, state: dict, rep: UploadReport, dry: bool) -> None:
    """テストケースを差分だけ送る。

    yukicoder は保存時に内容を正規化することがあるので、送った内容のハッシュとサーバ側のハッシュの組を
    build/yukicoder_state.json に覚えておき、どちらも変わっていなければ送らない。
    """
    for which, sub in (("in", "test_in"), ("out", "test_out")):
        remote = {d["name"]: d["sha256"] for d in client.request("GET", f"/v1/problems/{pid}/file/{which}?detail=1") or []}
        known = state.setdefault(which, {})
        local = {f.name: f for f in sorted((ex.root / sub).iterdir())}
        send = []
        for name, f in local.items():
            sha = _sha(f)
            k = known.get(name)
            same = remote.get(name) == sha or (k and k["local"] == sha and k["remote"] == remote.get(name))
            if not same:
                send.append(f)
        extra = sorted(set(remote) - set(local))
        if send:
            rep.actions.append(f"{which}: {len(send)} ファイルを送る（全 {len(local)}）")
        if extra:
            rep.actions.append(f"{which}: 手元にない {len(extra)} ファイルを消す（{', '.join(extra[:5])}{' ...' if len(extra) > 5 else ''}）")
        if dry:
            continue
        for name in extra:
            client.request("DELETE", f"/v1/problems/{pid}/file/{which}/{name}")
        for batch in _batches(send):
            _upload_batch(client, pid, which, batch, rep)
        after = {d["name"]: d["sha256"] for d in client.request("GET", f"/v1/problems/{pid}/file/{which}?detail=1") or []}
        known.clear()
        for name, f in local.items():
            if name not in after:
                rep.errors.append(f"{which}/{name} がサーバにありません")
            else:
                known[name] = {"local": _sha(f), "remote": after[name]}


def _wait(client: Client, path: str, done, timeout: float, interval: float):
    end = time.monotonic() + timeout
    while True:
        res = client.request("GET", path)
        if done(res):
            return res
        if time.monotonic() > end:
            return None
        time.sleep(interval)


def upload(
    problem: Problem,
    token: str,
    *,
    dry_run: bool = False,
    wait: bool = True,
    timeout: float = 300,
    interval: float = 3,
) -> UploadReport:
    pid = problem.yukicoder_id
    if not pid:
        raise ProblemError("problem.toml の [yukicoder] problem_id が設定されていません（Web UI で問題を作ってから書く）")
    ex = export(problem)
    client = Client(token)
    rep = UploadReport(dry_run=dry_run)
    state_path = problem.build_dir / "yukicoder_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if state.get("problem_id") != pid:
        state = {"problem_id": pid}

    if problem.ai_models:
        # 既にある名前は消さずに追記する（他の人やモデルの記録を消さないため）
        cur = (client.request("GET", f"/v1/problems/{pid}/edit") or {}).get("aiReviewModels") or []
        merged = cur + [m for m in problem.ai_models if m not in cur]
        if merged != cur:
            ex.payload["aiReviewModels"] = merged[:20]
    rep.actions.append(f"問題の設定と問題文を更新する（{', '.join(k for k in ex.payload if k not in ('html',))}）")
    if not dry_run:
        res = client.request("PATCH", f"/v1/problems/{pid}/edit", json_body=ex.payload)
        if isinstance(res, dict) and res.get("Message") and "保存" not in res["Message"]:
            rep.warnings.append(f"問題の更新: {res['Message']}")
        if isinstance(res, dict) and res.get("Ignored"):
            rep.warnings.append(f"無視されたキー: {res['Ignored']}")

    _sync_cases(client, pid, ex, state, rep, dry_run)

    rep.actions.append(f"小課題を設定する（{len(ex.subtasks)} 件）")
    if not dry_run:
        res = client.request("PUT", f"/v1/problems/{pid}/subtask", json_body={"subtasks": ex.subtasks})
        if isinstance(res, dict) and res.get("Warning"):
            rep.warnings.append(f"小課題: {res['Warning']}")

    # 送り直したもの（kind → 送る直前の GET の結果）。送った直後の GET は古い結果を返すことがあるので、待つときに使う
    replaced: dict[str, dict] = {}
    for label, kind, code in (("ジャッジコード", "code", ex.judge_code), ("validator", "validator", ex.validator)):
        cur = client.request("GET", f"/v1/problems/{pid}/{kind}") or {}
        if not code:
            # 手元にないものがサーバに残っていれば消す（例: リアクティブから通常のジャッジに変えたとき）
            if cur.get("source"):
                rep.actions.append(f"サーバに残っている{label}を消す")
                if not dry_run:
                    client.request("PUT", f"/v1/problems/{pid}/{kind}", json_body={"langId": "", "source": ""})
            continue
        if cur.get("langId") == code[0] and cur.get("source") == code[1]:
            continue
        rep.actions.append(f"{label}を送る（{code[0]}）")
        if not dry_run:
            client.request("PUT", f"/v1/problems/{pid}/{kind}", json_body={"langId": code[0], "source": code[1]})
            replaced[kind] = cur

    if not dry_run:
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2))

    if dry_run or not wait:
        rep.ok = not rep.errors
        return rep

    busy = ("WJ", "Pending", "Judge", "WJ_PURE")
    if ex.judge_code:
        if "code" in replaced:
            # 送った直後は前のコードの結果が返ることがある（2026-12-16 に validator で起きた）。
            # コンパイル中（busy）を一度見てから、終わった結果を使う。ジャッジコードの結果には時刻がないので、
            # 速く終わって busy を見逃した場合に備えて、一定時間 busy が見えなければその時点の結果を使う。
            seen = {"busy": False, "start": time.monotonic()}

            def compiled(r):
                if r.get("status") in busy:
                    seen["busy"] = True
                    return False
                return seen["busy"] or time.monotonic() - seen["start"] > STALE_GRACE

            res = _wait(client, f"/v1/problems/{pid}/code", compiled, timeout, interval)
            if res is not None and not seen["busy"]:
                rep.warnings.append("ジャッジコードのコンパイル中の状態を確認できませんでした。結果が古い可能性があります")
        else:
            res = _wait(client, f"/v1/problems/{pid}/code", lambda r: r.get("status") not in busy, timeout, interval)
        if res is None:
            rep.warnings.append("ジャッジコードのコンパイル結果を待ちきれませんでした")
        elif res.get("status") != "AC":
            rep.errors.append(f"ジャッジコードのコンパイルが失敗しました（{res.get('status')}）: {res.get('compileMessage', '')[:1000]}")
    if ex.validator:

        # validator を送り直したときは、送る前の結果（latestCheck）より新しい結果を待つ。
        # 送った直後の GET は、前の validator の結果（latestCheck > testCaseLatest を満たす）を返すことがある
        before = int((replaced.get("validator") or {}).get("latestCheck") or 0)

        def validated(r):
            latest = int(r.get("latestCheck") or 0)
            return r.get("status") not in busy and latest > int(r.get("testCaseLatest") or 0) and latest > before

        res = _wait(client, f"/v1/problems/{pid}/validator", validated, timeout, interval)
        if res is None:
            rep.warnings.append("yukicoder 上の validator の結果を待ちきれませんでした")
        elif res.get("status") != "AC":
            bad = [c["name"] for c in res.get("cases") or [] if c.get("status") != "AC"]
            msg = res.get("compileMessage", "")[:1000]
            rep.errors.append(
                f"yukicoder 上の validator が {res.get('status')} です"
                + (f"（通らないケース: {', '.join(bad[:10])}）" if bad else "")
                + (f": {msg}" if msg and res.get("status") == "CE" else "")
            )
    rep.ok = not rep.errors
    return rep
