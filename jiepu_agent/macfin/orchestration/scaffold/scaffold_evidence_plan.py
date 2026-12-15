"""Build a scoped S3 comparison from the fact card before asking the model."""

import re
from collections import defaultdict
from decimal import Decimal

from ..spectrum.analysis_tools import excludes_methyl
from ..llm.model_paths import model_view
from .scaffold_channel_alignment import named_channel_loss, scope_reference_source
from .scaffold_constraints import core_element_excess
from ..spectrum.spectrum_evidence import fragment_mass_tier


STRONG_PEAK_PCT = Decimal("3")
PRECURSOR_WINDOW_DA = Decimal("0.005")
PEAK_FIELDS = ("peak_id", "mz", "relative_intensity_pct")
FRAGMENT_FIELDS = ("candidate_id", "formula_candidate_id", "peak_id", "ion_formula", "charge", "ppm_abs",
                   "theoretical_mz", "search_tolerance_ppm", "mass_match_tier", "evidence_refs")
OBSERVATION_FIELDS = ("observation_id", "precursor_hypothesis_id", "from_peak_id", "to_peak_id", "delta_da",
                      "tolerance_mda", "match_status", "evidence_refs")
MISSING_FIELDS = ("status", "availability_reason", "reference_table", "reference_table_label", "tolerance_ppm",
                  "tolerance_floor_mda", "required_conditions", "hard_veto_allowed", "total_missing_reference_entries",
                  "observation_matching", "contrast_matching", "scope")
LIMIT_HEADINGS = ("适用", "条件", "限制", "例外", "边界", "警告", "缺峰", "判据", "scope", "limit", "exception",
                  "condition", "caution", "against")
TEMPLATE_RULE_SUBTYPES = {
    "skills/flavonoid-pmf-msms/rules/pmf-chalcone-rda.md": {"chalcone", "dihydrochalcone"},
    "skills/flavonoid-pmf-msms/rules/pmf-flavanone-rda.md": {"flavanone", "flavanonol"},
}

RULE_SECTION_HEADING = re.compile(r"^##[ \t]+(?:规则[ \t]+)?([A-Za-z0-9]+-[\w-]+)(?=[：: \t\n])")


def _fields(row, names):
    return {name: row[name] for name in names if name in row}


def _json_row(item):
    return item if isinstance(item, dict) else item.model_dump(mode="json")


def _unique(values):
    return list(dict.fromkeys(values))


def _by_id(records, name):
    return {record[name]: record for record in map(_json_row, records)}


def _branch_sources(screen, formulas, hypotheses, evidence_refs, reasons):
    catalog = screen.get("catalog") or []
    if not catalog:
        reasons.append("registered_catalog_unavailable")
    source_rows = {(row["formula_candidate_id"], row.get("precursor_hypothesis_id"), row["subtype"]): row
                   for row in screen.get("source_evidence", ())}
    formula_hids = {f["candidate_id"]: f.get("precursor_hypothesis_id") for f in formulas}
    options = {(r["formula_candidate_id"], r.get("precursor_hypothesis_id", formula_hids.get(r["formula_candidate_id"])),
                r["subtype"]): r for r in screen.get("rows", ())}
    # A saved, unprojected screen must follow the same rules as a fresh one.
    blocked = defaultdict(set)
    for key, row in options.items():
        source = source_rows.get(key)
        choices = row.get("composition_options") or ()
        if (source and len(choices) == source["composition_option_count"]
                and row.get("core_formula", source["core_formula"]) == source["core_formula"]
                and not row.get("composition_options_truncated") and not row.get("omitted_composition_count")
                and excludes_methyl(choices)):
            blocked[key[:2]].add(source["missing_peak_applicability"].get("reference_table") or key[2])
    pair_conflicts = {(row["formula_candidate_id"], item["subtype"]): item["element_excess"]
                      for row in screen.get("core_pair_constraints", {}).get("rows", ())
                      for item in row.get("incompatible_pairs", ())}
    candidates, sources = [], {}
    for formula in formulas:
        formula_id = formula["candidate_id"]
        hypothesis_id = formula.get("precursor_hypothesis_id")
        hypothesis = hypotheses.get(hypothesis_id)
        if not hypothesis:
            reasons.append("active_precursor_unbound")
        for definition in catalog:
            subtype = definition["subtype"]
            key = (formula_id, hypothesis_id, subtype)
            source = source_rows.get(key)
            excess = pair_conflicts.get((formula_id, subtype))
            if excess is None:
                excess = core_element_excess(formula["formula"], definition["core_formula"])
            option_count = (source["composition_option_count"] if source is not None
                            else len(options.get(key, {}).get("composition_options") or ()))
            status = "hard_conflict" if excess else "eligible" if option_count else "template_gap"
            candidate = dict(formula_candidate_id=formula_id, precursor_hypothesis_id=hypothesis_id,
                             subtype=subtype, family_id=definition["family_id"], core_formula=definition["core_formula"],
                             status=status, evidence_refs=_unique([*formula.get("evidence_refs", ()), *evidence_refs]))
            if excess:
                candidate["element_excess"] = excess
            elif source is None or (source["family_id"], source["core_formula"]) != (definition["family_id"], definition["core_formula"]):
                if status == "eligible":
                    reasons.append("registered_pair_source_unbound")
            elif source["adduct"] != (hypothesis or {}).get("adduct"):
                if status == "eligible":
                    reasons.append("source_adduct_not_bound_to_precursor")
            else:
                candidate["composition_option_count"] = source["composition_option_count"]
                sources[key] = scope_reference_source(source, blocked.get(key[:2]))
            candidates.append(candidate)
    return candidates, sources


