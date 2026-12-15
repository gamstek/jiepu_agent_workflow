"""Sparse S3 evidence matrix. A row is one observation, never one vote per candidate."""

from collections import defaultdict
from decimal import Decimal

from .scaffold_channel_alignment import named_channel_loss
from ..kg.scaffold_rule_execution import _EXCEPTION_LINKS, eligible_scaffold_subtypes, prefetched_kg_findings


MATRIX_INSTRUCTIONS = (
    "先读candidate_evidence_matrix。shared仅在列明的亚型间共享，同峰不重复计票。"
    "按候选对比较differences的support与软反例counter_reference，核对条件及exception_refs。"
    "参考命中不证明特异，pending、未列、缺峰和范围外均未知。组成只支持组成。"
    "用原证据ID说明首选相对备选的依据，无法区分时保留备选与缺口。"
)

RELATIVE_CHANNEL_INSTRUCTIONS = (
    "输入顺序和命中数仅供查找。"
    "relative_channels按当前前体的严格差量比较。listed_by仅表示该加合物的参考表列有等组成通道，"
    "与实测m/z也匹配的support分开读。只在双方均列出时称表内共享，未列仍未知。"
    "same_reference是同一参考物多峰对齐，关联峰不重复计票。mz_only中通道预期与本谱差量不符。"
    "首选在analysis中用峰号对照最强备选，解释强峰的通道差异及反例，不能区分时写明暂列。"
)


def _branch(row):
    return row["formula_candidate_id"], row["precursor_hypothesis_id"]


def _relative_channels(sources, direct, strength):
    """Compare catalogued losses separately from absolute reference m/z matches."""
    if len(sources) < 2 or len({s["adduct"] for s in sources.values()}) != 1:
        return {}
    listed, aligned, mismatches = defaultdict(set), defaultdict(set), {}
    for name, source in sources.items():
        missing = source["missing_peak_applicability"]
        # The full screen partitions the table into hits and non-hits. Only
        # channel names from non-hits describe the catalogue, never observations.
        entries = missing.get("rows", ())
        if (not missing.get("reference_table") or missing.get("omitted_count")
                or len(entries) != missing.get("total_missing_reference_entries", len(entries))):
            return {}
        for channel in {r["channel"] for r in (*entries, *source["diagnostic_hits"])}:
            if loss := named_channel_loss(channel, source["adduct"]):
                listed[loss].add(name)
        for hit in source["diagnostic_hits"]:
            peak = hit.get("peak_id")
            expected = named_channel_loss(hit["channel"], source["adduct"])
            if not expected or peak not in direct:
                continue
            observed = {r["loss_formula"] for r in direct[peak]}
            if expected not in observed:
                mismatches[peak, expected] = sorted(observed)
            elif hit.get("compound"):
                aligned[name, hit["compound"]].add((peak, expected))

    grouped = defaultdict(set)
    for peak, rows in direct.items():
        for row in rows:
            if row["loss_formula"] in listed:
                grouped[peak, row["loss_formula"]].add(row["candidate_id"])
    if not grouped:
        return {}
    losses = [dict(peak_id=peak, loss_formula=loss, is_strong=strength.get(peak),
                   listed_by=sorted(listed[loss]), loss_candidate_ids=sorted(ids))
              for (peak, loss), ids in sorted(grouped.items())]
    same_reference = []
    for (name, compound), hits in sorted(aligned.items()):
        peaks = sorted({peak for peak, _ in hits})
        if len(peaks) > 1 and len({formula for _, formula in hits}) > 1:
            same_reference.append(dict(subtype=name, compound=compound, peak_ids=peaks))
    return dict(losses=losses, same_reference=same_reference,
                mz_only=[dict(peak_id=peak, expected=expected, observed=observed)
                         for (peak, expected), observed in sorted(mismatches.items())])


