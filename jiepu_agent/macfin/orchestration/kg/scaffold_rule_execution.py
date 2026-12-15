"""Execute the structured S3 clauses and hydrate only ranking-relevant KG records."""

from collections import defaultdict
from decimal import Decimal
import re

from .scaffold_kg_store import (
    load_scaffold_channel_observations,
    load_scaffold_rule_catalog,
    match_scaffold_channels,
)
from ..spectrum.spectrum_evidence import fragment_mass_tier


_FRAGMENT_WINDOW = Decimal("0.01")
_MAX_LOOKUP_TARGETS = 4
_SCOPE_PATTERNS = {
    "ionization": re.compile(r"\b(ESI|APCI|APPI|DART|MALDI)\b", re.IGNORECASE),
    "activation": re.compile(r"\b(CID|HCD|ECD|ETD|UVPD)\b", re.IGNORECASE),
}
_EXCEPTION_LINKS = {"reported_counterexample", "alternative_channel", "specificity_counterexample"}


def _catalog():
    graph = load_scaffold_rule_catalog()
    if graph["schema_version"] != 1:
        raise ValueError("S3 结构化规则图谱版本不一致")
    for key, rule in graph["rules"].items():
        policy = rule.get("execution", {})
        minima = policy.get("minimum_modifications")
        floor = policy.get("minimum_relative_intensity_pct", 0)
        if (policy.get("peak") not in ("product", "base_product") or not policy.get("caution")
                or type(floor) not in (int, float) or not 0 <= floor <= 100
                or type(policy.get("conditional_only", False)) is not bool
                or (floor and not policy.get("conditional_only"))
                or not isinstance(minima, dict) or any(type(n) is not int or n < 1 for n in minima.values())
                or bool(rule.get("diagnostic_ion")) == bool(rule.get("neutral_losses"))
                or not rule.get("scope", {}).get("subtype") or key not in graph["sections"]):
            raise ValueError(f"S3 规则执行条件缺失或不兼容，请重建图谱：{key}")
    return graph


def _branch(row):
    return row["formula_candidate_id"], row["precursor_hypothesis_id"]


def _rule_source(graph, key):
    section = graph["sections"][key]
    return graph["sources"][section["source_id"]]["path"].removeprefix("jiepu_agent/")


def eligible_scaffold_subtypes(plan, payload):
    excluded = set(payload.get("excluded_families", ()))
    allowed = set(payload.get("allowed_backtrack_families", ()))
    eligible = defaultdict(set)
    for row in plan["candidates"]:
        family = row["family_id"]
        if row["status"] == "eligible" and family not in excluded and (not allowed or family in allowed):
            eligible[_branch(row)].add(row["subtype"])
    return eligible


def _experiment(card):
    details = " ".join(filter(None, (card.spectrum.instrument, card.spectrum.collision_energy_description)))
    methods = {}
    for field, pattern in _SCOPE_PATTERNS.items():
        values = {item.upper() for item in pattern.findall(details)}
        methods[field] = next(iter(values)) if len(values) == 1 else None
    return methods


def _scope_checks(rule, adduct, method):
    scope = rule["scope"]
    polarity = {"+": "positive", "-": "negative"}.get(adduct[-1:])
    experiment = dict(method, adduct=adduct, polarity=polarity)
    return {name: ("unknown" if not (measured := experiment.get(name))
                   else "match" if measured in allowed else "conflict")
            for name, allowed in scope.items() if name != "subtype"}


def _observed_products(card, precursor_mz):
    return {peak.peak_id: peak.relative_intensity_pct for peak in card.spectrum.peaks
            if peak.mz < precursor_mz - _FRAGMENT_WINDOW and peak.relative_intensity_pct > 0}