def _strict_relations(card, formulas, peaks, hypotheses, diagnostic_peaks, covered_branches, reasons, verified_loss_ids):
    formula_index = {row["candidate_id"]: row for row in formulas}
    fragments = _by_id(card.fragment_formula_candidates, "candidate_id")
    observations = _by_id(card.neutral_losses, "observation_id")
    by_peak, branch_fragments = defaultdict(list), defaultdict(list)
    for fragment in fragments.values():
        formula = formula_index.get(fragment["formula_candidate_id"])
        if formula:
            branch_fragments[(formula["candidate_id"], formula.get("precursor_hypothesis_id"), fragment["peak_id"])].append(fragment)
    for item in card.formula_loss_candidates:
        loss = _json_row(item)
        formula = formula_index.get(loss["formula_candidate_id"])
        if not formula:
            continue
        hypothesis_id = formula.get("precursor_hypothesis_id")
        hypothesis = hypotheses.get(hypothesis_id)
        target = fragments.get(loss["to_fragment_id"])
        observation = observations.get(loss["observation_id"])
        if not hypothesis:
            continue
        branch = (formula["candidate_id"], hypothesis_id)
        peak_id = (target or {}).get("peak_id") or (observation or {}).get("to_peak_id")
        peak = peaks.get(peak_id)
        is_diagnostic = peak_id in diagnostic_peaks.get(branch, ())
        if not peak or not (_strong(peak, hypothesis) or is_diagnostic):
            continue
        if not target or not observation or target["formula_candidate_id"] != branch[0]:
            if is_diagnostic and branch in covered_branches:
                reasons.append("mandatory_composition_binding_missing")
            continue
        if fragment_mass_tier(target) != "strict":
            continue
        source_id = loss.get("from_fragment_id")
        source = fragments.get(source_id)
        if (observation.get("precursor_hypothesis_id") != hypothesis_id
                or observation["to_peak_id"] != target["peak_id"]
                or (source_id is None and observation.get("from_peak_id") is not None)
                or (source_id and (not source or source["formula_candidate_id"] != formula["candidate_id"]
                                   or observation.get("from_peak_id") != source["peak_id"]))):
            if is_diagnostic and branch in covered_branches:
                reasons.append("mandatory_composition_binding_missing")
            continue
        if loss["candidate_id"] not in verified_loss_ids:
            continue
        assignment = dict(peak_id=target["peak_id"], fragment_candidate_id=target["candidate_id"],
                          loss_candidate_id=loss["candidate_id"], loss_observation_id=observation["observation_id"],
                          explanation_basis="composition_relation", region="unknown")
        key = (formula["candidate_id"], hypothesis_id, target["peak_id"])
        by_peak[key].append(dict(loss, precursor_hypothesis_id=hypothesis_id,
                                 source_kind="fragment" if source_id else "precursor", assignment_fields=assignment))
    return by_peak, fragments, branch_fragments, observations


def _strong(peak, hypothesis):
    return (Decimal(peak["relative_intensity_pct"]) > STRONG_PEAK_PCT
            and abs(Decimal(peak["mz"]) - Decimal(hypothesis["mz"])) > PRECURSOR_WINDOW_DA)


def _order_candidates(candidates, comparisons, coverage, relations):
    """Deduplicate peaks and require a strict local ion and any named precursor loss for priority."""
    strength = {(b["formula_candidate_id"], b["precursor_hypothesis_id"], p["peak_id"]): p
                for b in coverage for p in b["peaks"]}
    counts = {}
    for row in comparisons:
        if row["observation_status"] == "unavailable":
            continue
        branch = row["formula_candidate_id"], row["precursor_hypothesis_id"]
        strong, weak = set(), set()
        for hit in row["diagnostic_hits"]:
            pid = hit["peak_id"]
            peak = strength.get((*branch, pid))
            if not peak:
                continue
            if not peak["is_strong"]:
                weak.add(pid)
                continue
            if not peak["strict_fragment_ids"]:
                continue
            channel = hit["channel"].strip().replace("−", "-")
            if channel.startswith("[M-"):
                loss = named_channel_loss(channel, row["adduct"])
                if not loss or not any(r["source_kind"] == "precursor" and r["loss_formula"] == loss
                                       for r in relations.get((*branch, pid), ())):
                    continue
            strong.add(pid)
        counts[(*branch, row["subtype"])] = len(strong), len(weak)
    for c in candidates:
        key = c["formula_candidate_id"], c["precursor_hypothesis_id"], c["subtype"]
        c["strong_reference_peak_count"], c["weak_reference_peak_count"] = counts.get(key, (0, 0))
    status = {"eligible": 0, "template_gap": 1, "hard_conflict": 2}
    candidates.sort(key=lambda c: (status[c["status"]], -c["strong_reference_peak_count"], c["subtype"]))


def _comparison_records(candidates, sources, peaks, reasons):
    branches = defaultdict(list)
    signature_candidates = defaultdict(set)
    observed_channels = defaultdict(set)
    for candidate in candidates:
        if candidate["status"] == "hard_conflict":
            continue
        branch = (candidate["formula_candidate_id"], candidate["precursor_hypothesis_id"])
        subtype = candidate["subtype"]
        source = sources.get((*branch, subtype))
        if not source:
            branches[branch].append((candidate, None))
            continue
        branches[branch].append((candidate, source))
        for hit in source["diagnostic_hits"]:
            if hit.get("peak_id") not in peaks:
                if candidate["status"] == "eligible":
                    reasons.append("diagnostic_observation_unbound")
                continue
            signature_candidates[(*branch, hit["peak_id"], hit["channel"])].add(subtype)
            observed_channels[branch].add(hit["channel"])
        for contrast in source["contrasting_channels"]:
            if contrast.get("peak_id") not in peaks:
                if candidate["status"] == "eligible":
                    reasons.append("contrast_observation_unbound")
                continue
            observed_channels[branch].add(contrast["channel"])
    by_branch = defaultdict(list)
    for branch, options in branches.items():
        available = [row for _, row in options if row and row["missing_peak_applicability"].get("status") != "unavailable"]
        for candidate, source in options:
            subtype = candidate["subtype"]
            if source is None:
                source = dict(adduct=None, diagnostic_hits=[], contrasting_channels=[], missing_peak_applicability=dict(
                    status="unavailable", availability_reason="source_binding_missing", hard_veto_allowed=False))
            missing = source["missing_peak_applicability"]
            hits = [hit for hit in source["diagnostic_hits"] if hit.get("peak_id") in peaks
                    and (len(available) == 1 or len(signature_candidates[
                        (*branch, hit["peak_id"], hit["channel"])]) < len(available))]
            matching_missing = [entry for entry in missing.get("rows", ()) if entry.get("channel") in observed_channels[branch]]
            observation_status = "available" if hits else "not_distinguishing" if source["diagnostic_hits"] else "no_hit"
            if missing.get("status") == "unavailable":
                observation_status = "unavailable"
            contrasts = [row for row in source["contrasting_channels"] if row.get("peak_id") in peaks]
            by_branch[branch].append(dict(formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1],
                family_id=candidate["family_id"], subtype=subtype, adduct=source["adduct"],
                template_status=candidate["status"],
                observation_status=observation_status, diagnostic_hits=hits,
                contrasting_channels=contrasts, missing_peak_applicability=dict(
                    _fields(missing, MISSING_FIELDS), rows=matching_missing)))
    return by_branch


