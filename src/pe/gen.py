"""pe gen: テストケースの生成、validator での検査、想定解による出力の作成。"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .execute import Limits, run
from .lang import compile_all, compile_source
from .problem import SOURCE_EXTS, Problem, ProblemError


@dataclass
class Case:
    name: str  # 拡張子なし。yukicoder のファイル名規則（A-Za-z0-9._）に収まる
    group: str
    source: str  # どう作ったか（manual/xxx.in, gen/random 3 -n 10 など）
    sample: bool
    valid: bool | None = None
    validator_message: str = ""
    duplicate_of: str | None = None
    subtasks: list[str] = field(default_factory=list)  # このケースが属する小課題
    satisfies: list[str] = field(default_factory=list)  # このケースが制約を満たす小課題（validator --group で判定）

    def to_dict(self) -> dict:
        d = {"name": self.name, "group": self.group, "source": self.source, "sample": self.sample, "valid": self.valid}
        if self.subtasks or self.satisfies:
            d["subtasks"] = self.subtasks
            d["satisfies"] = self.satisfies
        if self.validator_message:
            d["validator_message"] = self.validator_message
        if self.duplicate_of:
            d["duplicate_of"] = self.duplicate_of
        return d


@dataclass
class GenReport:
    ok: bool
    cases: list[Case] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "cases": [c.to_dict() for c in self.cases],
        }


def _find_gen(problem: Problem, name: str) -> Path:
    p = problem.root / "gen" / name
    if p.suffix in SOURCE_EXTS and p.exists():
        return p
    for ext in SOURCE_EXTS:
        q = problem.root / "gen" / f"{name}{ext}"
        if q.exists():
            return q
    raise ProblemError(f"ジェネレータ gen/{name} がありません")


def problem_sources(problem: Problem) -> list[Path]:
    """問題で使うソースすべて（ジェネレータ、validator、ジャッジ、解）。"""
    srcs: list[Path] = []
    for g in problem.groups:
        if g.gen:
            try:
                srcs.append(_find_gen(problem, g.gen))
            except ProblemError:
                pass
    if problem.validator is not None:
        srcs.append(problem.validator)
    try:
        _, judge = problem.judge_source()
        if judge is not None:
            srcs.append(judge)
    except ProblemError:
        pass
    srcs += [s.path for s in problem.solutions]
    return srcs


def generate(problem: Problem) -> GenReport:
    rep = GenReport(ok=True)
    tests = problem.tests_dir
    if tests.exists():
        shutil.rmtree(tests)
    tests.mkdir(parents=True)
    logs = problem.build_dir / "gen_logs"
    if logs.exists():
        shutil.rmtree(logs)
    logs.mkdir(parents=True)

    # 使うソースを先に並列でコンパイルしておく（続けて pe run で使う解とジャッジも含める）
    compile_all(problem, problem_sources(problem))

    gen_limits = Limits(time=10.0, memory=2048)
    for gi, g in enumerate(problem.groups):
        prefix = f"{gi:02d}_{g.name}"
        if g.manual:
            files: list[Path] = []
            for pat in g.manual:
                matched = sorted((problem.root / "manual").glob(pat))
                if not matched:
                    rep.errors.append(f"group {g.name}: manual/{pat} に一致するファイルがありません")
                files.extend(matched)
            for k, f in enumerate(files, 1):
                name = f"{prefix}_{k:02d}"
                shutil.copyfile(f, tests / f"{name}.in")
                rep.cases.append(Case(name, g.name, f"manual/{f.name}", g.name == "sample"))
        else:
            cmd = compile_source(problem, _find_gen(problem, g.gen))
            for k in range(1, g.count + 1):
                name = f"{prefix}_{k:02d}"
                args = [str(k), *g.args]  # 第 1 引数はケース番号（testlib の乱数の種にもなる）
                r = run(cmd + args, gen_limits, None, tests / f"{name}.in", logs / f"{name}.gen.err")
                source = f"gen/{g.gen} {' '.join(args)}"
                if not r.exited_normally:
                    rep.errors.append(f"{name}: ジェネレータが失敗しました（{source}）")
                rep.cases.append(Case(name, g.name, source, g.name == "sample"))

    # 同じ入力の検出
    seen: dict[str, str] = {}
    for c in rep.cases:
        p = tests / f"{c.name}.in"
        if not p.exists():
            continue
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if h in seen:
            c.duplicate_of = seen[h]
            rep.warnings.append(f"{c.name} は {seen[h]} と同じ入力です")
        else:
            seen[h] = c.name

    # validator
    if problem.validator is None:
        rep.warnings.append("validator がありません")
    else:
        _validate(problem, rep, compile_source(problem, problem.validator), gen_limits, logs)

    # 想定解で出力を作る
    if not rep.errors:
        _make_answers(problem, rep)

    rep.ok = not rep.errors
    (problem.build_dir / "tests.json").write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    return rep


def _validate(problem: Problem, rep: GenReport, vcmd: list[str], limits: Limits, logs: Path) -> None:
    """各ケースを validator にかける。

    小課題があれば、すべての小課題について `validator --group <小課題名>` を実行し、
    - 属する小課題の制約を満たさなければエラー
    - 属さない小課題の制約を満たしていれば、入れ忘れの可能性として警告
    にする。testlib の validator は validator.group() で小課題名を受け取れる。
    """
    tests = problem.tests_dir
    names = [t.name for t in problem.subtasks]
    rejected_somewhere: set[str] = set()  # 1 件でも落とした小課題（＝validator がその小課題を区別している）
    for c in rep.cases:
        p = tests / f"{c.name}.in"
        if not p.exists():
            continue
        c.subtasks = [t.name for t in problem.subtasks_of_group(c.group)]
        errf = logs / f"{c.name}.val.err"
        r = run(vcmd, limits, p, None, errf)
        c.valid = r.exited_normally
        if not c.valid:
            c.validator_message = errf.read_text(errors="replace").strip()[-400:]
            rep.errors.append(f"{c.name} が validator を通りません: {c.validator_message}")
            continue
        for t in names:
            errf = logs / f"{c.name}.val.{t}.err"
            ok = run([*vcmd, "--group", t], limits, p, None, errf).exited_normally
            if ok:
                c.satisfies.append(t)
            else:
                rejected_somewhere.add(t)
                if t in c.subtasks:
                    msg = errf.read_text(errors="replace").strip()[-400:]
                    rep.errors.append(f"{c.name} は小課題 {t} に入っていますが、その制約を満たしません: {msg}")
    missing: dict[tuple[str, str], list[str]] = {}
    for c in rep.cases:
        if c.sample:
            continue
        for t in c.satisfies:
            if t not in c.subtasks and t in rejected_somewhere:
                missing.setdefault((c.group, t), []).append(c.name)
    for (g, t), cs in missing.items():
        rep.warnings.append(
            f"group {g} の {len(cs)} ケース（{', '.join(cs[:3])}{' ...' if len(cs) > 3 else ''}）は"
            f"小課題 {t} の制約を満たしますが、{t} に含まれていません"
        )
    if names and not rejected_somewhere:
        rep.warnings.append("validator が小課題を区別していません（validator.group() で小課題ごとの制約を検査してください）")


def _make_answers(problem: Problem, rep: GenReport) -> None:
    tests = problem.tests_dir
    if problem.judge == "reactive":
        # yukicoder は出力ファイルがないケースをジャッジしないので、空ファイルを置く
        for c in rep.cases:
            (tests / f"{c.name}.out").write_bytes(b"")
        return
    ref = problem.reference
    cmd = compile_source(problem, ref.path)
    limits = Limits(time=problem.time_limit, memory=problem.memory_limit)
    logs = problem.build_dir / "gen_logs"
    slow = []
    for c in rep.cases:
        r = run(cmd, limits, tests / f"{c.name}.in", tests / f"{c.name}.out", logs / f"{c.name}.ref.err")
        if r.killed or not r.exited_normally:
            rep.errors.append(f"{c.name}: 想定解 {ref.name} が正常に終了しません（{r.to_dict()}）")
        elif r.time > problem.time_limit:
            rep.errors.append(f"{c.name}: 想定解 {ref.name} が時間制限を超えています（{r.time:.2f} 秒）")
        elif r.time > problem.time_limit / 2:
            slow.append(c.name)
    if slow:
        rep.warnings.append(f"想定解が時間制限の半分を超えるケースがあります: {', '.join(slow)}")
