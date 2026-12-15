"""Prepare bounded, branch-specific evidence for unselected S3 rivals."""

from collections import defaultdict
from itertools import permutations

from .scaffold_channel_alignment import (
    incremental_channel_loss, methyl_loss_channel, named_channel_loss, reference_channel_losses,
)
from ..spectrum.spectrum_evidence import fragment_mass_tier


_AMBIGUITY_SOURCE = "skills/flavonoid-pmf-msms/rules/pmf-chalcone-rda.md"
_AMBIGUOUS_SUBTYPES = {"chalcone": "flavanone", "flavanone": "chalcone"}
_TARGET_LIMIT = 4
_PEAK_LIMIT = 3
_STEP_LIMIT = 2


def _branch(row):
    return row["formula_candidate_id"], row["precursor_hypothesis_id"]


def _pair(candidate):
    if isinstance(candidate, dict):
        return candidate["formula_candidate_id"], candidate["subtype"]
    return candidate.formula_candidate_id, candidate.subtype


def _candidate_source(row, comparables, current_pairs, ambiguity_rule):
    branch, subtype = _branch(row), row["subtype"]
    for hit in row["diagnostic_hits"]:
        yield "observed_diagnostic", subtype, hit
    for other in comparables:
        if _branch(other) != branch or other["subtype"] == subtype:
            continue
        for hit in other["contrasting_channels"]:
            if hit.get("source_class") == subtype:
                yield "observed_contrast", other["subtype"], hit
        if (ambiguity_rule and row["adduct"] == "[M+H]+"
                and _AMBIGUOUS_SUBTYPES.get(subtype) == other["subtype"]
                and (branch[0], other["subtype"]) in current_pairs):
            for hit in other["diagnostic_hits"]:
                yield "rule_ambiguity", other["subtype"], hit


def _aligned_observation(branch, subtype, adduct, kind, source_subtype, hit, peak, fragments,
                         direct_by_fragment, shared_peaks, evidence_refs):
    channel = hit.get("channel") or ""
    expected = named_channel_loss(channel, adduct)
    alternatives = [(fragment, relation) for fragment in fragments
                    for relation in direct_by_fragment.get((*branch, fragment["candidate_id"]), ())]
    matching = [pair for pair in alternatives if pair[1]["loss_formula"] == expected]
    if alternatives:
        fragment, relation = min(matching or alternatives,
                                 key=lambda pair: (float(pair[0]["ppm_abs"]), pair[1]["candidate_id"]))
    else:
        fragment = min(fragments, key=lambda row: (float(row["ppm_abs"]), row["candidate_id"]))
        relation = None
    if expected is None:
        status = ("precursor_channel_unparsed" if channel.strip().replace("−", "-").startswith("[M-")
                  else "not_a_precursor_loss")
    else:
        status = ("matches_current_precursor" if matching else "absolute_reference_only" if alternatives
                  else "current_precursor_loss_unverified")
    return dict(kind=kind, source_subtype=source_subtype, peak=peak, channel_observation=hit,
        strict_fragment=fragment, composition_relation=relation, channel_binding=status,
        expected_reference_loss=expected,
        other_subtypes_with_same_peak=sorted(shared_peaks.get((*branch, peak["peak_id"]), frozenset()) - {subtype}),
        evidence_refs=evidence_refs)


def _linked_channel_steps(branch, observations, fragment_steps):
    """Compare increments between two labels from one reference compound."""
    steps = {}
    by_reference = defaultdict(list)
    for row in observations:
        compound = row["channel_observation"].get("compound")
        if row["expected_reference_loss"] and compound:
            by_reference[(row["kind"], row["source_subtype"], compound)].append(row)
    for (_, _, compound), rows in by_reference.items():
        for start, end in permutations(rows, 2):
            first, second = start["peak"]["peak_id"], end["peak"]["peak_id"]
            if first == second:
                continue
            delta = incremental_channel_loss(start["expected_reference_loss"], end["expected_reference_loss"])
            # Match the verified peak-to-peak edge, not the m/z proximity to a literature peak.
            relation = fragment_steps.get((*branch, first, second, delta))
            if relation is not None:
                steps.setdefault(relation["candidate_id"], (start, end, dict(
                    from_peak_id=first, to_peak_id=second, loss_formula=delta,
                    loss_candidate_id=relation["candidate_id"], loss_observation_id=relation["observation_id"],
                    from_fragment_id=relation["from_fragment_id"], to_fragment_id=relation["to_fragment_id"],
                    reference_compound=compound,
                    reference_channels=[row["channel_observation"]["channel"] for row in (start, end)],
                    evidence_refs=relation["evidence_refs"])))
    return list(steps.values())