def _material_comparison_gaps(comparisons, screen, full_relations, branch_fragments, peaks, hypotheses):
    """Find unevaluated rivals with observed, branch-bound distinguishing evidence."""
    strict_losses = {row["candidate_id"]: (key[:2], key[2], row)
                     for key, rows in full_relations.items() for row in rows if row["source_kind"] == "precursor"}
    compared_losses = defaultdict(set)
    for row in screen.get("rows", ()):
        for match in row.get("direct_unit_loss_matches", ()):
            binding = strict_losses.get(match["loss_candidate_id"])
            if binding:
                branch, peak_id, _ = binding
                if branch[0] == row["formula_candidate_id"] and _strong(peaks[peak_id], hypotheses[branch[1]]):
                    compared_losses[(branch, match["loss_candidate_id"])].add(row["subtype"])
    unit_support = defaultdict(list)

    def relation_witness(kind, peak_id, loss):
        witness = dict(kind=kind, peak_id=peak_id, loss_candidate_id=loss["candidate_id"],
                       **_fields(loss, ("observation_id", "source_kind")))
        if "to_fragment_id" in loss:
            witness["fragment_candidate_id"] = loss["to_fragment_id"]
        return witness

    for (branch, loss_id), subtypes in compared_losses.items():
        if len(subtypes) == 1:
            _, peak_id, loss = strict_losses[loss_id]
            subtype = next(iter(subtypes))
            unit_support[(*branch, subtype)].append(relation_witness("direct_unit_loss", peak_id, loss))

    gaps = []
    for branch, rows in comparisons.items():
        def witnesses(kind, hit):
            key = (*branch, hit["peak_id"])
            for fragment in branch_fragments.get(key, ()):
                if fragment_mass_tier(fragment) != "strict":
                    continue
                fragment_id = fragment.get("candidate_id")
                matched = [loss for loss in full_relations.get(key, ()) if fragment_id and loss.get("to_fragment_id") == fragment_id]
                if matched:
                    yield from (dict(relation_witness(kind, hit["peak_id"], loss), channel=hit.get("channel"))
                                for loss in matched)
                else:
                    witness = dict(kind=kind, peak_id=hit["peak_id"], channel=hit.get("channel"))
                    if fragment_id:
                        witness["fragment_candidate_id"] = fragment_id
                    yield witness

        contrasted = defaultdict(list)
        for row in rows:
            for hit in row["contrasting_channels"]:
                contrasted[hit.get("source_class")].extend(
                    dict(witness, compared_subtype=row["subtype"])
                    for witness in witnesses("contrasting_channel", hit)
                )
        for row in rows:
            if row["observation_status"] != "unavailable":
                continue
            subtype = row["subtype"]
            found = [*contrasted[subtype], *unit_support[(*branch, subtype)]]
            for hit in row["diagnostic_hits"]:
                found.extend(witnesses("diagnostic_hit", hit))
            if found:
                unique_witnesses = {tuple(witness.items()): witness for witness in found}
                gaps.append(dict(formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1],
                                 subtype=subtype, reason="material_rival_diagnostic_source_unavailable",
                                 witnesses=list(unique_witnesses.values())))
    return gaps


def _shared_rows(rows):
    """Keep the original fields addressable without repeating common limits per row."""
    if len(rows) < 2:
        return dict(rows=rows)
    shared = {key: value for key, value in rows[0].items()
              if all(key in row and type(row[key]) is type(value) and row[key] == value for row in rows[1:])}
    return dict(shared=shared, rows=[{key: value for key, value in row.items() if key not in shared} for row in rows])


def _comparison_packet(rows):
    result = []
    for row in rows:
        missing = row["missing_peak_applicability"]
        result.append(dict(row, diagnostic_hits=_shared_rows(row["diagnostic_hits"]),
                           contrasting_channels=_shared_rows(row["contrasting_channels"]),
                           missing_peak_applicability=dict(missing, rows=_shared_rows(missing["rows"]))))
    return result


def _relation_records(rows, peak_ids, fragment_ids, peaks, fragments, observations):
    used_observations = {row["observation_id"] for row in rows}
    endpoints = {row[key] for row in rows for key in ("to_fragment_id", "from_fragment_id") if row[key] is not None}
    used_peaks = peak_ids | {fragments[fragment]["peak_id"] for fragment in endpoints}
    used_fragments = fragment_ids | endpoints
    return dict(strict_relations=rows, peaks=[_fields(row, PEAK_FIELDS) for key, row in peaks.items() if key in used_peaks],
                observations=[_fields(row, OBSERVATION_FIELDS) for key, row in observations.items() if key in used_observations],
                fragments=[_fields(row, FRAGMENT_FIELDS) for key, row in fragments.items() if key in used_fragments])


