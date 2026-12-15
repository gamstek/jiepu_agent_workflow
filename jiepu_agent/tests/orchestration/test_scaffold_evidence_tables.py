"""The shared S3 formats retain every logical field and evidence reference."""

import json

from macfin.orchestration.scaffold.legacy_scaffold_table import (
    pack_scaffold_review_context,
    pack_scaffold_short_context,
    recorded_request_payload,
    unpack_legacy_context,
    unpack_scaffold_short_context,
)
from macfin.orchestration.llm.model_client import _encode_legacy_scaffold, _encode_scaffold_short


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def strict_relation(index, formula, fragment, observation, peak):
    loss = f"floss-{index:012x}"
    return dict(candidate_id=loss, formula_candidate_id=formula, observation_id=observation,
                from_fragment_id=None, to_fragment_id=fragment, loss_formula="CO", exact_mass="27.9949",
                error_mda="0.01", evidence_refs=["call-verified"],
                assignment_fields=dict(peak_id=peak, fragment_candidate_id=fragment,
                                       loss_candidate_id=loss, loss_observation_id=observation,
                                       explanation_basis="composition_relation", region="unknown"))


def short_packet():
    peaks, fragments, relations, observations, coverage = [], [], [], [], []
    for branch in ("a", "b"):
        formula, hypothesis = "formula-" + branch, "hypothesis-" + branch
        branch_peaks = []
        for index in range(12):
            peak = f"peak-{index}"
            fragment = f"fragment-{branch}-{index}"
            observation = f"observation-{branch}-{index}"
            if branch == "a":
                peaks.append(dict(peak_id=peak, mz=str(index + 100), relative_intensity_pct="10.0"))
            fragments.append(dict(candidate_id=fragment, formula_candidate_id=formula, peak_id=peak,
                                  ion_formula="C8H6O2", mass_match_tier="strict", ppm_abs="0.125"))
            observations.append(dict(observation_id=observation, precursor_hypothesis_id=hypothesis,
                                     from_peak_id=None, to_peak_id=peak, delta_da="27.99491"))
            offsets = 24 if branch == "a" else 48
            pair = [dict(strict_relation(offsets + index * 2 + suffix, formula, fragment, observation, peak),
                         precursor_hypothesis_id=hypothesis) for suffix in (0, 1)]
            # Match the production row order, with assignment_fields last.
            for row in pair:
                row["assignment_fields"] = row.pop("assignment_fields")
            relations.extend(pair)
            branch_peaks.append(dict(peak_id=peak, is_strong=True, strict_fragment_ids=[fragment],
                                     strict_loss_ids=[row["candidate_id"] for row in pair],
                                     evidence_refs=["call-verified"]))
        coverage.append(dict(formula_candidate_id=formula, precursor_hypothesis_id=hypothesis, peaks=branch_peaks))
    return dict(task="scaffold_evidence_first", formula_candidates=[dict(candidate_id="formula-a")], peaks=peaks,
                fragments=fragments, observations=observations, strict_relations=relations, strong_peak_coverage=coverage)


def test_review_reuses_identical_rows_and_values_without_loss():
    original = short_packet()
    fragments = original["fragments"]
    peaks = original["peaks"]
    rules = [dict(evidence_id=f"rule-{i}", excerpt=f"keep exact source {i}: " + "rule evidence " * 30) for i in range(6)]
    required = dict(peaks=peaks, fragments=[dict(row, theoretical_mz="100.004570") for row in fragments],
                    rules=[dict(row) for row in rules], strict_relations=original["strict_relations"])
    required["rules"][-1]["excerpt"] += " relevant condition"
    # The same ID does not permit overriding a supplied null with a source value.
    required["fragments"][-1]["ion_formula"] = None
    payload = dict(peaks=peaks, fragment_formula_candidates=fragments, rules=rules, scaffold_required_records=required)
    packet = pack_scaffold_review_context(payload)
    recipe = packet["$scaffold_review"]
    assert recipe["strict_relation_assignments"]
    assert {"rules", "peaks"} <= recipe["shared_records"].keys()
    assert compact(unpack_legacy_context(packet)) == compact(payload)

    old_wire, _, _ = _encode_legacy_scaffold(payload)
    new_wire, _, metadata = _encode_legacy_scaffold(payload, scaffold_review=True)
    assert metadata["format"] == "legacy_table" and metadata["scaffold_review_shared"]
    assert len(new_wire) < len(old_wire)
    assert compact(unpack_legacy_context(json.loads(new_wire))) == compact(payload)


