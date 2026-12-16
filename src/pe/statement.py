"""問題文のテンプレート（statement/main.md, Jinja2）を展開して build/statement.md を作る。

テンプレートで使えるもの:
- [constraints] の値: `{{ N_MAX }}` は表記基準どおりの数式（`2 \\times 10^5`）になる。
  数値そのものが欲しいときは `{{ N_MAX | raw }}`。
- `{{ subtask_list }}`: 「小課題」の節の箇条書き（[[subtask]] の score と description から作る）
- `{{ title }}`, `{{ time_limit }}`, `{{ memory_limit }}`

サンプル（入力例・出力例・説明）は、通常とスペシャルジャッジの問題では末尾に自動で付ける。
説明は manual/sample_XX.md に書く。小課題があれば「このケースは小課題 … の制約を満たします。」を足す。
"""

from __future__ import annotations

import json
from pathlib import Path

import jinja2

from .problem import Problem, ProblemError


def tex_number(v) -> str:
    """数を表記基準の書き方にする: 10^4 以上は指数表記、それ未満はそのまま。

    2 桁以上の指数は波括弧で囲む。10^9 + 7 のように 10 の累乗に近い値はその形で書く。
    指数表記できない値（123456, 998244353 など）はそのまま書く。
    """
    if isinstance(v, bool) or isinstance(v, str):
        return str(v)
    if isinstance(v, float):
        if not v.is_integer():
            return repr(v)
        v = int(v)
    if v < 0:
        return "-" + tex_number(-v)
    if v < 10**4:
        return str(v)

    def power(k: int) -> str:
        return f"10^{{{k}}}" if k >= 10 else f"10^{k}"

    k = len(str(v)) - 1
    a, r = divmod(v, 10**k)
    if r == 0:
        return power(k) if a == 1 else f"{a} \\times {power(k)}"
    for kk in (k, k + 1):
        d = v - 10**kk
        if 0 < abs(d) < 1000:
            return f"{power(kk)} {'+' if d > 0 else '-'} {abs(d)}"
    return str(v)


def _load_cases(problem: Problem) -> list[dict]:
    path = problem.build_dir / "tests.json"
    if not path.exists():
        raise ProblemError("build/tests.json がありません。先に pe gen を実行してください")
    return json.loads(path.read_text())["cases"]


def _code_block(text: str) -> str:
    return "```\n" + text.rstrip("\n") + "\n```"


def render(problem: Problem) -> str:
    src = problem.statement_source
    if not src.exists():
        raise ProblemError(f"問題文 {src.relative_to(problem.root)} がありません")
    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,
    )
    env.filters["raw"] = lambda x: getattr(x, "raw", x)
    env.filters["tex"] = tex_number

    class Value(str):
        """{{ X }} で数式表記、{{ X | raw }} で元の値になる文字列。"""

        raw: object

    def value(v):
        s = Value(tex_number(v))
        s.raw = v
        return s

    ctx: dict = {k: value(v) for k, v in problem.constraints.items()}

    def expand(text: str) -> str:
        try:
            return env.from_string(text).render(**ctx)
        except jinja2.UndefinedError as e:
            raise ProblemError(f"問題文のテンプレートに未定義の名前があります: {e.message}") from None
        except jinja2.TemplateSyntaxError as e:
            raise ProblemError(f"問題文のテンプレートの文法エラー（{e.lineno} 行目）: {e.message}") from None

    items = []
    for i, t in enumerate(problem.subtasks, 1):
        desc = expand(t.description).strip() if t.description else "追加の制約はない"
        items.append(f"{i}. (${t.score}$ 点) {desc}")
    ctx.update(
        title=problem.title,
        time_limit=problem.time_limit,
        memory_limit=problem.memory_limit,
        subtask_list="\n".join(items),
    )
    body = expand(src.read_text()).rstrip("\n") + "\n"

    if problem.judge != "reactive":
        body += "\n" + _samples(problem, expand)
    return body


def _samples(problem: Problem, expand) -> str:
    cases = [c for c in _load_cases(problem) if c["sample"]]
    if not cases:
        return ""
    index = {t.name: i for i, t in enumerate(problem.subtasks, 1)}
    parts = ["---"]
    for n, c in enumerate(cases, 1):
        tin = problem.tests_dir / f"{c['name']}.in"
        tout = problem.tests_dir / f"{c['name']}.out"
        parts.append(f"### 入力例 {n}\n\n{_code_block(tin.read_text())}")
        parts.append(f"### 出力例 {n}\n\n{_code_block(tout.read_text() if tout.exists() else '')}")
        explanation = []
        src = c["source"]
        if src.startswith("manual/"):
            md = (problem.root / src).with_suffix(".md")
            if md.exists():
                explanation.append(expand(md.read_text()).strip())
        sat = [index[t] for t in c.get("satisfies", []) if t in index]
        if problem.subtasks and sat:
            explanation.append(f"このケースは小課題 ${', '.join(map(str, sat))}$ の制約を満たします。")
        if explanation:
            parts.append("\n\n".join(explanation))
    return "\n\n".join(parts) + "\n"


def write_statement(problem: Problem) -> Path:
    text = render(problem)
    out = problem.build_dir / "statement.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    return out