def _visible_paths(payload, observations, peaks, formulas):
    relationships = payload.get("fragment_relationships") or {}
    active_formulas = {row["candidate_id"]: row.get("precursor_hypothesis_id") for row in formulas}
    active_hypotheses = {row.get("precursor_hypothesis_id") for row in formulas}
    paths, required_observations, endpoints, unavailable = [], set(), set(), 0
    for path in relationships.get("paths", ()):
        path_peaks = path["peak_ids"]
        edges = [observations.get(key) for key in path["loss_ids"]]
        hypothesis = path.get("precursor_hypothesis_id")
        if (len(path_peaks) < 2 or len(edges) != len(path_peaks) - 1
                or hypothesis not in active_hypotheses or (set(path_peaks) - {None}) - peaks.keys()
                or any(active_formulas.get(fid) != hypothesis for fid in path.get("formula_candidate_ids", ()))
                or any(not edge or (edge["from_peak_id"], edge["to_peak_id"], edge["precursor_hypothesis_id"])
                       != (source, target, hypothesis) for edge, source, target in zip(edges, path_peaks, path_peaks[1:]))):
            unavailable += 1
            continue
        paths.append(path)
        endpoints.update(key for key in path_peaks if key is not None)
        required_observations.update(path["loss_ids"])
    context = _fields(relationships, ("branch_peak_ids", "convergence_peak_ids", "ambiguous_endpoint_pairs", "scope",
                                      "branch_topology", "ambiguous_endpoint_count", "search_stats", "evidence_refs"))
    context["unavailable_path_count"] = unavailable
    for field in ("branch_peak_ids", "convergence_peak_ids"):
        endpoints.update(key for key in context.get(field, ()) if key in peaks)
    endpoints.update(key for pair in context.get("ambiguous_endpoint_pairs", ()) for key in pair if key in peaks)
    return paths, context, endpoints, required_observations


def _model_observation(row):
    observation = _fields(row, OBSERVATION_FIELDS)
    if row.get("matches"):
        observation["library_match_formulas"] = [match["formula"] for match in row["matches"]]
    return observation


def _shared_fields(rows, *fields):
    if len(rows) < 2:
        return {}
    return {field: rows[0][field] for field in fields if field in rows[0]
            and all(field in row and row[field] == rows[0][field] for row in rows[1:])}


def _observation_packet(observations):
    shared = _shared_fields(observations, "precursor_hypothesis_id", "tolerance_mda", "evidence_refs")
    if not shared:
        return dict(observations=observations)
    return dict(observation_defaults=dict(scope="下列每条观测继承这些相同字段。", **shared),
                observations=[{key: value for key, value in row.items() if key not in shared} for row in observations])


def _path_packet(paths):
    shared = _shared_fields(paths, "precursor_hypothesis_id", "formula_candidate_ids")
    if not shared:
        return dict(paths=paths)
    return dict(path_defaults=shared, paths=[{key: value for key, value in row.items() if key not in shared} for row in paths])


def _strict_relation_packet(relations):
    shared = _shared_fields(relations, "precursor_hypothesis_id", "evidence_refs")
    if not shared:
        return dict(strict_relations=relations)
    return dict(strict_relation_defaults=shared,
                strict_relations=[{key: value for key, value in row.items() if key not in shared} for row in relations])


def _library_context(retrieval):
    context = model_view(_fields(retrieval, (
        "status", "query_input_hash", "search", "hypothesis_searches", "evidence_refs")))
    search = context.get("search", {})
    hypotheses = context.get("hypothesis_searches", ())
    sources = search.get("sources")
    if sources and hypotheses and all(h.get("search", {}).get("sources") == sources for h in hypotheses):
        context["shared_sources"] = sources
        context["search"] = {key: value for key, value in search.items() if key != "sources"}
        context["hypothesis_searches"] = [dict(h, search={key: value for key, value in h["search"].items()
                                                       if key != "sources"}) for h in hypotheses]
    return context


def _fact_context(card, payload, formulas):
    source = payload.get("fact_card") or {}
    active_formulas = {row["candidate_id"] for row in formulas}
    active_hypotheses = {row.get("precursor_hypothesis_id") for row in formulas}
    facts = _fields(source, ("input_fields", "coverage", "missing_fields", "errors"))
    for field in ("spectrum_profiles", "formula_searches"):
        facts[field] = [row for row in source.get(field, ()) if row["precursor_hypothesis_id"] in active_hypotheses]
    facts.update(observed_isotopes=_json_row(card.isotope_observed),
                 predicted_isotopes=[_json_row(row) for row in card.isotope_predicted if row.formula_candidate_id in active_formulas],
                 precursor_input=_fields(payload.get("precursor_interpretation", {}),
                                         ("raw_mass", "raw_mass_field", "declared_mass_convention", "automatic_input_correction")),
                 missing_fields=source.get("missing_fields", payload.get("missing_fields", [])))
    return facts


def _pmf_exception_needed(screen, relations):
    observed = {row["formula_candidate_id"] for row in relations if row["source_kind"] == "precursor"
                and row["loss_formula"] in ("CH3", "CH5O", "C2H5O2")}
    for row in screen.get("rows", ()):
        if row["subtype"] != "flavone" or row["formula_candidate_id"] not in observed:
            continue
        for option in row["composition_options"]:
            counts = {mod["name"]: mod["count"] for mod in option["modifications"]}
            if counts.get("methoxy", 0) >= 2 and counts.get("hydroxy", 0):
                return True
    return False