def with_relative_channels(matrix, plan):
    """Enrich the first request only. Keep the original matrix for budget fallback."""
    if not plan.get("bound_sources"):
        return matrix
    records = plan["required_records"]
    visible = records if plan["full_review_reasons"] else plan["packet"]
    peaks = {row["peak_id"] for row in visible["peaks"]}
    visible_ids = {row["candidate_id"] for row in visible["strict_relations"]}
    direct = defaultdict(lambda: defaultdict(list))
    for row in records["strict_relations"]:
        peak = row["assignment_fields"]["peak_id"]
        if row["source_kind"] == "precursor" and row["candidate_id"] in visible_ids and peak in peaks:
            direct[_branch(row)][peak].append(row)
    strength = {_branch(b): {p["peak_id"]: p["is_strong"] for p in b["peaks"]}
                for b in records.get("strong_peak_coverage", ())}
    result = []
    for group in matrix:
        branch = _branch(group)
        sources = {r["subtype"]: r for r in plan["bound_sources"]
                   if _branch(r) == branch and r["subtype"] in group["subtypes"]
                   and r["missing_peak_applicability"].get("status") == "recorded"}
        context = _relative_channels(sources, direct[branch], strength.get(branch, {}))
        if not context:
            result.append(group)
            continue
        ties = []
        for names in group["indistinguishable_groups"]:
            parts = defaultdict(list)
            for name in names:
                key = tuple(name in r["listed_by"] for r in context["losses"])
                parts[key].append(name)
            ties.extend(part for part in parts.values() if len(part) > 1)
        result.append(dict(group, relative_channels=context, indistinguishable_groups=ties))
    return result


def _references(sources, visible_peaks, direct, strength):
    # Multiple standards and a cross-table copy of the same observed channel
    # share one row. Source tables can have different names from the subtypes.
    tables = {r["missing_peak_applicability"]["reference_table"]: name
              for name, r in sources.items() if r["missing_peak_applicability"].get("reference_table")}
    supports, counters = defaultdict(set), defaultdict(set)
    for name, source in sources.items():
        for hit in source["diagnostic_hits"]:
            if hit.get("peak_id") in visible_peaks:
                supports[hit["peak_id"], hit["channel"]].add(name)
        for hit in source["contrasting_channels"]:
            key = hit.get("peak_id"), hit["channel"]
            rival = tables.get(hit.get("source_class"))
            if key[0] in visible_peaks and rival and rival != name:
                counters[key, rival].add(name)
    for (peak, channel), names in sorted(supports.items()):
        against = set().union(*(counters.get(((peak, channel), name), ()) for name in names)) - names
        adduct = sources[min(names)]["adduct"]
        loss = named_channel_loss(channel, adduct)
        matches = [r["candidate_id"] for r in direct.get(peak, ()) if r["loss_formula"] == loss]
        relative = channel.strip().replace("−", "-").startswith("[M-")
        ref = dict(kind="reference", peak_id=peak, channel=channel, is_strong=strength.get(peak, False))
        if relative and not matches:
            yield dict(ref, pending=sorted(names),
                       applicability="absolute_mz_only" if loss else "loss_unparsed")
        elif len(sources) == 1:
            yield dict(ref, pending=sorted(names), applicability="no_comparable_source")
        else:
            yield dict(ref, support=sorted(names), counter_reference=sorted(against), loss_candidate_ids=sorted(matches),
                       applicability="aligned_composition" if matches else "reference_only")


def _unit_matches(branch, subtypes, screen, direct):
    by_id = {r["candidate_id"]: (peak, r) for peak, rows in direct.items() for r in rows}
    units = defaultdict(set)
    for source in screen["rows"]:
        if (source["formula_candidate_id"] != branch[0] or source["subtype"] not in subtypes
                or source.get("precursor_hypothesis_id", branch[1]) != branch[1]):
            continue
        options = {o["option_id"] for o in source["composition_options"]}
        for match in source.get("direct_unit_loss_matches", ()):
            key = match["loss_candidate_id"]
            if key not in by_id or match["option_id"] not in options:
                continue
            peak, relation = by_id[key]
            if all(match[field] == relation[field] for field in ("observation_id", "to_fragment_id", "loss_formula")):
                units[peak, key].add(source["subtype"])
    for (peak, key), names in sorted(units.items()):
        yield dict(kind="unit_loss", peak_id=peak, loss_candidate_id=key,
                   support=sorted(names), applicability="composition_only")


def _binding(row):
    return row["rule_key"], row["peak_id"], row["fragment_candidate_id"], row.get("loss_candidate_id")


