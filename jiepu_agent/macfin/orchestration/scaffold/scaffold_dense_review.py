"""Lossless joins for a single, dense S3 branch, tried only after the normal input exceeds budget."""
from decimal import Decimal
from itertools import groupby


INSTRUCTIONS = (
    "\n复核包若有joined_edges，strict_relations按目标分组，每组为[assignment_peak_id,to_fragment_id,边列表]。"
    "边按edge_columns读，末列缺省表示no_match，有1表示available。观测与边共用observation_id。"
    "来源碎片为空是直接前体损失，差量见direct_delta_da。片间差量由两端峰的m/z相减，"
    "error_mda取与loss_pair精确质量差的绝对值×1000，error_overrides优先。均已严核，无需自行计算。"
    "用组内目标峰、目标碎片及同一边的原始candidate_id和observation_id填写归属。"
)


def _mass_error(delta, mass):
    # The same float operation and Decimal JSON spelling as the loss ledger.
    return str(Decimal(str(abs(float(delta) - float(mass)) * 1000)))


def _shared(rows, keys):
    first = {key: rows[0][key] for key in keys}
    if any(row[key] != first[key] for row in rows for key in keys):
        raise ValueError("Several branches or evidence sources")
    return first


def join_edges(recipe, required):
    """A one-to-one join only. Ambiguous and additional observations keep the normal layout."""
    relations, observations = required["strict_relations"], required["observations"]
    if not relations or len(relations) != len(observations):
        return False
    seen = {r["observation_id"]: r for r in observations}
    if len(seen) != len(observations) or {r["observation_id"] for r in relations} != seen.keys():
        return False
    masses = recipe["loss_formula_mass_pairs"]["rows"]
    meta = dict(relation_columns=list(relations[0]), observation_columns=list(observations[0]),
                relation_defaults=_shared(relations, ("formula_candidate_id", "precursor_hypothesis_id", "evidence_refs")),
                observation_defaults=_shared(observations, ("precursor_hypothesis_id", "tolerance_mda", "evidence_refs")),
                edge_columns=["candidate_id", "observation_id", "from_fragment_id", "loss_pair", "available"],
                direct_delta_da={}, error_overrides={})
    groups = []
    for target, rows in groupby(relations, lambda r: (r["assignment_peak_id"], r["to_fragment_id"])):
        edges = []
        for row in rows:
            oid, pair = row["observation_id"], row["loss_pair"]
            delta = seen[oid]["delta_da"]
            if row["from_fragment_id"] is None:
                meta["direct_delta_da"][oid] = delta
            if row["error_mda"] != _mass_error(delta, masses[pair][1]):
                meta["error_overrides"][oid] = row["error_mda"]
            edge = [row["candidate_id"], oid, row["from_fragment_id"], pair]
            if row["library_match_status"] == "available":
                edge.append(1)
            edges.append(edge)
        groups.append([*target, edges])
    required["strict_relations"] = groups
    required["observations"] = []
    recipe["joined_edges"] = meta
    return True


def expand_edges(recipe, context):
    meta = recipe["joined_edges"]
    required = context["scaffold_required_records"]
    masses = recipe["loss_formula_mass_pairs"]["rows"]
    mz = {r["peak_id"]: float(r["mz"]) for r in context["peaks"]}
    fragments = {r["candidate_id"]: r["peak_id"] for r in context["fragment_formula_candidates"]}
    relations, observations = [], {}
    for peak, target, rows in required["strict_relations"]:
        if fragments[target] != peak:
            raise ValueError("Mismatched target fragment")
        for candidate, oid, source, pair, *flag in rows:
            if (oid in observations or flag not in ([], [1]) or type(pair) is not int
                    or not 0 <= pair < len(masses)):
                raise ValueError("Invalid S3 edge")
            status = "available" if flag else "no_match"
            start = fragments[source] if source is not None else None
            delta = str(mz[start] - mz[peak]) if start is not None else meta["direct_delta_da"][oid]
            error = meta["error_overrides"].get(oid, _mass_error(delta, masses[pair][1]))
            obs = dict(meta["observation_defaults"], observation_id=oid, from_peak_id=start,
                       to_peak_id=peak, delta_da=delta, match_status=status)
            rel = dict(meta["relation_defaults"], candidate_id=candidate, observation_id=oid,
                       from_fragment_id=source, to_fragment_id=target, loss_pair=pair, error_mda=error,
                       source_kind="fragment" if start is not None else "precursor",
                       library_match_status=status, assignment_peak_id=peak)
            observations[oid] = {k: obs[k] for k in meta["observation_columns"]}
            relations.append({k: rel[k] for k in meta["relation_columns"]})
    required["strict_relations"] = relations
    required["observations"] = [observations[k] for k in sorted(observations, key=lambda oid: int(oid[4:]))]


SUMMARY_INSTRUCTIONS = (
    "fragment_summary.by_formula中各匹配峰列表用数字表示峰号p加四位数，二元组表示连续闭区间。"
    "scaffold_screen的composition_options为[option_id,修饰列表]，继承本行core_formula。"
    "修饰为[名称,数量]，元素增量见modification_deltas。"
)


def _runs(ids):
    numbers = (int(p.removeprefix("p")) for p in ids)
    result = []
    for _, group in groupby(enumerate(numbers), lambda pair: pair[1] - pair[0]):
        values = [n for _, n in group]
        result.append(values[0] if len(values) == 1 else [values[0], values[-1]])
    return result


def _peak_numbers(items):
    for item in items:
        if type(item) is int:
            yield item
        else:
            start, end = item
            if not 0 < start <= end <= 9999:
                raise ValueError("Invalid peak range")
            yield from range(start, end + 1)


def share_summaries(recipe, screen, formulas):
    deltas = {}
    for row in screen:
        options = []
        for option in row["composition_options"]:
            modifications = []
            for mod in option["modifications"]:
                deltas.setdefault(mod["name"], mod["element_deltas"])
                modifications.append([mod["name"], mod["count"]])
            options.append([option["option_id"], modifications])
        row["composition_options"] = options
    recipe["modification_deltas"] = deltas
    for row in formulas:
        for key in row:
            if key.endswith("matched_peak_ids"):
                row[key] = _runs(row[key])


def expand_summaries(recipe, context):
    deltas = recipe["modification_deltas"]
    for row in context["scaffold_screen"]["rows"]:
        row["composition_options"] = [
            dict(core_formula=row["core_formula"], modifications=[
                dict(name=name, count=count, element_deltas=deltas[name]) for name, count in mods
            ], option_id=identifier) for identifier, mods in row["composition_options"]]
    for row in context["fact_card"]["fragment_summary"]["by_formula"]:
        for key in row:
            if key.endswith("matched_peak_ids"):
                row[key] = [f"p{n:04d}" for n in _peak_numbers(row[key])]