def _reviewed_rules(payload, empirical_catalog, require_pmf_exception, reasons):
    needed = defaultdict(set)
    for row in empirical_catalog:
        needed[row["rule_ref"]].add(row["rule_key"])
    rules, present = [], set()
    pmf_exception_available = False
    for rule in payload.get("rules", ()):
        ref = rule["evidence_id"]
        if ref not in needed and rule["source"].endswith("/diagnostic-ions.md"):
            continue
        blocks = [block.strip() for block in re.split(r"(?m)(?=^#{2,4} )", rule["excerpt"]) if block.strip()]
        chosen = []
        for index, block in enumerate(blocks):
            lines = block.splitlines()
            heading = lines[0].lower()
            labels = set(re.findall(r"\b[a-z]{2}-\d+\b", heading)) if any(line.strip() for line in lines[1:]) else set()
            matched = {(ref, key) for key in needed.get(ref, ()) if key.lower() in labels}
            present.update(matched)
            pmf_section = rule["source"].endswith("/pmf-flavone-dpi.md") and "fd-3" in labels
            pmf_exception_available |= pmf_section
            if index == 0 or any(term in heading for term in LIMIT_HEADINGS) or matched or pmf_section:
                chosen.append(block)
        if chosen:
            rules.append(dict(rule, excerpt="\n\n".join(chosen)))
    missing = {(ref, key) for ref, keys in needed.items() for key in keys} - present
    if missing:
        reasons.append("required_diagnostic_rule_source_unbound")
    if require_pmf_exception and not pmf_exception_available:
        reasons.append("required_pmf_exception_unavailable")
    applicability = dict(missing_diagnostic_clauses=[dict(rule_ref=ref, rule_key=key) for ref, key in sorted(missing)],
                         pmf_exception="available" if pmf_exception_available else
                         "unavailable" if require_pmf_exception else "not_triggered")
    return rules, applicability


def _context_rules(payload, reviewed, candidates):
    covered = {row["subtype"] for row in candidates if row["status"] != "hard_conflict"}
    reviewed_by_id = {row["evidence_id"]: row for row in reviewed}
    rules = []
    for row in payload.get("rules", ()):
        scope = TEMPLATE_RULE_SUBTYPES.get(row["source"])
        # Keep whole upstream excerpts when relevant to any surviving pair.
        # Conditions and exceptions from numerically blocked pairs remain visible.
        if scope and scope.isdisjoint(covered):
            rules.append(reviewed_by_id.get(row["evidence_id"], row))
        else:
            rules.append(row)
    return rules


def _evidence_ids(value):
    if isinstance(value, dict):
        for key, field in value.items():
            if key == "evidence_refs":
                yield from field
            elif key in ("evidence_id", "rule_ref") and field:
                yield field
            else:
                yield from _evidence_ids(field)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _evidence_ids(item)


def with_scaffold_rule_execution(plan, payload, execution):
    """Substitute program checks for covered Markdown sections on both wire routes."""
    evaluated = set(execution["evaluated_rule_ids"])
    replaced = set()

    def project_rules(rows):
        projected = []
        for row in rows:
            keys = {key for key, path in execution.get("rule_sources", {}).items()
                    if path == row["source"] and key in evaluated}
            blocks = re.split(r"(?m)(?=^#{1,2}[ \t])", row["excerpt"]) if keys else [row["excerpt"]]
            for index, block in enumerate(blocks):
                match = RULE_SECTION_HEADING.match(block)
                if match and match[1] in keys:
                    replaced.add(match[1])
                    blocks[index] = f"## 规则 {match[1]}：核验结果见 program_rule_execution。\n\n"
            projected.append(dict(row, excerpt="".join(blocks)))
        return projected

    request = dict(payload, rules=project_rules(payload["rules"]))
    packet = dict(plan["packet"], rules=project_rules(plan["packet"]["rules"]))
    records = dict(plan["required_records"], rules=project_rules(plan["required_records"]["rules"]))
    execution = dict(execution, replaced_rule_sections=sorted(replaced))
    packet["program_rule_execution"] = request["program_rule_execution"] = execution
    trusted = set(payload["allowed_evidence_ids"])
    packet["allowed_evidence_ids"] = sorted(set(packet["allowed_evidence_ids"]) | (set(_evidence_ids(execution)) & trusted))
    return dict(plan, packet=packet, required_records=records, program_rule_execution=execution), request


def missing_rule_signal_peaks(plan, execution):
    """Keep even a weak, verified rule signal referable in the normal S3 packet."""
    packet = plan["packet"]
    peak_ids = {row["peak_id"] for row in packet["peaks"]}
    fragment_ids = {row["candidate_id"] for row in packet["fragments"]}
    loss_ids = set(plan["loss_candidate_ids"])
    missing = defaultdict(set)
    for check in execution["checks"]:
        for signal in check["signals"]:
            if (signal["peak_id"] not in peak_ids or signal["fragment_candidate_id"] not in fragment_ids
                    or (signal.get("loss_candidate_id") is not None and signal["loss_candidate_id"] not in loss_ids)):
                branch = check["formula_candidate_id"], check["precursor_hypothesis_id"]
                missing[branch].add(signal["peak_id"])
    return missing


def _decision_witnesses(plan, packet, payload):
    peaks = {tuple(row) for row in plan.get("source_diagnostic_peaks", ())}
    losses = {match["loss_candidate_id"]
              for row in payload.get("scaffold_screen", {}).get("rows", ())
              for match in row.get("direct_unit_loss_matches", ())}
    observations = {observation_id for path in packet.get("paths", ()) for observation_id in path["loss_ids"]}
    global_peaks = {peak_id for pair in packet.get("complementary_ions", ()) for peak_id in pair["peak_ids"]}
    for row in packet.get("diagnostic_rule_catalog", ()):
        peaks.add((row["formula_candidate_id"], row["precursor_hypothesis_id"], row["peak_id"]))
    for check in plan.get("program_rule_execution", {}).get("checks", ()):
        branch = check["formula_candidate_id"], check["precursor_hypothesis_id"]
        for signal in check["signals"]:
            peaks.add((*branch, signal["peak_id"]))
            losses.update(signal.get("competing_loss_candidate_ids", ()))
            if signal.get("loss_candidate_id"):
                losses.add(signal["loss_candidate_id"])
    for row in plan.get("ranking_gaps", ()):
        branch = row["formula_candidate_id"], row["precursor_hypothesis_id"]
        for witness in row.get("witnesses", ()):
            peaks.add((*branch, witness["peak_id"]))
            if witness.get("loss_candidate_id"):
                losses.add(witness["loss_candidate_id"])
            if witness.get("observation_id"):
                observations.add(witness["observation_id"])
    return peaks, global_peaks, losses, observations


