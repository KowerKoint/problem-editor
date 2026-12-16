"""pe run: すべての解をすべてのケースで動かし、期待判定と合うかを確かめる。"""

from __future__ import annotations

import json
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .execute import Limits
from .judge import CaseResult, judge_case
from .lang import compile_all, compile_source
from .problem import Problem, ProblemError, Solution, Subtask

SEVERITY = ["AC", "WA", "RE", "MLE", "TLE", "JF"]


def case_group(case: str) -> str:
    """テストのファイル名 <番号>_<group>_<連番> から group 名を取り出す。"""
    m = re.fullmatch(r"\d+_(.+)_\d+", case)
    return m.group(1) if m else ""


@dataclass
class SolutionReport:
    solution: Solution
    subtasks: list[Subtask] = field(default_factory=list)
    cases: list[CaseResult] = field(default_factory=list)
    compile_error: str | None = None

    def subtask_results(self) -> list[dict]:
        out = []
        for t in self.subtasks:
            cs = [c for c in self.cases if case_group(c.case) in t.groups]
            failed = [c for c in cs if c.verdict != "AC"]
            out.append(
                {
                    "name": t.name,
                    "score": t.score,
                    "passed": not failed and self.compile_error is None,
                    "verdicts": sorted({c.verdict for c in failed}),
                }
            )
        return out

    @property
    def score(self) -> int | None:
        if not self.subtasks:
            return None
        return sum(r["score"] for r in self.subtask_results() if r["passed"])

    @property
    def counts(self) -> dict[str, int]:
        d: dict[str, int] = {}
        for c in self.cases:
            d[c.verdict] = d.get(c.verdict, 0) + 1
        return d

    @property
    def max_time(self) -> float:
        return max((c.time for c in self.cases), default=0.0)

    @property
    def max_memory(self) -> float:
        return max((c.memory for c in self.cases), default=0.0)

    @property
    def problems(self) -> list[str]:
        """期待どおりでない点。空なら OK。"""
        if self.compile_error is not None:
            return ["コンパイルエラー"]
        out = []
        jf = [c.case for c in self.cases if c.verdict == "JF"]
        if jf:
            out.append(f"ジャッジが失敗したケースがあります: {', '.join(jf)}")
        if self.solution.expected_score is not None:
            if self.score != self.solution.expected_score:
                detail = ", ".join(
                    f"{r['name']}={'OK' if r['passed'] else '/'.join(r['verdicts'])}" for r in self.subtask_results()
                )
                out.append(f"{self.solution.expected_score} 点の想定ですが {self.score} 点です（{detail}）")
        elif self.solution.should_pass:
            bad = [f"{c.case}={c.verdict}" for c in self.cases if c.verdict != "AC"]
            if bad:
                out.append(f"AC 想定ですが落ちています: {', '.join(bad[:10])}{' ...' if len(bad) > 10 else ''}")
        else:
            failed = [c for c in self.cases if c.verdict not in ("AC", "JF")]
            if not failed:
                out.append(f"{'/'.join(self.solution.expected)} 想定ですが、すべて AC です（落とすケースが足りません）")
            unexpected = [f"{c.case}={c.verdict}" for c in failed if c.verdict not in self.solution.expected]
            if unexpected:
                out.append(
                    f"想定していない判定があります（期待: {'/'.join(self.solution.expected)}）: {', '.join(unexpected[:10])}"
                )
        return out

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict:
        return {
            "solution": self.solution.name,
            "expected": self.solution.expected,
            "expected_score": self.solution.expected_score,
            "score": self.score,
            "subtasks": self.subtask_results() if self.subtasks else None,
            "ok": self.ok,
            "problems": self.problems,
            "counts": self.counts,
            "max_time": round(self.max_time, 3),
            "max_memory": round(self.max_memory, 1),
            "compile_error": self.compile_error,
            "cases": [c.to_dict() for c in self.cases],
        }


@dataclass
class RunReport:
    solutions: list[SolutionReport]
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.solutions)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "warnings": self.warnings, "solutions": [s.to_dict() for s in self.solutions]}


def default_jobs() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def run_solutions(problem: Problem, names: list[str] | None = None, jobs: int | None = None) -> RunReport:
    tests = problem.tests_dir
    cases = sorted(tests.glob("*.in")) if tests.exists() else []
    if not cases:
        raise ProblemError("テストケースがありません。先に pe gen を実行してください")
    missing = [c.name for c in cases if not c.with_suffix(".out").exists()]
    if missing:
        raise ProblemError(f"出力ファイルがないケースがあります（pe gen をやり直してください）: {', '.join(missing[:5])}")

    sols = [problem.solution(n) for n in names] if names else problem.solutions
    judge_type, judge_src = problem.judge_source()
    compile_all(problem, ([judge_src] if judge_src else []) + [s.path for s in sols], jobs)
    checker_cmd = None
    if judge_type != "normal":
        if judge_src is None:
            name = "checker.cpp" if judge_type == "special" else "interactor.cpp"
            raise ProblemError(f"judge = {problem.judge} ですが {name} がありません")
        checker_cmd = compile_source(problem, judge_src)

    limits = Limits(time=problem.time_limit, memory=problem.memory_limit)
    reports = []
    compiled: dict[str, list[str]] = {}
    for s in sols:
        rep = SolutionReport(s, problem.subtasks)
        try:
            compiled[s.name] = compile_source(problem, s.path)
        except Exception as e:  # CompileError
            rep.compile_error = getattr(e, "log", str(e))[-2000:]
        reports.append(rep)

    results_root = problem.build_dir / "results"
    tasks = []
    for rep in reports:
        if rep.compile_error is not None:
            continue
        wd = results_root / rep.solution.path.stem
        if wd.exists():
            shutil.rmtree(wd)
        wd.mkdir(parents=True)
        for c in cases:
            tasks.append((rep, c, wd))

    def work(t):
        rep, c, wd = t
        return rep, judge_case(
            judge_type=judge_type,
            sol_cmd=compiled[rep.solution.name],
            sol_src=rep.solution.path,
            case_in=c,
            case_ans=c.with_suffix(".out"),
            workdir=wd,
            limits=limits,
            eps=problem.eps,
            checker_cmd=checker_cmd,
        )

    with ThreadPoolExecutor(max_workers=jobs or default_jobs()) as ex:
        for rep, res in ex.map(work, tasks):
            rep.cases.append(res)

    report = RunReport(reports)
    for rep in reports:
        if rep.solution.should_pass and rep.max_time > problem.time_limit / 2:
            report.warnings.append(
                f"{rep.solution.name}: 最大 {rep.max_time:.2f} 秒で、時間制限 {problem.time_limit} 秒の半分を超えています"
            )
        if rep.solution.should_pass and rep.max_memory > problem.memory_limit / 2:
            report.warnings.append(f"{rep.solution.name}: 最大 {rep.max_memory:.0f} MiB で、メモリ制限の半分を超えています")
    (problem.build_dir / "results.json").write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return report