def _rules(branch, subtypes, execution, records, allowed_rules):
    exceptions = defaultdict(set)
    for finding in prefetched_kg_findings(execution):
        if _branch(finding) == branch and finding["observations"]:
            exceptions[_binding(finding)].update(o["observation_id"] for o in finding["observations"]
                                                 if o["relation"] in _EXCEPTION_LINKS)
    executed = set()
    for check in execution.get("checks", ()):
        if _branch(check) != branch:
            continue
        executed.add(check["rule_key"])
        scoped = subtypes.intersection(check["in_scope_subtypes"])
        if not scoped:
            continue
        status = check["status"]
        supports = scoped.intersection(check["supporting_subtypes"]) if status == "conditional_support" else set()
        if "conflict" in check["experiment_scope"].values():
            status, supports = "out_of_scope", set()
        for signal in check["signals"]:
            rule, peak, fragment, loss = _binding(dict(signal, rule_key=check["rule_key"]))
            # An executed conditional comparison can be bound through its channel
            # observations even when no citable Markdown rule was injected.
            program_only = (check.get("conditional_only") and status == "conditional_support"
                            and (rule, peak, fragment, loss) in exceptions)
            bound = program_only if check.get("conditional_only") else check.get("rule_ref") in allowed_rules
            signal_support = supports if bound else set()
            row = dict(kind="rule", peak_id=peak, rule_key=rule, fragment_candidate_id=fragment,
                       applicability=status if bound else "unbound_rule", support=sorted(signal_support),
                       condition_refs=check["unverified_conditions"],
                       exception_refs=sorted(exceptions.get((rule, peak, fragment, loss), ())))
            if check.get("conditional_only"):
                row["conditional_only"] = True
            elif check.get("rule_ref") in allowed_rules:
                row["rule_ref"] = check["rule_ref"]
            if loss:
                row["loss_candidate_id"] = loss
            if signal.get("competing_loss_candidate_ids"):
                row["alternative_loss_ids"] = signal["competing_loss_candidate_ids"]
            if scoped - signal_support:
                row["pending"] = sorted(scoped - signal_support)
            yield row
    # A catalog match without execution only establishes ion identity.
    for item in records["diagnostic_rule_catalog"]:
        if (_branch(item) != branch or item["rule_key"] in executed or item["rule_ref"] not in allowed_rules):
            continue
        scope = subtypes.intersection(item["subtypes"])
        if scope:
            yield dict(kind="rule", peak_id=item["peak_id"], rule_key=item["rule_key"],
                       fragment_candidate_id=item["fragment_candidate_id"], rule_ref=item["rule_ref"],
                       applicability="ion_only", support=[], pending=sorted(scope))