def test_short_tables_round_trip_assignments_and_branch_specific_peak_references():
    payload = short_packet()
    encoded = pack_scaffold_short_context(payload)
    recipe = encoded["scaffold_short_tables"]
    assert recipe["strict_relation_assignments"]
    assert recipe["coverage_shared_fields"] == ["strict_fragment_ids", "strict_loss_ids"]
    assert encoded["task"] == payload["task"]
    assert encoded["formula_candidates"] == payload["formula_candidates"]
    assert compact(unpack_scaffold_short_context(encoded)) == compact(payload)
    wire, _, metadata = _encode_scaffold_short(payload)
    assert metadata["format"] == "scaffold_short_table"
    assert compact(recorded_request_payload(dict(request=dict(messages=[dict(content=wire)]),
        scaffold_context_encoding=metadata))) == compact(payload)

    payload["strong_peak_coverage"][0]["peaks"][0]["strict_loss_ids"].reverse()
    reordered = pack_scaffold_short_context(payload)
    assert reordered["scaffold_short_tables"]["coverage_shared_fields"] == ["strict_fragment_ids"]
    assert compact(unpack_scaffold_short_context(reordered)) == compact(payload)


def test_short_observations_preserve_optional_column_presence_and_order():
    payload = short_packet()
    original_observations = payload["observations"]
    original_observations[1]["library_match_formulas"] = None
    original_observations[2]["library_match_formulas"] = []
    original_observations[3]["library_match_formulas"] = ["CO", "CO", "C2H4"]
    original_observations.append(dict(original_observations[3]))
    original = compact(payload)

    wire, _, metadata = _encode_scaffold_short(payload)
    encoded = json.loads(wire)
    assert metadata["format"] == "scaffold_short_table"
    table = encoded["observations"]["$table"]
    assert table["optional_last"] == table["columns"][-1] == "library_match_formulas"
    assert len(table["rows"][0]) == len(table["rows"][1]) - 1
    assert table["rows"][1][-1] is None
    assert table["rows"][2][-1] == []
    assert table["rows"][3][-1] == ["CO", "CO", "C2H4"]
    assert "显式 null" in table["optional_last_note"]
    assert compact(unpack_scaffold_short_context(encoded)) == original
    assert compact(payload) == original

    # Previously stored short packets can still carry literal observation lists.
    encoded["observations"] = original_observations
    assert compact(unpack_scaffold_short_context(encoded)) == original

    # An optional column preceding required fields cannot use the short row form.
    row = original_observations[1]
    original_observations[1] = dict(library_match_formulas=row.pop("library_match_formulas"), **row)
    packed = pack_scaffold_short_context(payload)
    assert isinstance(packed["observations"], list)
    assert compact(unpack_scaffold_short_context(packed)) == compact(payload)

    tiny = dict(payload, observations=[{"a": 0}, {"a": 1, "library_match_formulas": []}])
    assert pack_scaffold_short_context(tiny)["observations"] == tiny["observations"]


def test_short_evidence_references_keep_exact_measurements_and_existing_ids():
    payload = short_packet()
    payload["raw_diagnostic_evidence"] = [
        dict(diagnostic_hits=dict(rows=[
            dict(channel=f"channel-{index}", obs_mz=float(peak["mz"]), peak_id=peak["peak_id"],
                 obs_int=float(peak["relative_intensity_pct"]), reference=f"reference-{cycle}-{index}")
            for cycle in range(3) for index, peak in enumerate(payload["peaks"])
        ]))
    ]
    wire, decoder, metadata = _encode_scaffold_short(payload)
    old_wire, old_decoder, _ = _encode_scaffold_short(payload, reference_evidence=False)
    packet = json.loads(wire)
    recipe = packet["scaffold_short_tables"]
    assert recipe["assignment_peak_from_observation"]
    assert recipe["diagnostic_peak_references"]
    assert "assignment_peak_id" not in compact(packet["strict_relations"])
    assert compact(unpack_scaffold_short_context(packet)) == compact(payload)
    assert compact(unpack_scaffold_short_context(json.loads(old_wire))) == compact(payload)
    assert "peak_reference" in decoder
    assert len((wire + decoder).encode()) < len((old_wire + old_decoder).encode())
    assert compact(recorded_request_payload(dict(request=dict(messages=[dict(content=wire)]),
        scaffold_context_encoding=metadata))) == compact(payload)

    # Same numeric value with a distinct JSON type must remain inline.
    payload["raw_diagnostic_evidence"][0]["diagnostic_hits"]["rows"][0]["obs_mz"] = 100
    # A repeated source ID is ambiguous even when its values happen to agree.
    payload["observations"].append(dict(payload["observations"][0]))
    packet = pack_scaffold_short_context(payload)
    assert "assignment_peak_from_observation" not in packet["scaffold_short_tables"]
    assert compact(unpack_scaffold_short_context(packet)) == compact(payload)