def _strict_ions(card, branches, products):
    signals = defaultdict(list)
    formulas = {formula.candidate_id: formula.precursor_hypothesis_id for formula in card.formula_candidates}
    for fragment in card.fragment_formula_candidates:
        branch = (fragment.formula_candidate_id, formulas.get(fragment.formula_candidate_id))
        if (branch in branches and fragment.peak_id in products[branch[1]]
                and fragment_mass_tier(fragment.model_dump()) == "strict"):
            signals[(*branch, fragment.ion_formula, fragment.charge)].append(dict(
                peak_id=fragment.peak_id, fragment_candidate_id=fragment.candidate_id))
    return signals


def _precursor_facts(composition_evidence, products, hypotheses):
    """Accept only the current precursor's verified composition difference."""
    for group in composition_evidence:
        branch = group.formula_candidate_id, group.precursor_hypothesis_id
        if group.peak_id not in products.get(branch[1], ()):
            continue
        hypothesis = hypotheses[branch[1]]
        charge = {"+": 1, "-": -1}.get((hypothesis.adduct or "")[-1:])
        for fact in group.alternatives:
            if (fact.source_kind == "precursor" and fact.source_mz == hypothesis.mz
                    and fact.fragment_charge == charge and getattr(fact, "from_fragment_id", None) is None):
                yield branch, group.peak_id, fact


def _fragment_loss_facts(composition_evidence):
    for group in composition_evidence:
        branch = group.formula_candidate_id, group.precursor_hypothesis_id
        for fact in group.alternatives:
            if fact.source_kind == "fragment":
                signature = round(fact.source_mz), fact.loss_formula, fact.fragment_ion_formula, fact.fragment_charge
                yield branch, group.peak_id, fact, signature


def _indexed_signals(ions, composition_evidence, products, hypotheses):
    direct = list(_precursor_facts(composition_evidence, products, hypotheses))
    alternatives = list(_fragment_loss_facts(composition_evidence))
    ion_channels, loss_channels, alternative_channels = match_scaffold_channels(
        {(formula, charge) for _, _, formula, charge in ions},
        {(fact.loss_exact_mass, fact.loss_formula) for _, _, fact in direct},
        {signature for _, _, _, signature in alternatives},
    )
    matched = defaultdict(list)
    for (formula_id, hid, formula, charge), signals in ions.items():
        for channel in ion_channels.get((formula, charge), ()):
            matched[(formula_id, hid, channel["rule_key"])].extend((signal, channel) for signal in signals)
    for branch, peak_id, fact in direct:
        for channel in loss_channels.get((fact.loss_exact_mass, fact.loss_formula), ()):
            signal = dict(peak_id=peak_id, fragment_candidate_id=fact.fragment_candidate_id,
                          loss_candidate_id=fact.loss_candidate_id, loss_formula=fact.loss_formula,
                          nominal_loss_da=channel["nominal_loss_da"])
            matched[(*branch, channel["rule_key"])].append((signal, channel))
    bound = defaultdict(list)
    for branch, peak_id, fact, signature in alternatives:
        for channel in alternative_channels.get(signature, ()):
            bound[(*branch, channel["rule_key"], peak_id, fact.fragment_candidate_id)].append(fact.loss_candidate_id)
    return matched, bound


def _compatible_options(payload, minimum, formula_branches):
    """All requirements must hold in a single option, never split across candidates."""
    supported = set()
    for row in payload.get("scaffold_screen", {}).get("rows", ()):
        fid = row["formula_candidate_id"]
        hid = row.get("precursor_hypothesis_id") or formula_branches.get(fid)
        if hid != formula_branches.get(fid):
            continue
        for option in row["composition_options"]:
            counts = {mod["name"]: mod["count"] for mod in option["modifications"]}
            if all(counts.get(name, 0) >= count for name, count in minimum.items()):
                supported.add((fid, hid, row["subtype"]))
                break
    return supported


