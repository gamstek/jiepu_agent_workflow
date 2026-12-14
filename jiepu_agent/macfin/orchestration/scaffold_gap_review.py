"""Hydrate only the branch, peak and curated source behind an S3 ranking gap."""

_MISSING_RIVAL_SOURCE = "material_rival_diagnostic_source_unavailable"


def _verified_witnesses(gap, ledger):
    branch = gap["formula_candidate_id"], gap["precursor_hypothesis_id"]
    witnesses = []
    requested_witnesses = gap.get("witnesses", ())
    matched = 0
    for requested in requested_witnesses:
        if not any(requested.get(field) for field in ("loss_candidate_id", "observation_id", "fragment_candidate_id")):
            continue
        found = False
        for relation in ledger.get((*branch, requested["peak_id"]), ()):
            actual = dict(peak_id=requested["peak_id"], loss_candidate_id=relation.loss_candidate_id,
                          observation_id=relation.observation_id, fragment_candidate_id=relation.fragment_candidate_id,
                          source_kind=relation.source_kind)
            supplied = [field for field in actual if field != "peak_id" and requested.get(field) is not None]
            if all(requested[field] == actual[field] for field in supplied):
                found = True
                if actual not in witnesses:
                    witnesses.append(actual)
        matched += found
    return witnesses, bool(requested_witnesses) and matched == len(requested_witnesses)


def _applicable_channels(gap, witness, execution, trusted_rules):
    branch = gap["formula_candidate_id"], gap["precursor_hypothesis_id"]
    evidence = execution.get("channel_evidence", {})
    channels = {row["channel_id"]: row for row in evidence.get("channels", ()) if row["observations"]}
    proven_rules = {
        row["rule_key"] for row in execution.get("checks", ())
        if (row["formula_candidate_id"], row["precursor_hypothesis_id"]) == branch
        and gap["subtype"] in row["supporting_subtypes"] and row["status"] == "conditional_support"
        and row.get("rule_ref") in trusted_rules and not row.get("unverified_conditions")
        and row.get("experiment_scope") and set(row["experiment_scope"].values()) == {"match"}
        and any(signal["peak_id"] == witness["peak_id"]
                and signal["fragment_candidate_id"] == witness["fragment_candidate_id"]
                and signal.get("loss_candidate_id") in (None, witness["loss_candidate_id"])
                and not signal.get("competing_loss_candidate_ids") for signal in row["signals"])
    }
    return list(dict.fromkeys(
        row["channel_id"] for row in evidence.get("bindings", ())
        if (row["formula_candidate_id"], row["precursor_hypothesis_id"]) == branch
        and row["peak_id"] == witness["peak_id"] and row["fragment_candidate_id"] == witness["fragment_candidate_id"]
        and row.get("loss_candidate_id") in (None, witness["loss_candidate_id"])
        and row["channel_id"] in channels and channels[row["channel_id"]]["rule_key"] in proven_rules
    ))


def hydrate_scaffold_ranking_gaps(plan, composition_evidence):
    """Resolve a gap locally only when a curated, comparable channel covers each witness."""
    gaps = [gap for gap in plan["ranking_gaps"] if gap["reason"] == _MISSING_RIVAL_SOURCE]
    if not gaps:
        return plan
    ledger = {(group.formula_candidate_id, group.precursor_hypothesis_id, group.peak_id): group.alternatives
              for group in composition_evidence}
    trusted_rules = {row["evidence_id"] for row in plan["packet"]["rules"]}
    conflicts = []
    for gap in gaps:
        witnesses, all_bound = _verified_witnesses(gap, ledger)
        for witness in witnesses:
            witness["applicable_channel_ids"] = _applicable_channels(
                gap, witness, plan.get("program_rule_execution", {}), trusted_rules)
        resolved = all_bound and all(witness["applicable_channel_ids"] for witness in witnesses)
        conflicts.append(dict(formula_candidate_id=gap["formula_candidate_id"],
                              precursor_hypothesis_id=gap["precursor_hypothesis_id"],
                              subtype=gap["subtype"], witnesses=witnesses,
                              status="local_source_available" if resolved else "source_still_unverified"))
    review = dict(scope="本项只核对诊断资料覆盖。未核验时保留候选；质量差匹配只支持条件性组成关系。",
                  comparisons=conflicts)
    reasons = list(plan["full_review_reasons"])
    if all(row["status"] == "local_source_available" for row in conflicts):
        reasons = [reason for reason in reasons if reason != _MISSING_RIVAL_SOURCE]
    return dict(plan, packet=dict(plan["packet"], ranking_gap_review=review),
                required_records=dict(plan["required_records"], ranking_gap_review=review),
                full_review_reasons=reasons, ranking_gap_review=review)