def _summarize_observations(observations, steps):
    selected, seen_peaks, seen_channels = [], set(), set()

    def add(row):
        peak_id = row["peak"]["peak_id"]
        if peak_id not in seen_peaks and len(selected) < _PEAK_LIMIT:
            selected.append(row)
            seen_peaks.add(peak_id)
            seen_channels.add(row["channel_observation"].get("channel"))

    for row in observations:
        if row["channel_binding"] == "matches_current_precursor":
            add(row)
    for first, second, _ in steps:
        if len(seen_peaks | {first["peak"]["peak_id"], second["peak"]["peak_id"]}) <= _PEAK_LIMIT:
            add(first)
            add(second)
    ordered = sorted(observations, key=lambda row: len(row["other_subtypes_with_same_peak"]))
    for row in ordered:
        if row["channel_observation"].get("channel") not in seen_channels:
            add(row)
    for row in ordered:
        add(row)
    shown_steps = [step for _, _, step in steps
                   if {step["from_peak_id"], step["to_peak_id"]} <= seen_peaks]
    return selected, shown_steps[:_STEP_LIMIT]


def _branch_precursor_matches(branch, candidate_subtype, named_losses, direct_by_loss, comparable_loss_classes, peaks,
                              screen_refs, refs_allowed):
    matches = []
    for channel, formula in named_losses.items():
        shared = sorted(comparable_loss_classes.get((*branch, formula), frozenset()) - {candidate_subtype})
        for relation in direct_by_loss.get((*branch, formula), ()):
            peak_id = relation["assignment_fields"]["peak_id"]
            if peak_id not in peaks:
                continue
            refs = list(dict.fromkeys([*screen_refs, *(ref for ref in relation["evidence_refs"] if ref in refs_allowed)]))
            if not refs:
                continue
            matches.append(dict(kind="aligned_precursor_channel", peak=peaks[peak_id], channel=channel, loss_formula=formula,
                loss_candidate_id=relation["candidate_id"], loss_observation_id=relation["observation_id"],
                to_fragment_id=relation["to_fragment_id"], error_mda=relation["error_mda"],
                other_subtypes_with_same_reference_loss=shared, evidence_refs=refs))
    return sorted(matches, key=lambda row: (len(row["other_subtypes_with_same_reference_loss"]),
                  -float(row["peak"]["relative_intensity_pct"]), row["loss_candidate_id"]))[:_PEAK_LIMIT]


def _rule_ion_matches(branch, subtype, catalog, allowed):
    fields = ("peak_id", "fragment_candidate_id", "ion_formula", "charge", "rule_ref", "rule_key", "subtypes", "region", "meaning")
    return [{key: row[key] for key in fields if key in row}
            for row in catalog if _branch(row) == branch and subtype in row["subtypes"]
            and row["rule_ref"] in allowed]