def _channel_evidence(graph, channels, bindings):
    loaded = load_scaffold_channel_observations(channels) if channels else {}
    if set(loaded) != set(channels):
        raise ValueError("S3 已命中规则通道缺少可追溯的观测索引")
    records = []
    for channel_id, channel in channels.items():
        rule = graph["rules"][channel["rule_key"]]
        observations = []
        nominal = channel.get("nominal_loss_da")
        expected = {(row["observation_id"], row["relation"]) for row in rule["observation_links"]
                    if _observation_for_channel(graph["observations"][row["observation_id"]], nominal,
                                                rule["execution"]["peak"])}
        indexed = [(row["observation_id"], row["relation"]) for row in loaded[channel_id]]
        if set(indexed) != expected or len(indexed) != len(expected):
            raise ValueError(f"S3 规则通道 {channel_id} 的观测索引与已核对来源不一致")
        for row in loaded[channel_id]:
            observation = dict(row["observation"])
            if nominal is not None and "ms2_products" in observation:
                observation["ms2_products"] = [product for product in observation["ms2_products"]
                                               if product["nominal_loss_da"] == nominal]
            observations.append(dict(observation_id=row["observation_id"], relation=row["relation"],
                                     doi=row["doi"], **observation))
        records.append(dict(channel_id=channel_id, rule_key=channel["rule_key"],
                            conditions=rule["conditions"], source_sections=rule["source_sections"],
                            paper_locator=rule["paper_locator"], observations=observations))
    return dict(channels=records, bindings=bindings)


def evaluate_scaffold_rules(card, plan, payload, composition_evidence):
    """Bind observed signals to active branches before exposing any rule result."""
    graph = _catalog()
    rules = graph["rules"]
    eligible = eligible_scaffold_subtypes(plan, payload)
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    formula_branches = {f.candidate_id: f.precursor_hypothesis_id for f in card.formula_candidates}
    branches = {(fid, hid) for fid, hid in eligible if hid in hypotheses and formula_branches.get(fid) == hid}
    products = {hid: _observed_products(card, hypotheses[hid].mz) for hid in {h for _, h in branches}}
    ions = _strict_ions(card, branches, products)
    matched, bound_alternatives = _indexed_signals(ions, composition_evidence, products, hypotheses)
    maxima = {hid: max(values.values(), default=0) for hid, values in products.items()}
    sources = {}
    refs = {row["source"]: row["evidence_id"] for row in payload.get("rules", ())}
    method = _experiment(card)
    checks = []
    channels, bindings = {}, []
    for key, rule in rules.items():
        allowed = set(rule["scope"]["subtype"])
        policy = rule["execution"]
        minimum = policy["minimum_modifications"]
        compatible = _compatible_options(payload, minimum, formula_branches) if minimum else None
        floor = Decimal(str(policy.get("minimum_relative_intensity_pct", 0)))
        conditional_only = policy.get("conditional_only", False)
        for formula_id, hid in sorted(branches):
            branch = formula_id, hid
            in_scope = allowed & eligible[branch]
            scoped = _scope_checks(rule, hypotheses[hid].adduct or "", method)
            if any(scoped.get(field) == "conflict" for field in ("polarity", "adduct")):
                continue
            sources[key] = _rule_source(graph, key)
            if conditional_only and (not in_scope or scoped.get("adduct") != "match"):
                continue
            experiment_conflict = "conflict" in scoped.values()
            indexed = matched.get((*branch, key), ())
            plausible = (in_scope if compatible is None else
                         {name for name in in_scope if (*branch, name) in compatible})
            matches = []
            for signal, channel in indexed:
                intensity = products[hid][signal["peak_id"]]
                if intensity < floor or policy["peak"] == "base_product" and intensity != maxima[hid]:
                    continue
                competing = bound_alternatives.get((*branch, key, signal["peak_id"], signal["fragment_candidate_id"]), ())
                matches.append(dict(signal, competing_loss_candidate_ids=sorted(competing)))
                if in_scope and not experiment_conflict and (plausible or not conditional_only):
                    channel_id = channel["channel_id"]
                    channels.setdefault(channel_id, channel)
                    bindings.append(dict(channel_id=channel_id, formula_candidate_id=formula_id,
                                         precursor_hypothesis_id=hid, peak_id=signal["peak_id"],
                                         fragment_candidate_id=signal["fragment_candidate_id"],
                                         loss_candidate_id=signal.get("loss_candidate_id")))
            # No absence inference for conditional contrasts. Keep the evaluated
            # identifiers in the audit without appending empty per-branch rows.
            if conditional_only and not matches:
                continue
            status = ("out_of_scope" if not in_scope or experiment_conflict else
                      "conditional_support" if matches and plausible else "condition_unverified" if matches else "no_signal")
            check = dict(rule_key=key, formula_candidate_id=formula_id, precursor_hypothesis_id=hid,
                         status=status, in_scope_subtypes=sorted(in_scope),
                         out_of_scope_subtypes=sorted(eligible[branch] - allowed),
                         eligible_subtypes=sorted(eligible[branch]),
                         supporting_subtypes=sorted(plausible) if status == "conditional_support" else [],
                         signals=matches, experiment_scope=scoped,
                         unverified_conditions=sorted(rule["structural_conditions"]) +
                         [name for name, state in scoped.items() if state == "unknown"],
                         limits=policy["caution"])
            if matches:
                check["required_structure"] = rule["structural_conditions"]
            if conditional_only:
                check["conditional_only"] = True
                if floor:
                    check["minimum_relative_intensity_pct"] = policy["minimum_relative_intensity_pct"]
            if "reference_experiment" in rule:
                check["reference_experiment"] = rule["reference_experiment"]
                check["unverified_conditions"].append("reference_experiment_comparability")
            if sources[key] in refs:
                check["rule_ref"] = refs[sources[key]]
            checks.append(check)
    return dict(evaluated_rule_ids=list(sources), checks=checks, rule_sources=sources,
                channel_evidence=_channel_evidence(graph, channels, bindings))