def _decision_comparisons(plan, branches):
    compared = []
    for row in plan["required_records"].get("raw_diagnostic_evidence", ()):
        key = row["formula_candidate_id"], row["precursor_hypothesis_id"]
        if key not in branches:
            continue
        compared.append(dict(
            _fields(row, ("formula_candidate_id", "precursor_hypothesis_id", "subtype", "observation_status",
                          "template_status")),
            diagnostic_peaks=sorted({hit["peak_id"] for hit in row["diagnostic_hits"]}),
            contrasting_peaks=sorted({hit["peak_id"] for hit in row["contrasting_channels"]}),
        ))
    return compared


def _ambiguity_index(context, relationships):
    """Use unabridged program evidence even when only 16 endpoint pairs are displayed."""
    if relationships is not None:
        stats = relationships.search_stats
        complete = stats.topology_complete if stats else None
        if complete is None:
            complete = not (stats and stats.expansion_limit_reached)
        scoped = {(t.formula_candidate_id, t.precursor_hypothesis_id, *pair)
                  for t in relationships.branch_topology for pair in t.ambiguous_endpoint_pairs}
        pairs = set() if relationships.branch_topology else set(relationships.ambiguous_endpoint_pairs)
        return complete, scoped, pairs

    # Standalone callers may only have a model view. A shortened list cannot
    # establish that an arbitrary pair was checked and found unambiguous.
    stats = context.get("search_stats") or {}
    complete = stats.get("topology_complete")
    if complete is None:
        complete = not stats.get("expansion_limit_reached", False)
    visible = context.get("ambiguous_endpoint_pairs", ())
    complete = complete and context.get("ambiguous_endpoint_count", len(visible)) <= len(visible)
    topology = context.get("branch_topology", ())
    scoped = {(t["formula_candidate_id"], t["precursor_hypothesis_id"], *pair)
              for t in topology for pair in t["ambiguous_endpoint_pairs"]}
    return complete, scoped, set() if topology else {tuple(pair) for pair in visible}


def with_scaffold_decision_projection(plan, payload, *, composition_evidence=(), enabled=True, relationships=None):
    """Keep diagnostic witnesses on wire and defer only verified redundant arithmetic."""
    packet = plan["packet"]
    verified_ids = {alternative.loss_candidate_id for group in composition_evidence
                    for alternative in group.alternatives}
    protected, global_peaks, loss_witnesses, observation_witnesses = _decision_witnesses(plan, packet, payload)
    candidate_subtypes = defaultdict(set)
    for row in plan["candidates"]:
        if row["status"] == "eligible":
            candidate_subtypes[(row["formula_candidate_id"], row["precursor_hypothesis_id"])].add(row["subtype"])
    fragments = {row["candidate_id"]: row for row in packet["fragments"]}
    rows = packet["strict_relations"]
    defaults = packet.get("strict_relation_defaults", {})

    def branch(row):
        return row["formula_candidate_id"], row.get("precursor_hypothesis_id", defaults.get("precursor_hypothesis_id"))

    direct = {}
    observed_relation_counts = defaultdict(int)
    for row in rows:
        observed_relation_counts[(*branch(row), row["observation_id"])] += 1
        if row["source_kind"] == "precursor" and row["candidate_id"] in verified_ids:
            direct.setdefault((*branch(row), row["to_fragment_id"]), row["candidate_id"])
    topology_complete, branch_pairs, ambiguous_pairs = _ambiguity_index(packet.get("path_context", {}), relationships)
    projectable = []
    details = defaultdict(list)
    for row in rows:
        if (not topology_complete or row["source_kind"] != "fragment" or row["candidate_id"] not in verified_ids
                or row["library_match_status"] != "no_match"
                or row["candidate_id"] in loss_witnesses or row["observation_id"] in observation_witnesses):
            continue
        key = branch(row)
        if len(candidate_subtypes[key]) < 2 or observed_relation_counts[(*key, row["observation_id"])] != 1:
            continue
        source, target = row["from_fragment_id"], row["to_fragment_id"]
        source_direct, target_direct = direct.get((*key, source)), direct.get((*key, target))
        if not source_direct or not target_direct:
            continue
        source_peak, target_peak = fragments[source]["peak_id"], fragments[target]["peak_id"]
        if ((source_peak, target_peak) in ambiguous_pairs or (*key, source_peak, target_peak) in branch_pairs or
                (None, key[1], source_peak, target_peak) in branch_pairs or
                any(peak in global_peaks or (*key, peak) in protected for peak in (source_peak, target_peak))):
            continue
        projectable.append(dict(loss_candidate_id=row["candidate_id"], observation_id=row["observation_id"],
                                formula_candidate_id=key[0], precursor_hypothesis_id=key[1],
                                source_peak_id=source_peak, target_peak_id=target_peak,
                                source_direct_loss_id=source_direct, target_direct_loss_id=target_direct))
        details[key].append(target_peak)
    apply = enabled and not plan["full_review_reasons"] and bool(projectable)
    deferred = {item["loss_candidate_id"] for item in projectable} if apply else set()
    if apply:
        status = "projected"
    elif not enabled:
        status = "shadow"
    elif not topology_complete:
        status = "kept_incomplete_topology"
    else:
        status = "kept_full_review" if plan["full_review_reasons"] else "no_redundant_arithmetic"
    audit = dict(status=status,
        original_relation_ids=plan["loss_candidate_ids"],
        visible_relation_ids=[key for key in plan["loss_candidate_ids"] if key not in deferred],
        projectable_relation_ids=[item["loss_candidate_id"] for item in projectable],
        deferred_relation_ids=sorted(deferred), verified_on_wire_count=sum(row["candidate_id"] in verified_ids for row in rows),
        arithmetic_witnesses=projectable, candidate_differences=_decision_comparisons(plan, details),
        ranking_gaps=plan.get("ranking_gaps", ()))
    if not apply:
        return dict(plan, decision_projection=audit)

    visible = [row for row in rows if row["candidate_id"] not in deferred]
    deferred_obs = {item["observation_id"] for item in projectable}
    kept_obs = {row["observation_id"] for row in visible} | observation_witnesses
    coverage = [
        dict(group, peaks=[dict(row, strict_loss_ids=[key for key in row["strict_loss_ids"] if key not in deferred])
                          for row in group["peaks"]])
        for group in packet["strong_peak_coverage"]
    ]
    summaries = [
        dict(formula_candidate_id=key[0], precursor_hypothesis_id=key[1], shared_secondary_count=len(peak_ids),
             peak_ids=sorted(set(peak_ids)))
        for key, peak_ids in details.items()
    ]
    decision = dict(shared_composition=summaries,
                    scope="仅汇总同行候选共有、可由两个已列前体差量复核且无诊断绑定的片间组成；不把数量作为母核排序或裂解证据。原关系仍留在完整程序账本。")
    projected = dict(packet, strict_relations=visible,
                     observations=[row for row in packet["observations"]
                                   if row["observation_id"] not in deferred_obs - kept_obs],
                     strong_peak_coverage=coverage, decision_evidence=decision,
                     relation_selection=dict(packet["relation_selection"], displayed_strict_relations=len(visible),
                                             deferred_shared_arithmetic_count=len(deferred),
                                             scope="首答保留直接、诊断、路径与其它存在独立依据的严核关系。"
                                                   "已验证但仅重复两个直接差量的片间组成关系留在完整程序账本。"))
    return dict(plan, packet=projected, loss_candidate_ids=audit["visible_relation_ids"], decision_projection=audit)


