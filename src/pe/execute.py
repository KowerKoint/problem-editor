"""プロセスの実行と、時間・メモリ（最大 RSS）の計測。

- 時間は CPU 時間（user + sys）で判定する。並列実行しても実時間ほどぶれないため。
- メモリは wait4 の ru_maxrss（最大 RSS）で測る。上限はかけず、ML の数倍を超えたら
  手元のマシンを守るために止める（安全弁）。
- Python から直接 fork すると Python 自身のメモリが最大 RSS に混ざるので、
  計測は小さな C++ のヘルパ（assets/runner/runner.cpp）が行う。
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

MEMORY_VALVE_FACTOR = 4  # ML の何倍で止めるか


@dataclass
class Limits:
    time: float  # 秒（判定用）
    memory: int  # MiB（判定用）

    @property
    def hard_wall(self) -> float:
        return self.time * 2 + 1.0

    @property
    def hard_cpu(self) -> int:
        return int(self.time * 2) + 2

    @property
    def memory_valve_kib(self) -> int:
        return self.memory * MEMORY_VALVE_FACTOR * 1024


@dataclass
class RunResult:
    returncode: int | None  # 正常終了ならその値、シグナルで死んだら None
    signal: int | None
    time: float  # CPU 秒
    wall: float
    memory: float  # MiB（最大 RSS）
    killed: str | None = None  # "time" / "memory"（安全弁で止めた場合）

    @property
    def exited_normally(self) -> bool:
        return self.returncode == 0

    def to_dict(self) -> dict:
        return {
            "returncode": self.returncode,
            "signal": signal.Signals(self.signal).name if self.signal else None,
            "time": round(self.time, 3),
            "wall": round(self.wall, 3),
            "memory": round(self.memory, 1),
            "killed": self.killed,
        }


_runner_lock = threading.Lock()
_runner_path: Path | None = None


def runner_binary() -> Path:
    """計測ヘルパをコンパイルして ~/.cache/problem-editor に置く。"""
    global _runner_path
    with _runner_lock:
        if _runner_path is not None:
            return _runner_path
        src = Path(str(resources.files("pe") / "assets" / "runner" / "runner.cpp"))
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
        cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "problem-editor"
        out = cache / f"runner-{digest}"
        if not out.exists():
            cache.mkdir(parents=True, exist_ok=True)
            tmp = cache / f"runner-{digest}.{os.getpid()}.tmp"
            r = subprocess.run(["g++", "-O2", "-o", str(tmp), str(src)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"計測ヘルパのコンパイルに失敗しました:\n{r.stderr}")
            tmp.rename(out)
        _runner_path = out
        return out


def _start(cmd, limits: Limits, stdin, stdout, stderr, cwd) -> tuple[subprocess.Popen, Path]:
    fd, result = tempfile.mkstemp(prefix="pe-run-", suffix=".json")
    os.close(fd)
    argv = [
        str(runner_binary()),
        result,
        str(limits.hard_wall),
        str(limits.hard_cpu),
        str(limits.memory_valve_kib),
        "--",
        *cmd,
    ]
    p = subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=stderr, cwd=cwd, process_group=0)
    return p, Path(result)


def _finish(p: subprocess.Popen, result: Path, limits: Limits) -> RunResult:
    try:
        p.wait(timeout=limits.hard_wall + 10)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    try:
        d = json.loads(result.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        d = {"exit": -1, "signal": signal.SIGKILL, "cpu": 0.0, "wall": limits.hard_wall, "maxrss_kib": 0, "killed": "time"}
    finally:
        result.unlink(missing_ok=True)
    if d["exit"] == 127 and not d["signal"]:
        pass  # exec 失敗。RE として扱われる
    return RunResult(
        returncode=None if d["signal"] else d["exit"],
        signal=d["signal"] or None,
        time=d["cpu"],
        wall=d["wall"],
        memory=d["maxrss_kib"] / 1024,
        killed=d["killed"],
    )


def _open(path: Path | None, mode: str):
    return open(path, mode) if path else subprocess.DEVNULL


def _close(*fs):
    for f in fs:
        if hasattr(f, "close"):
            f.close()


def run(
    cmd: list[str],
    limits: Limits,
    stdin: Path | None,
    stdout: Path | None,
    stderr: Path | None,
    cwd: Path | None = None,
) -> RunResult:
    fin, fout, ferr = _open(stdin, "rb"), _open(stdout, "wb"), _open(stderr, "wb")
    try:
        p, result = _start(cmd, limits, fin, fout, ferr, cwd)
    finally:
        _close(fin, fout, ferr)
    return _finish(p, result, limits)


def run_interactive(
    sol_cmd: list[str],
    sol_limits: Limits,
    judge_cmd: list[str],
    judge_limits: Limits,
    sol_stderr: Path | None,
    judge_stderr: Path | None,
    cwd: Path | None = None,
) -> tuple[RunResult, RunResult]:
    """解と judge を双方向のパイプでつないで実行する（yukicoder のリアクティブと同じ形）。

    judge の stdout → 解の stdin、解の stdout → judge の stdin。

    yukicoder では、judge が先に終了したあとに解が書き込んでもエラー（EPIPE / SIGPIPE）にならない
    （https://yukicoder.me/wiki/reactive）。そのため judge の終了後も解が止まらなければ TLE になる。
    手元でも同じになるよう、judge が終わったら解の出力を読み捨て続ける。
    """
    s2j_r, s2j_w = os.pipe()
    j2s_r, j2s_w = os.pipe()
    drain_fd = os.dup(s2j_r)
    serr, jerr = _open(sol_stderr, "wb"), _open(judge_stderr, "wb")
    try:
        sp, sres = _start(sol_cmd, sol_limits, j2s_r, s2j_w, serr, cwd)
        jp, jres = _start(judge_cmd, judge_limits, s2j_r, j2s_w, jerr, cwd)
    finally:
        for fd in (s2j_r, s2j_w, j2s_r, j2s_w):
            os.close(fd)
        _close(serr, jerr)

    judge_result: list[RunResult] = []

    def judge_then_drain():
        judge_result.append(_finish(jp, jres, judge_limits))
        try:
            while os.read(drain_fd, 1 << 16):
                pass
        finally:
            os.close(drain_fd)

    t = threading.Thread(target=judge_then_drain, daemon=True)
    t.start()
    s = _finish(sp, sres, sol_limits)
    t.join()
    return s, judge_result[0]