def _candidate_fields(row):
    if isinstance(row, dict):
        return row["formula_candidate_id"], row["subtype"], row["candidate_id"]
    return row.formula_candidate_id, row.subtype, row.candidate_id


def _observation_for_channel(observation, nominal, peak="product"):
    return nominal is None or any(product["nominal_loss_da"] == nominal
                                  and (peak == "product" or Decimal(product["relative_intensity_pct"]) == 100)
                                  for product in observation.get("ms2_products", ()))


def _observation_links(graph, key, signal):
    return [row for row in graph["rules"][key]["observation_links"]
            if row["relation"] in _EXCEPTION_LINKS and _observation_for_channel(
                graph["observations"][row["observation_id"]], signal.get("nominal_loss_da"),
                graph["rules"][key]["execution"]["peak"])]


def _signal_binding(formula_id, hid, signal):
    return formula_id, hid, signal["peak_id"], signal["fragment_candidate_id"], signal.get("loss_candidate_id")


def prefetched_kg_findings(execution):
    evidence = execution.get("channel_evidence", {})
    channels = {row["channel_id"]: row for row in evidence.get("channels", ())}
    return [dict(binding, rule_key=channels[binding["channel_id"]]["rule_key"],
                 observations=channels[binding["channel_id"]]["observations"])
            for binding in evidence.get("bindings", ())]


