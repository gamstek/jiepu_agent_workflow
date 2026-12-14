"""Read the Skill corpus without running its code or losing original text."""

from dataclasses import dataclass, field
import re
import unicodedata


HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*)")
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)")
LIST = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)])[ \t]+")
RULE_ID = r"(?:[A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-\d+[a-zA-Z]?|\d+(?:\.\d+)*[a-zA-Z]?)"
RULE_HEADING = re.compile(
    rf"^(?:(?:规则|Rule)\s*[:：]?\s*(?P<explicit>{RULE_ID})|"
    rf"(?P<symbol>[A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-\d+[a-zA-Z]?))(?=[ ：:（(、，\-—]|$)"
)
RULE_MENTION = re.compile(
    rf"(?:规则\s*[:：]?\s*({RULE_ID})|(?<![\w-])([A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-\d+[a-zA-Z]?))"
    r"(?![A-Za-z0-9.%-]|\s*(?:个|条|项|行|列|类|×|Da\b))"
)
LABEL = re.compile(r"^(?:[（(]\d+[）)]\s*)?(\*\*[^*]{1,35}\*\*|[^：:\n]{1,30})\s*[:：]")
DOI = re.compile(r"(?i)(?<![\w.])10\.\d{4,9}/[-._;()/:A-Z0-9]+")
MD_LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)(?:\s+\"[^\"]*\")?\)")
BARE_DOC = re.compile(r"\x60([A-Za-z0-9_.-]+(?:/[\w.-]+)*\.md)(?:#[^\x60]+)?\x60")
ADDUCT = re.compile(r"\[(?:\d+)?M(?:[+-][^\]\r\n]+)?\]\d*[+-]")
ELEMENT_FORMULA = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z][a-z]?\d*){2,}(?![A-Za-z0-9])")
MZ = re.compile(r"(?i)m\s*/\s*z\s*[:：=≈~]?\s*(\d+(?:\.\d+)?)")
LOSS = re.compile(r"(?:丢失|损失|loss)\s*[:：=≈~]?\s*[+-]?\s*(\d+(?:\.\d+)?)\s*Da\b", re.I)
METHOD = re.compile(r"(?<![A-Za-z0-9])(?:ESI|CID|HCD|DART|MALDI|APCI|APPI|UVPD|ETD|ECD)(?![A-Za-z0-9])", re.I)
ELEMENTS = frozenset("C H N O P S F Cl Br I Na K Li B Si Se As Fe Cu Co Mg Ca Al Zn Mn D".split())
SMALL_FORMULAS = frozenset({"CO", "OH", "NO", "CN", "NH", "HF", "HCl", "NaCl"})
ROLE_LABELS = {
    "condition": re.compile(r"适用|前提|条件|范围|触发|模式|要求|需满足|使用纪律|when to use|prerequi|condition|scope", re.I),
    "exception": re.compile(r"反例|例外|限制|边界|陷阱|歧义|注意|禁忌|禁止|误判|警告|不确定|局限|不能单独|caveat|limitation|exception|counterexample|pitfall|warning", re.I),
    "observation": re.compile(r"实测|观测|观察到|标准品|案例|例证|实验证据|验证样本|样品结果|阳性对照|示例|example|observ|standard|case study", re.I),
    "signal": re.compile(r"产物离子|离子式|信号|诊断离子|诊断峰|质量差|精确质量|特征峰|基峰|中性丢失|中性损失|diagnostic|product ion|neutral loss", re.I),
    "interpretation": re.compile(r"结构指示|裂解归属|碎裂归属|判定|判别|决策|区别|鉴别|结论|关键规律|解释|判断|interpretation|criteria|decision", re.I),
    "provenance": re.compile(r"来源|引文|文献|溯源|出处|参考资料|reference|bibliograph|provenance|citation|source|doi", re.I),
    "implementation": re.compile(r"可编码|可执行化|工具|工作流|流程|步骤|算法|实现|workflow|implementation|tool", re.I),
    "claim": re.compile(r"内容|规律|命题|断言|要点|规则说明|principle|claim", re.I),
}
INLINE_EXCEPTION = re.compile(r"(?:反例|例外|注意事项|已知限制|不适用|不能据此|不足以|仅适用|只适用|不可直接|不能单独|不要跨|并非唯一|cannot alone|not sufficient)")
INLINE_CONDITION = re.compile(r"(?:前提是|仅适用于|只适用于|只有在|若满足|条件未知|applies only|provided that)")
SCOPE_HEADING = re.compile(
    r"^(?:\d+(?:\.\d+)*[.)、]?\s+)?"
    r"(?:适用(?:范围|条件|边界|限制)|使用(?:前提|条件|限制|边界|纪律)|平台使用纪律|"
    r"前提(?:条件)?|(?:已知)?限制|局限(?:性)?|注意事项|scope|prerequisites|limitations|caveats)"
    r"(?=$|[\s（(:：/／、与及和])",
    re.I,
)


@dataclass(frozen=True)
class Block:
    kind: str
    start: int
    end: int
    fields: dict = field(default_factory=dict)


def normalize(text):
    return unicodedata.normalize("NFKC", text).translate(str.maketrans({"−": "-", "‒": "-", "–": "-", "⁻": "-"}))


