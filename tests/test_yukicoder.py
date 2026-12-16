"""yukicoder API の偽サーバを立てて pe upload を確かめる。"""

import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from pe.cli import main
from pe.yukicoder import bundle_source, to_yukicoder_markdown
from pe.problem import load_problem

from test_e2e import contest, fast, new  # noqa: F401  (fixture)


class FakeYukicoder:
    """テストケース・問題・小課題・ジャッジコード・validator だけを持つ偽サーバ。

    本物と同じく保存時に内容を正規化する（ここでは改行を CRLF にする）。
    """

    def __init__(self):
        self.files = {"in": {}, "out": {}}
        self.problem = {}
        self.subtasks = None
        self.code = {"langId": "", "source": "", "status": ""}
        self.validator = {"langId": "", "source": "", "status": "", "latestCheck": 0, "testCaseLatest": 0}
        self.log = []

    def touch(self):
        self.validator["testCaseLatest"] = time.time_ns()


def make_handler(state: FakeYukicoder, token: str):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n)

        def _route(self, method):
            state.log.append((method, self.path))
            if self.headers.get("Authorization") != f"Bearer {token}":
                return self._send(401, {"error": "トークンが正しくありません"})
            m = re.fullmatch(r"/api/v1/problems/123/(.*)", self.path)
            if not m:
                return self._send(404, {"Message": "指定した問題は存在しません"})
            rest = m.group(1)
            if (fm := re.fullmatch(r"file/(in|out)(\?detail=1)?", rest)) and method == "GET":
                files = state.files[fm.group(1)]
                return self._send(
                    200,
                    [{"name": k, "size": len(v), "sha256": hashlib.sha256(v).hexdigest()} for k, v in sorted(files.items())],
                )
            if (fm := re.fullmatch(r"file/(in|out)", rest)) and method == "POST":
                body = self._body()
                boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
                names = []
                for part in body.split(b"--" + boundary)[1:-1]:
                    head, content = part.split(b"\r\n\r\n", 1)
                    name = re.search(rb'filename="([^"]+)"', head).group(1).decode()
                    content = content[:-2].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                    state.files[fm.group(1)][name] = content
                    names.append(name)
                state.touch()
                return self._send(200, {"FileNames": names})
            if (fm := re.fullmatch(r"file/(in|out)/(.+)", rest)) and method == "DELETE":
                state.files[fm.group(1)].pop(fm.group(2), None)
                state.touch()
                return self._send(200, {})
            if rest == "edit" and method == "GET":
                return self._send(200, {"aiReviewModels": state.problem.get("aiReviewModels", ["someone-else"])})
            if rest == "edit" and method == "PATCH":
                state.problem.update(json.loads(self._body()))
                return self._send(200, {"Message": "保存されました。"})
            if rest == "subtask" and method == "PUT":
                state.subtasks = json.loads(self._body())["subtasks"]
                return self._send(200, {})
            if rest in ("code", "validator"):
                target = state.code if rest == "code" else state.validator
                if method == "GET":
                    # 本物はテストケースの変更から 10 秒後に validator を自動で走らせる。ここではすぐ終わったことにする
                    if rest == "validator" and target["source"] and target["testCaseLatest"] >= target["latestCheck"]:
                        target["latestCheck"] = time.time_ns() + 1
                    return self._send(200, target)
                if method == "PUT":
                    target.update(json.loads(self._body()))
                    target["status"] = "AC"
                    if rest == "validator":
                        target["latestCheck"] = time.time_ns() + 1
                    return self._send(200, {"status": "WJ"})
            return self._send(404, {"Message": "not found"})

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PUT(self):
            self._route("PUT")

        def do_PATCH(self):
            self._route("PATCH")

        def do_DELETE(self):
            self._route("DELETE")

    return H


@pytest.fixture
def server(monkeypatch):
    state = FakeYukicoder()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state, "secret"))
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    monkeypatch.setenv("YUKICODER_API", f"http://127.0.0.1:{srv.server_address[1]}/api")
    monkeypatch.setenv("YUKICODER_TOKEN", "secret")
    yield state
    srv.shutdown()


def upload(p: Path, capsys, *extra) -> dict:
    code = main(["upload", "-C", str(p), "--json", "-j", "4", *extra])
    out = json.loads(capsys.readouterr().out)
    assert (code == 0) == out["ok"], out
    return out