def build_scaffold_evidence_plan(card, formulas, screen, payload, *, composition_evidence,
                                 additional_diagnostic_peaks=None) -> dict:
    """Preserve the candidate universe and prefetch original, branch-bound evidence."""
    formulas = list(map(_json_row, formulas))
    peaks = _by_id(card.spectrum.peaks, "peak_id")
    hypotheses = _by_id(card.precursor_hypotheses, "hypothesis_id")
    computations = {(row["formula_candidate_id"], row["peak_id"]): row
                    for row in map(_json_row, card.fragment_computations)}
    reasons = [] if formulas else ["no_active_formula"]
    screen_refs = (payload.get("scaffold_screen", {}).get("evidence_refs") or screen.get("evidence_refs") or [])
    if not screen_refs:
        reasons.append("scaffold_screen_source_unbound")
    candidates, sources = _branch_sources(screen, formulas, hypotheses, screen_refs, reasons)
    covered_branches = {(c["formula_candidate_id"], c["precursor_hypothesis_id"])
                        for c in candidates if c["status"] == "eligible"}
    if formulas and not covered_branches:
        reasons.append("no_registered_composition_option")
    comparisons = _comparison_records(candidates, sources, peaks, reasons)
    diagnostic_peaks = {branch: {hit["peak_id"] for row in rows for field in ("diagnostic_hits", "contrasting_channels")
                                 for hit in row[field]} for branch, rows in comparisons.items()}
    for branch, bound_peaks in (additional_diagnostic_peaks or {}).items():
        diagnostic_peaks.setdefault(branch, set()).update(bound_peaks)
    verified_loss_ids = {alternative.loss_candidate_id for group in composition_evidence
                         for alternative in group.alternatives}
    full_relations, fragments, branch_fragments, observations = _strict_relations(card, formulas, peaks, hypotheses,
        diagnostic_peaks, covered_branches, reasons, verified_loss_ids)
    ranking_gaps = _material_comparison_gaps(comparisons, screen, full_relations, branch_fragments, peaks, hypotheses)
    reasons.extend(gap["reason"] for gap in ranking_gaps)

    coverage, deferred_branches, used_peak_ids, used_fragments, catalog = [], [], set(), set(), []
    reviewed_peak_ids, reviewed_coverage = set(), []
    for formula in formulas:
        branch = (formula["candidate_id"], formula.get("precursor_hypothesis_id"))
        hypothesis = hypotheses.get(branch[1])
        if not hypothesis:
            continue
        covered = branch in covered_branches
        peak_rows = []
        diagnostic_ids = diagnostic_peaks.get(branch, ())
        branch_loss_peaks = set()
        for peak in peaks.values():
            peak_id = peak["peak_id"]
            is_strong = _strong(peak, hypothesis)
            if not is_strong and peak_id not in diagnostic_ids:
                continue
            key = (*branch, peak_id)
            local_fragments = branch_fragments[key]
            strict = [fragment for fragment in local_fragments if fragment_mass_tier(fragment) == "strict"]
            expanded = [fragment for fragment in local_fragments if fragment_mass_tier(fragment) == "expanded"]
            computation = computations.get((branch[0], peak_id))
            status = computation["status"] if computation else "unknown"
            options = full_relations.get(key, ())
            if is_strong and options:
                branch_loss_peaks.add(peak_id)
            used_peak_ids.add(peak_id)
            used_fragments.update(row["candidate_id"] for row in strict)
            if peak_id in diagnostic_ids:
                used_fragments.update(row["candidate_id"] for row in expanded)
            peak_rows.append(dict(peak_id=peak_id, is_strong=is_strong, search_status=status,
                                  strict_fragment_ids=[row["candidate_id"] for row in strict],
                                  expanded_fragment_count=len(expanded),
                                  strict_loss_ids=[row["candidate_id"] for row in options],
                                  evidence_refs=(computation or {}).get("evidence_refs", [])))
            if peak_id in diagnostic_ids or is_strong:
                for definition in payload.get("diagnostic_rule_catalog", ()):
                    for ion in strict:
                        if (ion["ion_formula"], ion["charge"]) == (definition["ion_formula"], definition["charge"]):
                            catalog.append(dict(definition, peak_id=peak_id, fragment_candidate_id=ion["candidate_id"],
                                                formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1]))
        branch_coverage = dict(formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1], peaks=peak_rows)
        coverage.append(branch_coverage)
        if covered:
            reviewed_coverage.append(branch_coverage)
            reviewed_peak_ids.update(row["peak_id"] for row in peak_rows)
        else:
            deferred_branches.append(dict(formula_candidate_id=branch[0], precursor_hypothesis_id=branch[1],
                status="template_gap", strong_peaks_with_strict_composition=len(branch_loss_peaks),
                evidence_refs=list(formula.get("evidence_refs", ()))))

    all_strict_relations = [row for group in full_relations.values() for row in group]
    strict_relations = [row for branch_peak, group in full_relations.items() if branch_peak[:2] in covered_branches
                        for row in sorted(group, key=lambda row: row["source_kind"] != "precursor")]
    comparison_rows = [row for group in comparisons.values() for row in group]
    _order_candidates(candidates, comparison_rows, coverage, full_relations)

    conditions = dict(payload.get("spectrum_metadata", {}),
                      collision_energy_status="recorded" if card.spectrum.collision_energy_description
                      or card.spectrum.collision_energies_ev else "unknown",
                      collision_energies_ev=[str(value) for value in card.spectrum.collision_energies_ev],
                      instrument=card.spectrum.instrument, instrument_status="recorded" if card.spectrum.instrument else "unknown",
                      experiment_comparability="unverified", hard_missing_peak_veto=False,
                      evidence_refs=[item.evidence_id for item in card.evidence if item.kind == "input"])
    applicable_catalog = [row for row in catalog
        if (row["formula_candidate_id"], row["precursor_hypothesis_id"]) in covered_branches]
    rules, rule_applicability = _reviewed_rules(payload, applicable_catalog,
        _pmf_exception_needed(screen, all_strict_relations), reasons)
    full_records = _relation_records(all_strict_relations, used_peak_ids, used_fragments, peaks, fragments, observations)
    records = dict(conditions=conditions, raw_diagnostic_evidence=comparison_rows, strong_peak_coverage=coverage,
                   diagnostic_rule_catalog=catalog, rule_applicability=rule_applicability, rules=rules,
                   evidence_refs=list(screen_refs), **full_records)
    packet = dict(task="scaffold_evidence_first", fact_card_ref=card.input_hash,
                  formula_candidates=formulas,
                  precursor_hypotheses=[hypotheses[key] for key in _unique(row.get("precursor_hypothesis_id") for row in formulas)
                                        if key in hypotheses],
                  scaffold_candidates=[row for row in candidates if row["status"] != "hard_conflict"],
                  incompatible_pairs=[row for row in candidates if row["status"] == "hard_conflict"],
                  pending_formula_branches=deferred_branches,
                  template_external_scope="登记模板覆盖有限。模板外候选可保留为待完整审查；缺峰、未知适用性及未计算均不构成排除。",
                  excluded_families=list(payload.get("excluded_families", ())),
                  allowed_backtrack_families=list(payload.get("allowed_backtrack_families", ())),
                  **dict(records, strong_peak_coverage=reviewed_coverage, diagnostic_rule_catalog=applicable_catalog))
    packet["raw_diagnostic_evidence"] = _comparison_packet(comparison_rows)
    paths, path_context, path_peaks, path_observations = _visible_paths(payload, observations, peaks, formulas)
    complementary = payload.get("complementary_ions") or []
    complementary_peaks = {peak for row in complementary for peak in row["peak_ids"]}
    comparison_peaks = {peak_id for ids in diagnostic_peaks.values() for peak_id in ids}
    visible_peaks = reviewed_peak_ids | path_peaks | complementary_peaks | comparison_peaks
    active_fragments = {row["candidate_id"] for key, rows in branch_fragments.items()
                        if key[:2] in covered_branches and key[2] in visible_peaks for row in rows}
    packet.update(_relation_records(strict_relations, visible_peaks, active_fragments, peaks, fragments, observations))
    packet.update(_strict_relation_packet(strict_relations))
    observed = path_observations | {item["observation_id"] for item in packet["observations"]}
    packet.update(_observation_packet([_model_observation(row) for key, row in observations.items() if key in observed]))
    packet.update(path_context=path_context, complementary_ions=complementary,
                  fact_context=_fact_context(card, payload, formulas), rules=_context_rules(payload, rules, candidates))
    packet.update(_path_packet(paths))
    if payload.get("library_retrieval"):
        packet["library_retrieval"] = _library_context(payload["library_retrieval"])
    packet["relation_selection"] = dict(full_strict_relations=len(all_strict_relations), displayed_strict_relations=len(strict_relations),
        scope="有登记组成方案的分支逐峰展示全部严核关系，等价时优先直接前体关系；待核验分支的逐峰关系保存在程序记录。")
    known = set(payload.get("allowed_evidence_ids", ()))
    required = set(_evidence_ids(packet))
    if required - known:
        reasons.append("mandatory_evidence_reference_unbound")
    packet["allowed_evidence_ids"] = sorted(required & known)
    source_diagnostic_peaks = sorted({
        (formula_id, hypothesis_id, hit["peak_id"])
        for (formula_id, hypothesis_id, _), source in sources.items()
        for field in ("diagnostic_hits", "contrasting_channels")
        for hit in source[field]
        if hypothesis_id is not None and hit.get("peak_id") in peaks
    })
    exclusions = [dict(_fields(row, ("formula_candidate_id", "precursor_hypothesis_id", "subtype")),
                       **_fields(audit, ("reason", "diagnostic_hits", "contrasting_channels")))
                  for row in sources.values() if (audit := row.get("composition_inapplicable"))
                  and (audit.get("diagnostic_hits") or audit.get("contrasting_channels"))]
    return dict(candidates=candidates, required_records=records, full_review_reasons=_unique(reasons),
                composition_inapplicable=exclusions,
                bound_sources=list(sources.values()),
                ranking_gaps=ranking_gaps, pending_formula_branches=deferred_branches, packet=packet,
                source_diagnostic_peaks=source_diagnostic_peaks,
                loss_candidate_ids=sorted(row["candidate_id"] for row in strict_relations),
                path_ids=sorted(row["path_id"] for row in paths))
