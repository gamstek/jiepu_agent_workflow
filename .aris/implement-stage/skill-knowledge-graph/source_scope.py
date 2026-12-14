"""Select flavonoid knowledge and keep its coordinates in the original sources."""

import ast
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path


SCOPE_FILE = Path(__file__).resolve().with_name("scope.json")


def original_line_numbers(ranges, line_count):
    if ranges:
        return tuple(line for first, last in ranges for line in range(first, last + 1))
    return range(1, line_count + 1)


@dataclass(frozen=True)
class Literal:
    name: str
    value: object
    first_line: int
    last_line: int


@dataclass(frozen=True)
class Source:
    path: Path
    raw: bytes
    provenance: dict
    literals: tuple[Literal, ...]

    def line_numbers(self, line_count):
        return original_line_numbers(self.provenance.get("original_ranges"), line_count)


def select_source(path, *, excerpt=None, literal_names=()):
    raw = path.read_bytes()
    if excerpt is None and not literal_names:
        return Source(path, raw, {}, ())

    text = raw.decode("utf-8")
    lines = text.splitlines(keepends=True)
    digest = sha256(raw).hexdigest()
    note = "声明的数据字面量"
    literals = []
    if excerpt is not None:
        if digest != excerpt["sha256"]:
            raise ValueError(f"混合来源已更新，请核对选取位置后更新范围：{path}")
        ranges, note = excerpt["ranges"], excerpt["note"]
    else:
        remaining = set(literal_names)
        for node in ast.parse(text.lstrip("\ufeff")).body:
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in remaining:
                value = ast.literal_eval(node.value)
                literals.append(Literal(target.id, value, node.lineno, node.end_lineno))
                remaining.remove(target.id)
        if remaining:
            raise ValueError(f"黄酮数据字段无法定位：{path} / {sorted(remaining)}")
        ranges = [[entry.first_line, entry.last_line] for entry in literals]

    previous = 0
    for first, last in ranges:
        if not previous < first <= last <= len(lines):
            raise ValueError(f"无效的原文范围：{path}:{first}-{last}")
        previous = last
    positions = original_line_numbers(ranges, len(lines))
    included = "".join(lines[position - 1] for position in positions).encode("utf-8")
    provenance = {
        "original_ranges": ranges,
        "original_sha256": digest,
        "scope_note": note,
    }
    return Source(path, included, provenance, tuple(literals))


def scoped_inventory(skills_root):
    policy = json.loads(SCOPE_FILE.read_bytes())
    dedicated = set(policy["dedicated_skill_markdown"])
    mixed = policy["mixed_skill_sources"]
    package_names = dedicated | set(mixed)
    packages = [skills_root / name for name in sorted(package_names)]
    for folder in packages:
        if not (folder / "SKILL.md").is_file():
            raise ValueError(f"范围内的 Skill 无法定位：{folder}")

    inputs = []
    for name in sorted(dedicated):
        inputs.extend(select_source(path) for path in (skills_root / name).rglob("*.md") if path.is_file())
    for name, group in mixed.items():
        root = skills_root / name
        inputs.extend(select_source(root / relative) for relative in group["whole_documents"])
        inputs.extend(select_source(root / relative, excerpt=excerpt) for relative, excerpt in group["excerpts"].items())
    for name, group in policy.get("case_source_excerpts", {}).items():
        root = skills_root / name
        inputs.extend(select_source(root / relative, excerpt=excerpt) for relative, excerpt in group["excerpts"].items())
    for relative, names in policy["python_literal_data"].items():
        if Path(relative).parts[0] not in package_names:
            raise ValueError(f"数据脚本不属于已审核的黄酮包：{relative}")
        inputs.append(select_source(skills_root / relative, literal_names=names))

    paths = {source.path for source in inputs}
    if len(inputs) != len(paths) or dedicated & set(mixed):
        raise ValueError("入库范围存在重复来源")
    return packages, sorted(inputs, key=lambda source: source.path.as_posix()), policy