def rank_kg_targets(execution, plan, candidates):
    """Choose precise counterexample lookups for evidence that separates viable rivals."""
    if not candidates:
        return []
    first_formula, first_subtype, first_id = _candidate_fields(candidates[0])
    candidate_ids = {(fid, subtype): cid for fid, subtype, cid in map(_candidate_fields, candidates)}
    first_branches = {_branch(row) for row in plan["candidates"]
                      if row["formula_candidate_id"] == first_formula and row["subtype"] == first_subtype
                      and row["status"] == "eligible"}
    prefetch = {(*_signal_binding(*_branch(row), row), row["rule_key"]): row
                for row in prefetched_kg_findings(execution)}
    graph = _catalog() if "channel_evidence" not in execution else None
    ranked = {}
    for check in execution["checks"]:
        # Conditional-only comparisons carry their counterexamples in the first
        # packet. They must never open a separate ranking call or promote a rival.
        if (check.get("conditional_only") or check["status"] != "conditional_support"
                or _branch(check) not in first_branches):
            continue
        key = check["rule_key"]
        supporting = set(check["supporting_subtypes"])
        outside = set(check["out_of_scope_subtypes"])
        rivals = outside if first_subtype in supporting else supporting if first_subtype in outside else ()
        for rival in sorted(rivals, key=lambda name: ((first_formula, name) not in candidate_ids, name)):
            supported_type, opposed_type = (first_subtype, rival) if first_subtype in supporting else (rival, first_subtype)
            for signal in check["signals"]:
                prior = prefetch.get((*_signal_binding(*_branch(check), signal), key))
                links = [row for row in prior["observations"] if row["relation"] in _EXCEPTION_LINKS] if prior else (
                    _observation_links(graph, key, signal) if graph is not None else [])
                if not links:
                    continue
                lookup_key = key, first_formula, check["precursor_hypothesis_id"], signal["peak_id"]
                supported_id = candidate_ids.get((first_formula, supported_type))
                # This permits reassessment only. Structural prerequisites remain unverified at S3.
                can_promote = bool(supported_id and supported_id != first_id
                                   and set(check["experiment_scope"].values()) == {"match"}
                                   and "reference_experiment" not in check
                                   and not signal["competing_loss_candidate_ids"]
                                   and not all(row["relation"] == "specificity_counterexample" for row in links))
                target = dict(rule_key=key, formula_candidate_id=first_formula,
                    precursor_hypothesis_id=check["precursor_hypothesis_id"], peak_id=signal["peak_id"],
                    supported_subtype=supported_type, opposing_subtype=opposed_type,
                    supported_candidate_id=supported_id,
                    opposing_candidate_id=candidate_ids.get((first_formula, opposed_type)),
                    competing_candidate_id=first_id, competing_subtype=first_subtype, can_promote=can_promote,
                    observation_ids=[row["observation_id"] for row in links], signal=signal, limits=check["limits"])
                if prior:
                    target["channel_id"] = prior["channel_id"]
                ranked.setdefault(lookup_key, target)
    return list(ranked.values())[:_MAX_LOOKUP_TARGETS]


def lookup_scaffold_kg(targets):
    """Read only the observations linked to each requested rule and signal."""
    channel_ids = {row["channel_id"] for row in targets if "channel_id" in row}
    indexed = load_scaffold_channel_observations(channel_ids) if channel_ids else {}
    graph = _catalog() if any("channel_id" not in row for row in targets) else None
    hydrated = []
    for target in targets:
        requested = set(target["observation_ids"])
        if "channel_id" in target:
            matching = indexed.get(target["channel_id"], ())
        else:
            matching = [dict(link, observation=graph["observations"][link["observation_id"]],
                             doi=graph["publications"][graph["observations"][link["observation_id"]]["publication_id"]]["doi"])
                        for link in _observation_links(graph, target["rule_key"], target["signal"])]
        observations = []
        for link in matching:
            observation = link["observation"]
            if (link["observation_id"] not in requested or link["relation"] not in _EXCEPTION_LINKS
                    or not _observation_for_channel(observation, target["signal"].get("nominal_loss_da"))):
                continue
            selected = {field: observation[field] for field in (
                "compound", "reported_product_mz", "ion_formula", "reported_channel", "note",
                "standard_number", "free_hydroxy_count", "methoxy_count", "paper_locator") if field in observation}
            if "ms2_products" in observation:
                selected["ms2_products"] = [product for product in observation["ms2_products"]
                                            if product["nominal_loss_da"] == target["signal"]["nominal_loss_da"]]
            observations.append(dict(observation_id=link["observation_id"], relation=link["relation"],
                                     **selected, doi=link["doi"]))
        if observations:
            hydrated.append(dict(target, observations=observations))
    return hydrated
