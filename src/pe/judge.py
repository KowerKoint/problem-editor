"""1 ケースの判定。

yukicoder と同じ呼び方でジャッジを起動する:
    judge <入力> <想定出力> <提出コード> <スコアファイル>   （提出の出力は stdin）
"""

from __future__ import annotations

import math
import signal
from dataclasses import dataclass, field
from pathlib import Path

from .execute import Limits, RunResult, run, run_interactive

TESTLIB_FAIL = 3  # testlib の _fail（ジャッジ自身の誤り）


@dataclass
class CaseResult:
    case: str
    verdict: str  # AC / WA / TLE / MLE / RE / JF（ジャッジの失敗）
    time: float
    memory: float
    message: str = ""
    run: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = {"case": self.case, "verdict": self.verdict, "time": round(self.time, 3), "memory": round(self.memory, 1)}
        if self.message:
            d["message"] = self.message
        return d


def compare_tokens(out: Path, ans: Path, eps: float | None) -> tuple[bool, str]:
    """空白区切りのトークンを比べる。eps があれば数値は絶対誤差か相対誤差で比べる。"""
    try:
        a = out.read_bytes().split()
    except FileNotFoundError:
        a = []
    b = ans.read_bytes().split()
    if len(a) != len(b):
        return False, f"トークン数が違います（出力 {len(a)} / 想定 {len(b)}）"
    for i, (x, y) in enumerate(zip(a, b)):
        if x == y:
            continue
        if eps is not None:
            try:
                fx, fy = float(x), float(y)
            except ValueError:
                pass
            else:
                if math.isfinite(fx) and abs(fx - fy) <= eps * max(1.0, abs(fy)):
                    continue
        return False, f"{i + 1} 番目のトークンが違います（出力 {x[:30]!r} / 想定 {y[:30]!r}）"
    return True, ""


def _resource_verdict(r: RunResult, limits: Limits) -> str | None:
    if r.killed == "time" or r.time > limits.time:
        return "TLE"
    if r.killed == "memory" or r.memory > limits.memory:
        return "MLE"
    if r.signal == signal.SIGXCPU:
        return "TLE"
    return None


def _tail(path: Path, n: int = 400) -> str:
    try:
        return path.read_text(errors="replace").strip()[-n:]
    except FileNotFoundError:
        return ""


def judge_case(
    *,
    judge_type: str,
    sol_cmd: list[str],
    sol_src: Path,
    case_in: Path,
    case_ans: Path,
    workdir: Path,
    limits: Limits,
    eps: float | None,
    checker_cmd: list[str] | None,
) -> CaseResult:
    """解を 1 ケースで動かして判定する。出力などは workdir/<case>.* に残す。"""
    name = case_in.stem
    out = workdir / f"{name}.out"
    err = workdir / f"{name}.err"
    score = workdir / f"{name}.score"
    jerr = workdir / f"{name}.judge.err"
    judge_limits = Limits(time=max(limits.time * 2, 10.0), memory=2048)

    if judge_type == "reactive":
        assert checker_cmd is not None
        jcmd = [*checker_cmd, str(case_in), str(case_ans), str(sol_src), str(score)]
        r, j = run_interactive(sol_cmd, limits, jcmd, judge_limits, err, jerr)
        v = _resource_verdict(r, limits)
        if v:
            return CaseResult(name, v, r.time, r.memory, run=r.to_dict())
        if j.returncode == TESTLIB_FAIL or j.signal or j.killed:
            return CaseResult(name, "JF", r.time, r.memory, f"judge が異常終了しました: {_tail(jerr)}", r.to_dict())
        # judge が先に WA で終わると、解が SIGPIPE で死ぬことがある。それは RE にしない。
        if not r.exited_normally and r.signal != signal.SIGPIPE:
            return CaseResult(name, "RE", r.time, r.memory, _tail(err), r.to_dict())
        if j.returncode != 0:
            return CaseResult(name, "WA", r.time, r.memory, _tail(jerr), r.to_dict())
        return CaseResult(name, "AC", r.time, r.memory, run=r.to_dict())

    r = run(sol_cmd, limits, case_in, out, err)
    v = _resource_verdict(r, limits)
    if v:
        return CaseResult(name, v, r.time, r.memory, run=r.to_dict())
    if not r.exited_normally:
        return CaseResult(name, "RE", r.time, r.memory, _tail(err), r.to_dict())

    if judge_type == "special":
        assert checker_cmd is not None
        jcmd = [*checker_cmd, str(case_in), str(case_ans), str(sol_src), str(score)]
        j = run(jcmd, judge_limits, out, None, jerr)
        if j.returncode == TESTLIB_FAIL or j.signal or j.killed:
            return CaseResult(name, "JF", r.time, r.memory, f"checker が異常終了しました: {_tail(jerr)}", r.to_dict())
        if j.returncode != 0:
            return CaseResult(name, "WA", r.time, r.memory, _tail(jerr), r.to_dict())
        return CaseResult(name, "AC", r.time, r.memory, run=r.to_dict())

    ok, msg = compare_tokens(out, case_ans, eps)
    return CaseResult(name, "AC" if ok else "WA", r.time, r.memory, msg, r.to_dict())