def table_cells(line, *, literal_re=False):
    """Split literal delimiters while keeping pipes inside code spans and escapes."""
    source = line.strip()
    cells, parts = [], []
    cursor = fence_width = 0
    while cursor < len(source):
        char = source[cursor]
        if literal_re and source.startswith("|RE|", cursor):
            parts.append("|RE|")
            cursor += 4
            continue
        if char == "\\" and cursor + 1 < len(source):
            parts.append(source[cursor:cursor + 2])
            cursor += 2
            continue
        if char == "\x60":
            stop = cursor + 1
            while stop < len(source) and source[stop] == "\x60":
                stop += 1
            width = stop - cursor
            if not fence_width:
                fence_width = width
            elif width == fence_width:
                fence_width = 0
            parts.append(source[cursor:stop])
            cursor = stop
            continue
        if char == "|" and not fence_width:
            cells.append("".join(parts).strip())
            parts = []
        else:
            parts.append(char)
        cursor += 1
    if not cells:
        return []
    cells.append("".join(parts).strip())
    if source.startswith("|"):
        cells = cells[1:]
    if source.endswith("|") and cells and not cells[-1]:
        cells = cells[:-1]
    return cells


def markdown_blocks(lines):
    """Generate consecutive spans whose concatenation is exactly the input."""
    clean = [line.rstrip("\r\n").lstrip("\ufeff") for line in lines]
    cell_rows = {index: table_cells(line) for index, line in enumerate(clean) if "|" in line}
    table_headers = {
        index for index, row in cell_rows.items()
        if row and (divider := cell_rows.get(index + 1)) and len(row) == len(divider)
        and all(re.fullmatch(r":?-{2,}:?", cell) for cell in divider)
    }
    index = 0
    if clean and clean[0].strip() == "---":
        end = next((i + 1 for i in range(1, len(clean)) if clean[i].strip() in {"---", "..."}), 0)
        if end and any(":" in entry for entry in clean[1:end - 1]):
            yield Block("frontmatter", 0, end)
            index = end
    while index < len(lines):
        start = index
        current = clean[index]
        index += 1
        if not current.strip():
            while index < len(lines) and not clean[index].strip():
                index += 1
            yield Block("blank", start, index)
        elif fence := FENCE.match(current):
            marker = fence[1]
            closing = re.compile(rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*$")
            while index < len(lines):
                index += 1
                if closing.fullmatch(clean[index - 1]):
                    break
            yield Block("code_fence", start, index, {"language": fence[2].strip()})
        elif head := HEADING.match(current):
            title = head[2].strip().strip("#").strip()
            yield Block("heading", start, index, {"level": len(head[1]), "title": title})
        elif start in table_headers:
            columns = cell_rows[start]
            index += 1
            yield Block("table", start, index, {"columns": columns})
            while index < len(lines) and index not in table_headers and cell_rows.get(index):
                if HEADING.match(clean[index]) or LIST.match(clean[index]) or FENCE.match(clean[index]):
                    break
                cells = cell_rows[index]
                fields = {"cells": cells}
                if len(cells) > len(columns) and "|RE|" in clean[index]:
                    corrected = table_cells(clean[index], literal_re=True)
                    if len(corrected) == len(columns):
                        fields = {"cells": corrected, "unescaped_absolute_value_literal": "|RE|"}
                yield Block("table_row", index, index + 1, fields)
                index += 1
        elif re.fullmatch(r"\s*(?:-{3,}|\*{3,}|_{3,})\s*", current):
            yield Block("separator", start, index)
        else:
            kind = "list_item" if LIST.match(current) else "quote" if current.lstrip().startswith(">") else "paragraph"
            while index < len(lines):
                line = clean[index]
                quote = line.lstrip().startswith(">")
                if (not line.strip() or HEADING.match(line) or FENCE.match(line) or index in table_headers
                        or LIST.match(line) or quote != (kind == "quote")
                        or re.fullmatch(r"\s*(?:-{3,}|\*{3,}|_{3,})\s*", line)):
                    break
                if label_of(line) and kind != "quote":
                    break
                index += 1
            yield Block(kind, start, index)


def label_of(text):
    line = text.split("\n", 1)[0].lstrip("\ufeff >\t")
    line = LIST.sub("", line, count=1)
    match = LABEL.match(line.replace("**", ""))
    return match[1].strip() if match else ""


def roles_for(text, label="", title=""):
    # Labels establish the relation. A number or keyword inside a paragraph
    # is an indexed mention, not a machine-validated chemical claim.
    roles = {role for role, pattern in ROLE_LABELS.items() if pattern.search(label) or pattern.search(title)}
    if INLINE_EXCEPTION.search(text):
        roles.add("exception")
    if INLINE_CONDITION.search(text):
        roles.add("condition")
    return sorted(roles)


def typed_mentions(text):
    norm = normalize(text)
    mentions = {
        ("adduct_notation", item.replace(" ", "")) for item in ADDUCT.findall(norm)
    } | {("mz", item) for item in MZ.findall(norm)} | {
        ("neutral_loss_da", item) for item in LOSS.findall(norm)
    } | {("method", item.upper()) for item in METHOD.findall(norm)} | {
        ("doi", item.rstrip(".,;)").lower()) for item in DOI.findall(text)
    }
    for item in ELEMENT_FORMULA.findall(norm):
        symbols = re.findall(r"[A-Z][a-z]?", item)
        if set(symbols) <= ELEMENTS and (any(char.isdigit() for char in item) or item in SMALL_FORMULAS):
            mentions.add(("formula", item))
    return mentions
