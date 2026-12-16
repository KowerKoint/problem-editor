"""pe lint: 展開後の問題文（build/statement.md）を表記基準（doc/style-guide.md）で検査する。

機械で判定しにくいこと（文体の細部、曖昧さ、問題文とテストの整合）はエージェントのレビューに任せる。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .problem import Problem
from .statement import tex_number

JP = r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]"  # ひらがな・カタカナ・漢字
PUNCT_NO_SPACE = "、。（）「」『』【】！？：・"
TOKEN = re.compile(r"(\$\$.+?\$\$|\$[^$]+\$|`[^`]+`)")
HTML_TAG = re.compile(r"<[^>]+>")


@dataclass
class Issue:
    line: int
    severity: str  # error / warning
    rule: str
    message: str
    text: str

    def to_dict(self) -> dict:
        return {"line": self.line, "severity": self.severity, "rule": self.rule, "message": self.message, "text": self.text}


def _headings_spec(problem: Problem) -> tuple[list[str], list[str]]:
    """（必須の見出しを順に, 任意の見出し）"""
    if problem.judge == "reactive":
        required = ["問題文", "入出力", "注意点", "入出力例"]
        optional = ["ストーリー", "制約", "小課題"]
    else:
        required = ["問題文", "制約", "入力", "出力"]
        optional = ["ストーリー"]
    if problem.subtasks:
        required.insert(required.index("入力") if "入力" in required else 2, "小課題")
        optional = [o for o in optional if o != "小課題"]
    return required, optional


ORDER = ["ストーリー", "問題文", "制約", "小課題", "入力", "出力", "入出力", "注意点", "入出力例"]


def lint_text(problem: Problem, text: str) -> list[Issue]:
    issues: list[Issue] = []
    lines = text.split("\n")

    def add(i, sev, rule, msg):
        issues.append(Issue(i + 1, sev, rule, msg, lines[i].strip()[:120]))

    in_code = False
    section = ""
    seen_headings: list[tuple[int, str]] = []
    constraint_bullets: list[int] = []
    samples_started = False
    for i, line in enumerate(lines):
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.strip() == "---":
            samples_started = True
            continue
        m = re.match(r"(#+)\s*(.*)", line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            section = title
            if re.fullmatch(r"(入力例|出力例) \d+", title):
                continue
            if level != 3:
                add(i, "error", "heading-level", "見出しは ### にしてください")
            seen_headings.append((i, title))
            continue
        if section == "制約" and re.match(r"\s*[-*] ", line):
            constraint_bullets.append(i)
            if line.rstrip().endswith("。"):
                add(i, "error", "constraint-period", "制約の箇条書きの末尾に「。」を付けません")

        _check_line(i, line, add)

    # 見出し
    required, optional = _headings_spec(problem)
    titles = [t for _, t in seen_headings]
    for r in required:
        if r not in titles:
            add(0, "error", "heading-missing", f"見出し「### {r}」がありません")
    for i, t in seen_headings:
        if t not in required and t not in optional:
            hint = "（「問題」ではなく「問題文」）" if t == "問題" else ""
            add(i, "error", "heading-unknown", f"見出し「{t}」は使いません{hint}。使える見出し: {', '.join(required + optional)}")
    known = [(i, t) for i, t in seen_headings if t in ORDER]
    for (i1, t1), (i2, t2) in zip(known, known[1:]):
        if ORDER.index(t1) > ORDER.index(t2):
            add(i2, "error", "heading-order", f"「{t2}」は「{t1}」より前に置きます")
    if len(titles) != len(set(titles)):
        add(0, "error", "heading-duplicate", "同じ見出しが複数あります")

    # 「入力はすべて整数」は制約の最後（保証の文が後ろに来ることはある）
    for n, i in enumerate(constraint_bullets):
        if "入力はすべて整数" in lines[i]:
            rest = [lines[j] for j in constraint_bullets[n + 1 :]]
            if any("保証" not in r for r in rest):
                add(i, "warning", "constraint-order", "「入力はすべて整数」は制約の最後に置きます")

    issues.extend(_check_constraint_values(problem, lines, seen_headings))
    issues.sort(key=lambda x: (x.line, x.rule))
    return issues


def _check_line(i: int, line: str, add) -> None:
    stripped = HTML_TAG.sub(" ", re.sub(r"<code>.*?</code>", " ` ` ", line))
    if not stripped.strip():
        return
    # 句読点
    if re.search(r"[，．]", stripped):
        add(i, "error", "punctuation", "句読点は「、」「。」を使います（「，」「．」は使わない）")

    tokens = TOKEN.split(stripped)
    plain_parts = []
    for k, tok in enumerate(tokens):
        is_special = k % 2 == 1
        if not is_special:
            plain_parts.append(tok)
            continue
        before = tokens[k - 1]
        after = tokens[k + 1] if k + 1 < len(tokens) else ""
        kind = "数式" if tok.startswith("$") else "インラインコード"
        if before and re.search(JP + "$", before):
            add(i, "error", "space", f"{kind} {tok[:30]} の前に半角スペースを入れます")
        if after and re.match(JP, after):
            add(i, "error", "space", f"{kind} {tok[:30]} の後ろに半角スペースを入れます")
        if before.endswith(" ") and before.rstrip() and before.rstrip()[-1] in "、。":
            add(i, "warning", "space-after-punct", f"句読点の直後にスペースは不要です（{tok[:30]} の前）")
        if tok.startswith("$"):
            _check_math(i, tok, add)
        elif tok.startswith("```") or tok.startswith("``"):
            add(i, "error", "inline-code", "インラインコードは `...` で書きます")

    plain = " ".join(plain_parts)
    for m in re.finditer(JP + r"[A-Za-z0-9]|[A-Za-z0-9]" + JP, plain):
        add(i, "error", "space", f"英数字と日本語の間に半角スペースを入れます（{m.group(0)}）")
    # 数式の外の数字（見出しの番号・箇条書きの番号・リンクは除く）
    body = re.sub(r"^\s*(#+.*|\d+\.\s)", "", plain)
    body = re.sub(r"\[[^\]]*\]\([^)]*\)", "", body)
    body = re.sub(r"\*\*|__", "", body)
    if re.search(r"(?<![A-Za-z_])\d", body):
        add(i, "warning", "number-outside-math", "数学的に意味のある数字は $...$ で囲みます")
    for word, msg in [
        ("下さい", "「下さい」ではなく「ください」と書きます"),
        ("求めよ", "本文は敬体で書きます（「求めよ」→「求めてください」）"),
        ("せよ。", "本文は敬体で書きます"),
        ("割ったあまり", "「余り」と漢字で書きます"),
        ("割った値", "「割った余り」と書きます"),
        ("割った余り求め", "「割った余りを求め」と書きます"),
    ]:
        if word in plain:
            add(i, "error", "wording", msg)
    if re.search(r"<code>", line) and not line.lstrip().startswith("<"):
        add(i, "error", "inline-code", "インラインコードは `...` で書きます（<code> は使わない）")
    if re.search(r"10\^\{?9\}?\s*\+\s*7|1000000007", line):
        add(i, "warning", "mod", "mod は特に理由がなければ $998244353$ にします")


def _check_math(i: int, tok: str, add) -> None:
    m = tok.strip("$")
    for pat, msg in [
        (r"\\le(?![a-zA-Z])", "\\le ではなく \\leq を使います"),
        (r"\\ge(?![a-zA-Z])", "\\ge ではなく \\geq を使います"),
        (r"\\ne(?![a-zA-Z])", "\\ne ではなく \\neq を使います"),
        (r"\\ldots|\\cdots(?=\s*\$)|\.\.\.", "三点リーダは \\dots を使います"),
        (r"[≤≥≠≡×]", "記号は TeX のコマンド（\\leq, \\geq, \\neq, \\equiv, \\times）で書きます"),
        (r"\{,\}", "数のカンマ区切りは使いません（10^4 以上は指数表記）"),
        (r"[぀-ヿ一-鿿]", "数式の中に日本語を書きません（必要なら \\text{}）"),
    ]:
        if re.search(pat, m):
            add(i, "error", "math", msg)
    if m.count("{") != m.count("}"):
        add(i, "error", "math", f"波括弧の数が合っていません: {tok[:40]}")
    for num in re.findall(r"(?<![\d.^_])\d{5,}(?![\d.])", m):
        v = int(num)
        if tex_number(v) != num:
            add(i, "error", "number-format", f"{num} は ${tex_number(v)}$ と書きます（10^4 以上は指数表記）")


def _numbers_in_math(text: str) -> set[int]:
    vals: set[int] = set()
    for tok in re.findall(r"\$[^$]+\$", text):
        t = tok.strip("$").replace("{", "").replace("}", "")
        for a, k in re.findall(r"(?:(\d+)\s*\\times\s*)?10\^(\d+)", t):
            vals.add((int(a) if a else 1) * 10 ** int(k))
        for base, sign, c in re.findall(r"10\^(\d+)\s*([+-])\s*(\d+)", t):
            vals.add(10 ** int(base) + (int(c) if sign == "+" else -int(c)))
        t2 = re.sub(r"(?:\d+\s*\\times\s*)?10\^\d+(\s*[+-]\s*\d+)?", " ", t)
        for n in re.findall(r"(?<![\d_^])\d+", t2):
            vals.add(int(n))
    return vals


def _check_constraint_values(problem: Problem, lines: list[str], headings) -> list[Issue]:
    """「制約」の節に [constraints] にない大きな数が直接書かれていないか、使われていない値がないか。"""
    issues = []
    starts = [(i, t) for i, t in headings]
    sec = None
    for n, (i, t) in enumerate(starts):
        if t == "制約":
            end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
            sec = (i, end)
    if sec is None:
        return issues
    values = {abs(int(v)) for v in problem.constraints.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    for i in range(sec[0] + 1, sec[1]):
        for n in _numbers_in_math(lines[i]):
            if n >= 10 and n not in values:
                issues.append(
                    Issue(
                        i + 1,
                        "warning",
                        "constraint-literal",
                        f"制約に [constraints] にない値 {n} が書かれています（problem.toml に定義して {{{{ 名前 }}}} で埋め込む）",
                        lines[i].strip()[:120],
                    )
                )
    text = "\n".join(lines)
    used = _numbers_in_math(text)
    for k, v in problem.constraints.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(int(v)) >= 10 and abs(int(v)) not in used:
            issues.append(
                Issue(0, "warning", "constraint-unused", f"[constraints] の {k} = {v} が問題文に出てきません", "")
            )
    return issues