def test_short_cross_references_preserve_ordered_paths_and_candidate_specific_evidence():
    payload = short_packet()
    paths = []
    for index, peak in enumerate(payload["peaks"]):
        target = f"next-peak-with-a-long-id-{index}"
        edge = f"path-observation-{index}"
        payload["observations"].append(dict(observation_id=edge, precursor_hypothesis_id="hypothesis-a",
                                            from_peak_id=peak["peak_id"], to_peak_id=target, delta_da="25.0"))
        paths.append(dict(path_id=f"path-{index}", peak_ids=[None, peak["peak_id"], target],
                          loss_ids=[f"observation-a-{index}", edge]))
    payload["paths"] = paths
    for index, row in enumerate(payload["strict_relations"]):
        row["source_kind"] = "precursor" if index % 2 else "fragment"
        row["from_fragment_id"] = None if index % 2 else "bound-source-fragment"
    payload["scaffold_candidates"] = [
        dict(formula_candidate_id="formula-a", precursor_hypothesis_id="hypothesis-a",
             subtype=f"subtype-{index}", family_id="flavonoid", status="eligible") for index in range(24)
    ]
    payload["raw_diagnostic_evidence"] = [
        dict(formula_candidate_id=row["formula_candidate_id"], subtype=row["subtype"],
             diagnostic_hits=dict(rows=[dict(peak_id="peak-1", observed_channel="source-specific-diagnostic")]),
             missing_peak_applicability=dict(status="unavailable", reason="independent condition " * 20))
        for row in payload["scaffold_candidates"]
    ]
    payload["raw_diagnostic_evidence"][-1]["missing_peak_applicability"] = dict(status="unknown", reason=None)
    original = compact(payload)

    packet = pack_scaffold_short_context(payload)
    recipe = packet["scaffold_short_tables"]
    assert recipe["candidate_tables"] == ["scaffold_candidates"]
    assert "source_kind" in recipe["strict_reference_columns"]
    assert recipe["path_reference_columns"] == {"peak_ids": 1}
    assert "missing_peak_applicability" in recipe["diagnostic_group_refs"]
    assert compact(unpack_scaffold_short_context(packet)) == original
    assert compact(unpack_scaffold_short_context(packet)) == original
    assert compact(payload) == original

    # An inconsistent path or branch field must retain its original value.
    paths[0]["peak_ids"] = [None, "another-peak", paths[0]["peak_ids"][-1]]
    payload["strict_relations"][0]["formula_candidate_id"] = "formula-not-in-fragment"
    packet = pack_scaffold_short_context(payload)
    recipe = packet["scaffold_short_tables"]
    assert "path_reference_columns" not in recipe
    assert "formula_candidate_id" not in recipe.get("strict_reference_columns", {})
    assert compact(unpack_scaffold_short_context(packet)) == compact(payload)


def test_normalized_loss_catalog_preserves_exact_pairs_and_unique_source_fragments():
    payload = short_packet()
    by_fragment = {row["candidate_id"]: row for row in payload["fragments"]}
    by_observation = {row["observation_id"]: row for row in payload["observations"]}
    pairs = (("C11H14O4", "210.0892088320000"), ("C11H14O4", "210.089208832"),
             ("C12H16O5", "240.099773516"), ("C14H18O6", "282.110338200"))
    for index, row in enumerate(payload["strict_relations"]):
        target = by_fragment[row["to_fragment_id"]]
        fragment_number = int(target["peak_id"].split("-")[1])
        source_number = (fragment_number + 1) % 12
        source = row["to_fragment_id"].rsplit("-", 1)[0] + f"-{source_number}"
        row["from_fragment_id"] = source
        by_observation[row["observation_id"]]["from_peak_id"] = by_fragment[source]["peak_id"]
        row["loss_formula"], row["exact_mass"] = pairs[index % len(pairs)]

    original = compact(payload)
    packet = pack_scaffold_short_context(payload)
    recipe = packet["scaffold_short_tables"]
    assert "from_fragment_id" in recipe["strict_reference_columns"]
    assert recipe["loss_formula_mass_pairs"]["rows"] == list(map(list, pairs))
    assert compact(unpack_scaffold_short_context(packet)) == original

    previous = pack_scaffold_short_context(payload, normalize_evidence=False)
    assert "loss_formula_mass_pairs" not in previous["scaffold_short_tables"]
    assert compact(unpack_scaffold_short_context(previous)) == original

    # Distinct fragment candidates at the same peak make the source uncertain.
    payload["fragments"].append(dict(payload["fragments"][0], candidate_id="another-fragment"))
    packet = pack_scaffold_short_context(payload)
    assert "from_fragment_id" not in packet["scaffold_short_tables"].get("strict_reference_columns", {})
    assert compact(unpack_scaffold_short_context(packet)) == compact(payload)


def test_review_catalog_restores_repeated_list_diagnostics_and_null_unchanged():
    payload = short_packet()
    evidence = [dict(formula_candidate_id=f"formula-{index}", subtype="flavone",
                     contrasting_channels=[dict(peak_id=f"peak-{index % 2}", source="verbatim reference " * 25)],
                     diagnostic_hits=[], missing_peak_applicability=None) for index in range(12)]
    required = {"raw_diagnostic_evidence": evidence}
    original = dict(scaffold_required_records=required)
    packed = pack_scaffold_review_context(original)
    assert "contrasting_channels" in packed["$scaffold_review"]["diagnostic_group_refs"]
    assert "missing_peak_applicability" not in packed["$scaffold_review"]["diagnostic_group_refs"]
    assert compact(unpack_legacy_context(packed)) == compact(original)
    assert compact(unpack_legacy_context(packed)) == compact(original)