def build_candidate_matrix(plan, payload):
    """Keep the full audit in the original namespaces. Omitted cells are unknown."""
    packet = plan["packet"]
    full = bool(plan["full_review_reasons"])
    records = plan["required_records"]
    visible = records if full else packet
    allowed_rules = {r["evidence_id"] for r in (payload if full else packet)["rules"]}
    visible_peaks = {p["peak_id"]: p for p in visible["peaks"]}
    strengths = {_branch(b): {p["peak_id"]: p["is_strong"] for p in b["peaks"]}
                 for b in records.get("strong_peak_coverage", ())}
    visible_losses = {r["candidate_id"] for r in visible["strict_relations"]}
    conditions = records["conditions"]
    sources = defaultdict(dict)
    for row in plan["bound_sources"]:
        if row["missing_peak_applicability"].get("status") == "recorded":
            sources[_branch(row)][row["subtype"]] = row
    relations = defaultdict(list)
    for row in records["strict_relations"]:
        if row["candidate_id"] in visible_losses:
            relations[_branch(row)].append(row)

    matrix = []
    for branch, names in sorted(eligible_scaffold_subtypes(plan, payload).items()):
        if len(names) < 2 or not branch[1]:
            continue
        rows = sources[branch]
        available = {name: rows[name] for name in sorted(names & rows.keys())}
        direct = defaultdict(list)
        for relation in relations[branch]:
            if relation["source_kind"] == "precursor":
                direct[relation["assignment_fields"]["peak_id"]].append(relation)
        strength = strengths.get(branch, {})
        rules = list(_rules(branch, names, plan.get("program_rule_execution", {}), visible, allowed_rules))
        checked = {(r["peak_id"], name) for r in rules for name in r["support"]}
        strict_peaks = {r["assignment_fields"]["peak_id"] for r in relations[branch]}
        shared, differences, pending, weak_only = [], [], [], set()
        evidence = [
            *_references(available, visible_peaks, direct, strength),
            *_unit_matches(branch, names, payload["scaffold_screen"], direct),
            *rules,
        ]
        for row in evidence:
            peak = row["peak_id"]
            row.setdefault("is_strong", strength.get(peak, False))
            if not row.get("support"):
                pending.append(row)
            elif set(row["support"]) == (available.keys() if row["kind"] == "reference" else names):
                shared.append(row)
            elif (row["kind"] == "reference" and not row["is_strong"] and peak not in strict_peaks
                  and not any((peak, name) in checked for name in row["support"])
                  and (pct := visible_peaks[peak].get("relative_intensity_pct")) is not None
                  and Decimal(str(pct)) < 1):
                # Keep raw observations available. They cannot split otherwise identical columns.
                weak_only.add(peak)
            else:
                differences.append(row)
        # Equivalent columns indicate ties in these observations alone. Never
        # infer a negative cell from an absent table, rule or missing peak.
        signatures = defaultdict(list)
        for name in sorted(names):
            signature = tuple((name in r["support"], name in r.get("counter_reference", ()))
                              for r in differences)
            signatures[signature].append(name)
        matrix.append(dict(formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1],
            subtypes=sorted(names), shared=dict(strict_composition_count=len(relations[branch]), rows=shared),
            differences=differences, pending=pending, unverified_sources=sorted(names - available.keys()),
            **({"weak_reference_only": sorted(weak_only)} if weak_only else {}),
            indistinguishable_groups=[g for g in signatures.values() if len(g) > 1],
            condition_refs=[field for field in ("collision_energy_status", "instrument_status",
                            "experiment_comparability") if conditions[field] in ("unknown", "unverified")],
            evidence_refs=records["evidence_refs"]))
    return matrix


def comparison_lookup(matrix, request, visible_peaks, sources, payload):
    """Pick a disagreement that can be inspected within an existing local review."""
    current = defaultdict(list)
    for row in request["candidates"]:
        current[row["formula_candidate_id"]].append(row["subtype"])
    targets = {(*_branch(t), t["subtype"]): t for t in request["candidate_targets"]}
    options = []
    for group in matrix:
        branch = _branch(group)
        for row in group["differences"]:
            peak = row["peak_id"]
            if peak not in visible_peaks or row["kind"] != "reference":
                continue
            for first in current[branch[0]]:
                if first not in group["subtypes"] or first in group["unverified_sources"]:
                    continue
                for rival in group["subtypes"]:
                    target = targets.get((*branch, rival))
                    if (not target or first == rival or rival in group["unverified_sources"]
                            or peak not in target["support_peak_ids"]):
                        continue
                    if (first in row["support"]) == (rival in row["support"]):
                        continue
                    # Inspect an explicit rival channel before a one-sided hit.
                    # This is a lookup order only, never a scaffold score.
                    pair = [first, rival]
                    priority = (not set(pair).intersection(row["counter_reference"]),
                                peak not in target["retention_anchor_peak_ids"],
                                row["applicability"] != "aligned_composition")
                    options.append((priority, branch, pair, peak, row))
    for _, branch, pair, peak, row in sorted(options, key=lambda opt: opt[0]):
        if not any((f["candidate_id"], f["precursor_hypothesis_id"]) == branch
                   for f in payload["formula_candidates"]):
            continue
        sides = [dict(subtype=source["subtype"],
                      reference_hits=[hit for hit in source["diagnostic_hits"] if hit.get("peak_id") == peak])
                 for source in sources if _branch(source) == branch and source["subtype"] in pair]
        if len(sides) != 2 or {side["subtype"] for side in sides} != set(pair):
            continue
        sides.sort(key=lambda side: pair.index(side["subtype"]))
        if not any(hit["channel"] == row["channel"] for side in sides if side["subtype"] in row["support"]
                   for hit in side["reference_hits"]):
            continue
        return dict(query=dict(op="compare_scaffolds", formula_candidate_id=branch[0],
                               precursor_hypothesis_id=branch[1], subtypes=pair, peak_id=peak,
                               channel=row["channel"], applicability=row["applicability"]),
                    scaffolds=sides, evidence_refs=payload["scaffold_screen"]["evidence_refs"])
    return None