def test_upload_and_resync(contest, server, monkeypatch, capsys):
    p = new(contest, "up", "special", monkeypatch, capsys)
    fast(p)
    toml = (p / "problem.toml").read_text().replace("problem_id = 0", "problem_id = 123")
    toml = toml.replace("ai_models = []", 'ai_models = ["claude-opus-5-5"]')
    toml = toml.replace(
        "[solutions]\n",
        '[[subtask]]\nname = "part"\nscore = 40\ngroups = ["small"]\n\n'
        '[[subtask]]\nname = "full"\nscore = 60\ngroups = ["small", "large", "max", "max_min", "edge"]\n\n[solutions]\n',
    )
    (p / "problem.toml").write_text(toml)
    st = (p / "statement" / "main.md").read_text()
    (p / "statement" / "main.md").write_text(st.replace("### 入力\n", "### 小課題\n\n{{ subtask_list }}\n\n### 入力\n"))

    # dry-run はサーバを変えない
    out = upload(p, capsys, "--dry-run")
    assert out["dry_run"] and server.files["in"] == {} and server.problem == {}

    out = upload(p, capsys)
    assert out["ok"], out
    assert len(server.files["in"]) == len(server.files["out"]) == 13
    assert "00_sample_01.txt" in server.files["out"]
    assert server.problem["timeLimitMs"] == 2000 and server.problem["judgeType"] == 1
    assert server.problem["html"] == "" and "### 問題文" in server.problem["markdown"]
    assert server.subtasks == [
        {"name": "part", "prefixes": ["01"], "score": 40},
        {"name": "full", "prefixes": ["01", "02", "03", "04", "05"], "score": 60},
    ]
    assert server.problem["aiReviewModels"] == ["someone-else", "claude-opus-5-5"]
    assert server.code["langId"] == "cpp23_gnu"
    assert '#include "yukicoder.h"' not in server.code["source"]
    assert "registerYukicoderChecker" in server.code["source"] and "constexpr long long N_MAX" in server.code["source"]

    # 2 回目: サーバが内容を正規化していても、変わっていなければ送らない
    server.log.clear()
    out = upload(p, capsys, "--skip-check")
    assert not any("ファイルを送る" in a for a in out["actions"]), out
    assert not any(m == "POST" for m, _ in server.log)
    assert not any("を送る（cpp23_gnu）" in a for a in out["actions"])

    # group を減らすと、サーバの余分なファイルを消す
    ts = (p / "testset.toml").read_text().replace("count = 3", "count = 1")
    (p / "testset.toml").write_text(ts)
    out = upload(p, capsys)
    assert any("消す" in a for a in out["actions"])
    assert out["warnings"] == [], out
    assert len(server.files["in"]) == 11

    # 通常のジャッジに変えると、サーバのジャッジコードを消す
    (p / "problem.toml").write_text((p / "problem.toml").read_text().replace('judge = "special"', 'judge = "normal"'))
    (p / "checker.cpp").unlink()
    out = upload(p, capsys)
    assert any("ジャッジコードを消す" in a for a in out["actions"])
    assert server.code["source"] == ""


def test_upload_errors(contest, server, monkeypatch, capsys):
    p = new(contest, "e", "normal", monkeypatch, capsys)
    fast(p)
    assert main(["upload", "-C", str(p), "--json", "--skip-check"]) == 1
    assert "problem_id" in json.loads(capsys.readouterr().out)["error"]
    (p / "problem.toml").write_text((p / "problem.toml").read_text().replace("problem_id = 0", "problem_id = 123"))
    monkeypatch.setenv("YUKICODER_TOKEN", "wrong")
    assert main(["check", "-C", str(p)]) == 0
    capsys.readouterr()
    assert main(["upload", "-C", str(p), "--json", "--skip-check"]) == 1
    assert "401" in json.loads(capsys.readouterr().out)["error"]


def test_bundle_source(contest, monkeypatch, capsys):
    p = new(contest, "b", "reactive", monkeypatch, capsys)
    src = bundle_source(load_problem(p), p / "interactor.cpp")
    assert '#include "testlib.h"' in src
    assert '#include "yukicoder.h"' not in src and '#include "constraints.h"' not in src
    assert "constexpr long long Q_MAX = 30LL;" in src


def test_input_format_becomes_pre():
    md = "入力は以下の形式です。\n\n```\n$N$\n$A_1$ $\\dots$ $A_N$ $x < y$\n```\n\n### 入力例 1\n\n```\n3\n1 2 3\n```\n"
    got = to_yukicoder_markdown(md)
    assert "<pre>$N$\n$A_1$ $\\dots$ $A_N$ $x &lt; y$\n</pre>" in got
    assert "```\n3\n1 2 3\n```" in got  # サンプルはそのまま