def scaffold_candidate_review(plan, payload, screen, candidates, input_scope, *, proposals=()):
    """Return candidate-specific support to examine, never an admitted candidate.

    Compare evidence within the same precursor branch before limiting the review
    packet. Missing comparison sources leave the distinction unverified.
    """
    current_pairs = {_pair(candidate) for candidate in candidates}
    if len(current_pairs) >= 3 or "reviewed_pairs" not in input_scope:
        return []
    proposed = {_pair(candidate) for candidate in proposals}
    covered = set(map(tuple, input_scope["reviewed_pairs"]))
    records = plan["required_records"]
    comparables = records["raw_diagnostic_evidence"]
    source_by_key = {(*_branch(row), row["subtype"]): row for row in comparables}
    refs_allowed = set(payload.get("allowed_evidence_ids", ()))
    screen_refs = list(dict.fromkeys(ref for ref in records.get("evidence_refs", ()) if ref in refs_allowed))
    rules = [row for row in payload.get("rules", ()) if row["evidence_id"] in refs_allowed]
    ambiguity_rule = next((row for row in rules if row["source"] == _AMBIGUITY_SOURCE and "规则 CR-3" in row["excerpt"]), None)
    excluded = set(payload.get("excluded_families", ()))
    allowed_families = set(payload.get("allowed_backtrack_families", ()))
    active_formulas = {(row["candidate_id"], row["precursor_hypothesis_id"]): row["formula"]
                       for row in payload["formula_candidates"]}
    registered = {(row["formula_candidate_id"], row["subtype"]): row for row in screen["rows"]}
    peaks = {row["peak_id"]: row for row in records["peaks"]}
    shared_peaks, comparable_loss_classes = defaultdict(set), defaultdict(set)
    unverified_comparisons = defaultdict(set)
    declared_losses = {}
    blocked = {(*_branch(s), s["subtype"]) for s in plan.get("bound_sources", ())
               if (audit := s.get("composition_inapplicable"))
               and (audit.get("diagnostic_hits") or audit.get("missing_reference_entries"))}
    for row in comparables:
        branch, subtype = _branch(row), row["subtype"]
        availability = row["missing_peak_applicability"]
        if (availability.get("status") != "recorded" or not availability.get("reference_table")
                or row["adduct"] not in ("[M+H]+", "[M-H]-")):
            unverified_comparisons[branch].add(subtype)
        for hit in row["diagnostic_hits"]:
            shared_peaks[(*branch, hit["peak_id"])].add(subtype)
        catalogue = reference_channel_losses(availability.get("reference_table"), row["adduct"])
        if (*branch, subtype) in blocked:
            catalogue = {label: loss for label, loss in catalogue.items() if not methyl_loss_channel(label)}
        declared_losses[(*branch, subtype)] = catalogue
        for formula in catalogue.values():
            comparable_loss_classes[(*branch, formula)].add(subtype)

    fragments = defaultdict(list)
    peak_by_fragment = {}
    for row in records["fragments"]:
        if fragment_mass_tier(row) == "strict":
            fragments[(row["formula_candidate_id"], row["peak_id"])].append(row)
            peak_by_fragment[row["candidate_id"]] = row["peak_id"]
    direct_by_fragment, direct_by_loss = defaultdict(list), defaultdict(list)
    fragment_steps = {}
    for row in records["strict_relations"]:
        branch = _branch(row)
        if row["source_kind"] == "precursor":
            direct_by_fragment[(*branch, row["to_fragment_id"])].append(row)
            direct_by_loss[(*branch, row["loss_formula"])].append(row)
        elif row.get("from_fragment_id") in peak_by_fragment and row["to_fragment_id"] in peak_by_fragment:
            key = (*branch, peak_by_fragment[row["from_fragment_id"]], peak_by_fragment[row["to_fragment_id"]], row["loss_formula"])
            if key not in fragment_steps or float(row["error_mda"]) < float(fragment_steps[key]["error_mda"]):
                fragment_steps[key] = row

    scored = []
    for candidate in plan["candidates"]:
        bid, subtype = _branch(candidate), candidate["subtype"]
        pair = (bid[0], subtype)
        source = source_by_key.get((*bid, subtype))
        screen_row = registered.get(pair)
        family = candidate["family_id"]
        if (candidate["status"] != "eligible" or pair in current_pairs or bid not in active_formulas or not source or not screen_row
                or not screen_row["composition_options"] or family in excluded
                or (allowed_families and family not in allowed_families)):
            continue
        observations = []
        for kind, source_subtype, hit in _candidate_source(source, comparables, current_pairs, ambiguity_rule):
            peak_id = hit["peak_id"]
            bound = fragments.get((bid[0], peak_id), ())
            support_refs = [ambiguity_rule["evidence_id"], *screen_refs] if kind == "rule_ambiguity" else screen_refs
            if not bound or peak_id not in peaks or not support_refs:
                continue
            observations.append(_aligned_observation(bid, subtype, source["adduct"], kind, source_subtype, hit, peaks[peak_id],
                                bound, direct_by_fragment, shared_peaks, support_refs))
        steps = _linked_channel_steps(bid, observations, fragment_steps)
        support, shown_steps = _summarize_observations(observations, steps)
        precursor_matches = _branch_precursor_matches(bid, subtype, declared_losses.get((*bid, subtype), {}),
            direct_by_loss, comparable_loss_classes, peaks, screen_refs, refs_allowed)
        ion_matches = _rule_ion_matches(bid, subtype, records.get("diagnostic_rule_catalog", ()), refs_allowed)
        scoped_ions = [row for row in ion_matches if set(row["subtypes"]) == {subtype}
                       and peak_by_fragment.get(row["fragment_candidate_id"]) == row["peak_id"]]
        ion_matches = (scoped_ions + [row for row in ion_matches if row not in scoped_ions])[:_PEAK_LIMIT]
        if not (support or precursor_matches or ion_matches):
            continue
        comparison_gaps = sorted(unverified_comparisons[bid] - {subtype})
        anchors = [dict(peak_id=row["peak_id"], kind="rule_ion", evidence_refs=[row["rule_ref"]],
                        rule_ref=row["rule_ref"], rule_key=row["rule_key"], fragment_candidate_id=row["fragment_candidate_id"])
                   for row in scoped_ions[:_PEAK_LIMIT]]
        anchors.extend(dict(peak_id=row["peak"]["peak_id"], kind=row["kind"], evidence_refs=row["evidence_refs"],
                            loss_candidate_id=row["loss_candidate_id"])
                       for row in precursor_matches
                       if not comparison_gaps and not row["other_subtypes_with_same_reference_loss"])
        anchors.extend(dict(peak_id=row["peak"]["peak_id"], kind=row["kind"], evidence_refs=row["evidence_refs"],
                            rule_ref=ambiguity_rule["evidence_id"])
                       for row in support if row["kind"] == "rule_ambiguity")
        evidence_rows = [*support, *precursor_matches]
        support_peaks = [row["peak"]["peak_id"] for row in evidence_rows] + [row["peak_id"] for row in ion_matches]
        support_refs = list(dict.fromkeys(ref for row in [*evidence_rows, *anchors] for ref in row["evidence_refs"]))
        evidence_refs = list(dict.fromkeys([*support_refs, *(ref for ref in candidate["evidence_refs"] if ref in refs_allowed)]))
        ambiguity = any(row["kind"] == "rule_ambiguity" for row in support)
        priority = (pair not in proposed, not anchors, not precursor_matches, not shown_steps,
                    not any(row["kind"] != "rule_ambiguity" for row in support),
                    -candidate.get("strong_reference_peak_count", 0), pair)
        scored.append((priority, dict(formula_candidate_id=bid[0], precursor_hypothesis_id=bid[1], subtype=subtype,
            family_id=family, core_formula=candidate["core_formula"], formula=active_formulas[bid], adduct=source["adduct"],
            reason="ambiguity_rule" if ambiguity else "unselected_observed_candidate" if pair in covered else "source_review",
            composition_options=screen_row["composition_options"],
            source_availability=source["missing_peak_applicability"], observed_support=support,
            observed_peak_count=len({row["peak"]["peak_id"] for row in observations}),
            aligned_precursor_channels=precursor_matches, verified_fragment_steps=shown_steps,
            rule_ion_matches=ion_matches, unverified_comparison_subtypes=comparison_gaps,
            retention_anchors=anchors, retention_anchor_peak_ids=list(dict.fromkeys(row["peak_id"] for row in anchors)),
            support_peak_ids=list(dict.fromkeys(support_peaks)), support_evidence_refs=support_refs,
            evidence_refs=evidence_refs, rules=[ambiguity_rule] if ambiguity else [])))
    step_classes = defaultdict(set)
    for _, row in scored:
        for step in row["verified_fragment_steps"]:
            step_classes[(*_branch(row), step["loss_formula"])].add(row["subtype"])
    targets = [row for _, row in sorted(scored, key=lambda item: item[0])[:_TARGET_LIMIT]]
    for row in targets:
        for step in row["verified_fragment_steps"]:
            step["other_reviewed_subtypes_with_same_step"] = sorted(
                step_classes[(*_branch(row), step["loss_formula"])] - {row["subtype"]})
    return targets
