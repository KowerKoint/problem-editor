"""pe コマンドの入口。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata
from pathlib import Path

from . import __version__
from .gen import GenReport, generate
from .lint import Issue, lint_text
from .statement import write_statement
from .yukicoder import export, upload
from .lang import CompileError
from .problem import JUDGE_TYPES, ProblemError, find_problem_root, load_problem
from .runner import RunReport, run_solutions
from .agents import AGENTS, run_skill, skill_names
from .scaffold import find_contest_root, init_contest, new_problem, sync_agents


def _load(args):
    root = find_problem_root(Path(args.problem) if args.problem else Path.cwd())
    return load_problem(root)


def _print_gen(rep: GenReport) -> None:
    groups: dict[str, int] = {}
    for c in rep.cases:
        groups[c.group] = groups.get(c.group, 0) + 1
    print(f"テストケース: {len(rep.cases)} 件（" + ", ".join(f"{g} {n}" for g, n in groups.items()) + "）")
    for w in rep.warnings:
        print(f"  注意: {w}")
    for e in rep.errors:
        print(f"  エラー: {e}")
    print("gen: OK" if rep.ok else "gen: 失敗")


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _score_cell(s) -> str:
    marks = "".join("o" if r["passed"] else "x" for r in s.subtask_results())
    return f"{s.score}({marks})"


def _print_run(rep: RunReport) -> None:
    has_score = any(s.score is not None for s in rep.solutions)
    rows = [("解", "期待", "結果", "最大時間", "最大メモリ", *(["得点"] if has_score else []), "")]
    for s in rep.solutions:
        counts = " ".join(f"{k}:{v}" for k, v in sorted(s.counts.items(), key=lambda kv: kv[0] != "AC"))
        if s.compile_error is not None:
            counts = "CE"
        rows.append(
            (  # type: ignore[arg-type]
                s.solution.name,
                s.solution.expectation,
                counts,
                f"{s.max_time:.2f}s",
                f"{s.max_memory:.0f}MiB",
                *([_score_cell(s)] if has_score else []),
                "OK" if s.ok else "NG",
            )
        )
    widths = [max(_width(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(c + " " * (w - _width(c)) for c, w in zip(r, widths)).rstrip())
    for s in rep.solutions:
        for p in s.problems:
            print(f"  NG {s.solution.name}: {p}")
        if s.compile_error:
            print(s.compile_error)
    for w in rep.warnings:
        print(f"  注意: {w}")
    print("run: OK" if rep.ok else "run: 失敗")


def cmd_init(args) -> int:
    d = Path(args.directory).resolve()
    created = init_contest(d, args.name or d.name)
    out = {"ok": True, "root": str(d), "created": [str(p.relative_to(d)) for p in created]}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"{d} を初期化しました（作成: {', '.join(out['created']) or 'なし'}）")
    return 0


def cmd_sync_agents(args) -> int:
    root = find_contest_root(Path(args.directory))
    if root is None:
        raise ProblemError("contest.toml が見つかりません（コンテストのリポジトリで実行してください）")
    changed = sync_agents(root)
    rel = [str(p.relative_to(root)) for p in changed]
    if args.json:
        print(json.dumps({"ok": True, "root": str(root), "changed": rel}, ensure_ascii=False, indent=2))
    else:
        print(f"{root}: " + (f"更新 {len(rel)} 件（{', '.join(rel[:6])}{' ...' if len(rel) > 6 else ''}）" if rel else "変更なし"))
    return 0


def cmd_agent(args) -> int:
    problem = _load(args)
    if not args.json:
        print(f"{args.agent} に {args.skill} を実行させています（時間がかかります）...", file=sys.stderr)
    run = run_skill(problem, args.skill, args.agent, model=args.model, extra=args.prompt or "", timeout=args.timeout)
    if args.json:
        print(json.dumps(run.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(run.message or "(エージェントの最後の発言はありません)")
        print()
        if run.report is not None:
            r = run.report
            print(f"report: {run.report_path}")
            for key in ("coverage_gaps", "ambiguities"):
                for item in r.get(key) or []:
                    print(f"  {key}: {item}")
            for item in (r.get("input_check") or {}).get("failed") or []:
                print(f"  入力の検査で落ちた: {item}")
            for item in (r.get("naive") or {}).get("mismatched") or []:
                print(f"  素朴解と不一致: {item}")
        for w in run.warnings:
            print(f"  注意: {w}")
        print(f"ログ: {run.log}（{run.duration:.0f} 秒）")
        print("agent: OK" if run.ok else "agent: 問題あり")
    return 0 if run.ok else 1


def cmd_new(args) -> int:
    dst = new_problem(args.slug, args.judge, Path.cwd(), args.title)
    if args.json:
        print(json.dumps({"ok": True, "root": str(dst)}, ensure_ascii=False))
    else:
        print(f"{dst} を作りました。problem.toml と sol/main.* から書き換えてください。")
    return 0


def cmd_gen(args) -> int:
    problem = _load(args)
    rep = generate(problem)
    if args.json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    else:
        _print_gen(rep)
    return 0 if rep.ok else 1


def cmd_run(args) -> int:
    problem = _load(args)
    rep = run_solutions(problem, args.solutions or None, args.jobs)
    if args.json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    else:
        _print_run(rep)
    return 0 if rep.ok else 1


def _lint(problem) -> dict:
    """問題文を展開して検査する。展開できなければ、その理由を error として返す。"""
    try:
        path = write_statement(problem)
    except ProblemError as e:
        return {"ok": False, "statement": None, "issues": [Issue(0, "error", "render", str(e), "").to_dict()]}
    issues = lint_text(problem, path.read_text())
    return {
        "ok": not any(i.severity == "error" for i in issues),
        "statement": str(path),
        "issues": [i.to_dict() for i in issues],
    }


def _print_lint(res: dict) -> None:
    for i in res["issues"]:
        loc = f"{i['line']}:" if i["line"] else ""
        mark = "エラー" if i["severity"] == "error" else "注意"
        print(f"  {mark} statement.md:{loc} [{i['rule']}] {i['message']}")
        if i["text"]:
            print(f"      | {i['text']}")
    if res["statement"]:
        print(f"問題文: {res['statement']}")
    print("lint: OK" if res["ok"] else "lint: 失敗")


def cmd_statement(args) -> int:
    problem = _load(args)
    path = write_statement(problem)
    if args.json:
        print(json.dumps({"ok": True, "statement": str(path)}, ensure_ascii=False))
    else:
        print(path)
    return 0


def cmd_lint(args) -> int:
    problem = _load(args)
    if not (problem.build_dir / "tests.json").exists():
        g = generate(problem)
        if not g.ok:
            raise ProblemError("サンプルを作るための pe gen が失敗しました（pe gen で確認してください）")
    res = _lint(problem)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_lint(res)
    return 0 if res["ok"] else 1


def cmd_check(args) -> int:
    problem = _load(args)
    g = generate(problem)
    r = run_solutions(problem, None, args.jobs) if g.ok else None
    lint = _lint(problem) if g.ok else None
    ok = g.ok and r is not None and r.ok and lint is not None and lint["ok"]
    if args.json:
        print(
            json.dumps(
                {"ok": ok, "gen": g.to_dict(), "run": r.to_dict() if r else None, "lint": lint},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        _print_gen(g)
        if r:
            _print_run(r)
        if lint:
            _print_lint(lint)
        print("check: OK" if ok else "check: 失敗")
    return 0 if ok else 1


def cmd_export(args) -> int:
    problem = _load(args)
    ex = export(problem)
    if args.json:
        print(json.dumps({"ok": True, **ex.to_dict()}, ensure_ascii=False, indent=2))
    else:
        print(f"{ex.root} に書き出しました（テストケース {len(ex.cases)} 件）")
    return 0


def cmd_upload(args) -> int:
    problem = _load(args)
    token = os.environ.get(args.token_env)
    if not token:
        raise ProblemError(f"環境変数 {args.token_env} に yukicoder の API キー（または問題の編集トークン ypt_...）を入れてください")
    if not args.skip_check:
        g = generate(problem)
        r = run_solutions(problem, None, args.jobs) if g.ok else None
        lint = _lint(problem) if g.ok else None
        if not (g.ok and r and r.ok and lint and lint["ok"]):
            raise ProblemError("pe check が通っていないのでアップロードしません（pe check で確認するか、--skip-check を付ける）")
    rep = upload(problem, token, dry_run=args.dry_run, wait=not args.no_wait)
    if args.json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    else:
        head = "実行する予定の操作（--dry-run）" if rep.dry_run else "実行した操作"
        print(f"{head}:")
        for a in rep.actions:
            print(f"  - {a}")
        for w in rep.warnings:
            print(f"  注意: {w}")
        for e in rep.errors:
            print(f"  エラー: {e}")
        print("upload: OK" if rep.ok else "upload: 失敗")
    return 0 if rep.ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pe", description="競技プログラミングの作問ツール")
    p.add_argument("--version", action="version", version=f"pe {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="結果を JSON で出力する")
    prob = argparse.ArgumentParser(add_help=False)
    prob.add_argument("-C", "--problem", help="問題のディレクトリ（省略時は現在のディレクトリから上に探す）")
    jobs = argparse.ArgumentParser(add_help=False)
    jobs.add_argument("-j", "--jobs", type=int, help="並列数")

    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("init", parents=[common], help="コンテスト用リポジトリを初期化する")
    s.add_argument("directory", nargs="?", default=".")
    s.add_argument("--name", help="コンテスト名（省略時はディレクトリ名）")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("new", parents=[common], help="問題のひな形を作る")
    s.add_argument("slug")
    s.add_argument("--judge", choices=JUDGE_TYPES, default="normal")
    s.add_argument("--title")
    s.set_defaults(func=cmd_new)

    s = sub.add_parser("gen", parents=[common, prob], help="テストケースを生成して検査する")
    s.set_defaults(func=cmd_gen)

    s = sub.add_parser("run", parents=[common, prob, jobs], help="解を実行して期待判定と比べる")
    s.add_argument("solutions", nargs="*", help="実行する解（省略時はすべて）")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("statement", parents=[common, prob], help="問題文を展開して build/statement.md に書く")
    s.set_defaults(func=cmd_statement)

    s = sub.add_parser("lint", parents=[common, prob], help="問題文を表記基準で検査する")
    s.set_defaults(func=cmd_lint)

    s = sub.add_parser("export", parents=[common, prob], help="yukicoder にアップロードする形を build/yukicoder に作る")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("upload", parents=[common, prob, jobs], help="yukicoder に API でアップロードする（差分だけ）")
    s.add_argument("--dry-run", action="store_true", help="何をするかだけ表示する（サーバの状態は読む）")
    s.add_argument("--no-wait", action="store_true", help="yukicoder 上の validator・コンパイルの結果を待たない")
    s.add_argument("--skip-check", action="store_true", help="アップロード前の pe check を省く")
    s.add_argument("--token-env", default="YUKICODER_TOKEN", help="トークンを読む環境変数（既定: YUKICODER_TOKEN）")
    s.set_defaults(func=cmd_upload)

    s = sub.add_parser("sync-agents", parents=[common], help="AGENTS.md と skills を problem-editor の最新版にする")
    s.add_argument("directory", nargs="?", default=".")
    s.set_defaults(func=cmd_sync_agents)

    s = sub.add_parser("agent", parents=[common, prob], help="skill を別のエージェントに非対話で実行させる")
    s.add_argument("skill", choices=skill_names())
    s.add_argument("--agent", choices=AGENTS, default="claude")
    s.add_argument("--model", help="モデル名（省略時は各 CLI の既定）")
    s.add_argument("--prompt", help="エージェントへの追加の指示")
    s.add_argument("--timeout", type=float, help="秒数で打ち切る")
    s.set_defaults(func=cmd_agent)

    s = sub.add_parser("check", parents=[common, prob, jobs], help="gen・run・lint をまとめて行う")
    s.set_defaults(func=cmd_check)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ProblemError, CompileError) as e:
        log = getattr(e, "log", "")
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(e), "log": log}, ensure_ascii=False, indent=2))
        else:
            print(f"エラー: {e}", file=sys.stderr)
            if log:
                print(log, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
