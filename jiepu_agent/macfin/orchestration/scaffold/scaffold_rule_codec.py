"""Share exact text or source coordinates between visible Skill and KG records."""
from collections import defaultdict


TEXT_INSTRUCTIONS = (
    "\nKG 的 excerpt 若为 {skill_lines:[证据ID,首行,末行]}，取 rules 中该 ID 的 excerpt 对应行，"
    "从1计数，含首末行，去除首尾空白。KG 原有行号、条件、分支和使用限制照常适用。"
)
CHECK_INSTRUCTIONS = "\nsource_signal_checks.kg_item 为 kg_references.items 的零基索引，复用 source、lines。"


def visible_execution(execution):
    """Collapse only inactive checks. Keep all observed signals, limits and counterexamples."""
    if not execution.get("rule_sources") or "inactive_checks" in execution:
        return execution
    checks, inactive = [], []
    for row in execution.get("checks", ()):
        if row.get("signals") == [] and row.get("status") in {"no_signal", "out_of_scope"}:
            inactive.append({k: row[k] for k in (
                "formula_candidate_id", "precursor_hypothesis_id", "rule_key", "status", "rule_ref") if k in row})
        else:
            checks.append(row)
    active = {row["rule_key"] for row in checks}
    sources = {key: path for key, path in execution["rule_sources"].items() if key in active}
    return dict(execution, checks=checks, rule_sources=sources, **({"inactive_checks": inactive} if inactive else {}))


def _skill_rules(payload):
    indexed = defaultdict(list)
    for group in (payload.get("rules", ()), payload.get("scaffold_required_records", {}).get("rules", ())):
        for row in group:
            if row not in indexed[row["evidence_id"]]:
                indexed[row["evidence_id"]].append(row)
    return {key: records[0] for key, records in indexed.items() if len(records) == 1}


def _excerpt_reference(row, source, rules):
    excerpt = row.get("excerpt")
    if not isinstance(excerpt, str) or len(excerpt) < 64:
        return None
    for rule_id, rule in rules.items():
        if rule["source"] != source:
            continue
        lines = rule["excerpt"].split("\n")
        width = len(excerpt.split("\n"))
        for start in range(len(lines) - width + 1):
            if "\n".join(lines[start:start + width]).strip() == excerpt:
                return {"skill_lines": [rule_id, start + 1, start + width]}
    return None


def share_rule_evidence(context, visible):
    """Project a private wire copy after evidence selection."""
    items = context.get("kg_references", {}).get("items")
    if not isinstance(items, list) or not items:
        return {}
    rules = _skill_rules(visible)
    texts = 0
    locations = defaultdict(list)
    for index, item in enumerate(items):
        source = item["source"]
        locations[source, tuple(item["lines"])].append(index)
        for row in (item, *item.get("conditions", ())):
            if ref := _excerpt_reference(row, source, rules):
                row["excerpt"] = ref
                texts += 1

    shared = 0
    program = context.get("program_rule_execution", {})
    checks = program.get("source_signal_checks")
    if isinstance(checks, list):
        chosen = []
        for check in checks:
            matches = locations[check["source"], tuple(check["lines"])]
            if len(matches) == 1 and check.keys() == {"source", "lines", "matches"}:
                chosen.append(dict(kg_item=matches[0], matches=check["matches"]))
                shared += 1
            else:
                chosen.append(check)
        program["source_signal_checks"] = chosen
    return dict(excerpt_refs=texts, source_refs=shared) if texts or shared else {}


def restore_rule_evidence(payload):
    """Restore the full rule records without transferring citation permissions."""
    items = payload.get("kg_references", {}).get("items", ())
    if not items:
        return payload
    rules = None
    for item in items:
        for row in (item, *item.get("conditions", ())):
            value = row.get("excerpt")
            if not isinstance(value, dict) or value.keys() != {"skill_lines"}:
                continue
            if rules is None:
                rules = _skill_rules(payload)
            rule_id, first, last = value["skill_lines"]
            rule = rules[rule_id]
            lines = rule["excerpt"].split("\n")
            if rule["source"] != item["source"] or not 1 <= first <= last <= len(lines):
                raise ValueError("Invalid Skill excerpt reference")
            row["excerpt"] = "\n".join(lines[first - 1:last]).strip()

    program = payload.get("program_rule_execution", {})
    if "source_signal_checks" in program:
        for index, check in enumerate(program["source_signal_checks"]):
            if check.keys() != {"kg_item", "matches"}:
                continue
            item_index = check["kg_item"]
            if type(item_index) is not int or not 0 <= item_index < len(items):
                raise ValueError("Invalid KG source reference")
            target = items[item_index]
            program["source_signal_checks"][index] = dict(source=target["source"], lines=target["lines"],
                                                            matches=check["matches"])
    return payload
