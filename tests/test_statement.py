from types import SimpleNamespace

import pytest

from pe.lint import lint_text
from pe.problem import Subtask
from pe.statement import tex_number


@pytest.mark.parametrize(
    "v, s",
    [
        (5000, "5000"),
        (9999, "9999"),
        (10000, "10^4"),
        (200000, "2 \\times 10^5"),
        (10**9, "10^9"),
        (10**18, "10^{18}"),
        (2 * 10**18, "2 \\times 10^{18}"),
        (10**9 + 7, "10^9 + 7"),
        (10**9 - 1, "10^9 - 1"),
        (998244353, "998244353"),
        (123456, "123456"),
        (-(10**9), "-10^9"),
        (0, "0"),
    ],
)
def test_tex_number(v, s):
    assert tex_number(v) == s


def problem(judge="normal", subtasks=(), constraints=None):
    return SimpleNamespace(judge=judge, subtasks=list(subtasks), constraints=constraints or {"N_MAX": 200000})


GOOD = """### 問題文

長さ $N$ の整数列が与えられます。答えを $998244353$ で割った余りを求めてください。

### 制約

- $1 \\leq N \\leq 2 \\times 10^5$
- 入力はすべて整数

### 入力

入力は以下の形式で標準入力から与えられます。

```
$N$
```

### 出力

答えを $1$ 行で出力してください。可能ならば `Yes` を出力してください。
"""


def rules(text, p=None):
    return sorted({i.rule for i in lint_text(p or problem(), text)})


def test_good_statement_has_no_issues():
    assert lint_text(problem(), GOOD) == []


@pytest.mark.parametrize(
    "old, new, rule",
    [
        ("与えられます。", "与えられます．", "punctuation"),
        ("長さ $N$ の", "長さ$N$の", "space"),
        ("`Yes` を", "`Yes`を", "space"),
        ("\\leq N", "\\le N", "math"),
        ("2 \\times 10^5$", "200000$", "number-format"),
        ("2 \\times 10^5$", "200{,}000$", "math"),
        ("- 入力はすべて整数", "- 入力はすべて整数。", "constraint-period"),
        ("### 問題文", "### 問題", "heading-unknown"),
        ("### 制約", "## 制約", "heading-level"),
        ("長さ $N$ の整数列", "あまり長くない長さ $N$ の整数列", None),  # 「割ったあまり」だけを見る
        ("で割った余りを求めてください", "で割ったあまりを求めて下さい", "wording"),
        ("答えを $1$ 行で", "答えを 1 行で", "number-outside-math"),
        ("- $1 \\leq N \\leq 2 \\times 10^5$", "- $1 \\leq N \\leq 3 \\times 10^5$", "constraint-literal"),
    ],
)
def test_rules(old, new, rule):
    assert old in GOOD
    got = rules(GOOD.replace(old, new))
    if rule is None:
        assert got == []
    else:
        assert rule in got


def test_heading_order_and_missing():
    text = GOOD.replace("### 入力\n", "### 入力X\n")
    assert {"heading-missing", "heading-unknown"} <= set(rules(text))
    a, b = GOOD.split("### 制約")
    swapped = "### 制約" + b.split("### 入力")[0] + a + "### 入力" + b.split("### 入力")[1]
    assert "heading-order" in rules(swapped)


def test_subtask_heading_required():
    p = problem(subtasks=[Subtask("a", 30, ["x"]), Subtask("b", 70, ["x"])])
    assert "heading-missing" in rules(GOOD, p)
    text = GOOD.replace("### 入力\n", "### 小課題\n\n1. ($30$ 点) $N \\leq 10$\n2. ($70$ 点) 追加の制約はない\n\n### 入力\n")
    assert "heading-missing" not in rules(text, p)
