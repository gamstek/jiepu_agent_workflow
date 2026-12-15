"""Lossless S4/S6 tables and invalid layout fallbacks."""
from copy import deepcopy
import json

import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import _encode_legacy_scaffold


def _roundtrip(payload, stage):
    source = deepcopy(payload)
    text, _, audit = _encode_legacy_scaffold(payload, modification=stage == "S4", delivery=stage == "S6")
    key = "modification_context_encoding" if stage == "S4" else "delivery_context_encoding"
    record = {key: audit, "request": {"messages": [{"content": text}]}}
    assert audit["format"] == "legacy_table" and audit["round_trip_verified"]
    assert payload == source and recorded_request_payload(record) == source
    return json.loads(text), record


def test_assignment_ids_follow_their_own_row_and_preserve_nonstandard_values():
    rows = []
    for i in range(12):
        fields = dict(peak_id=f"p{i}", fragment_candidate_id=f"ff{i}", loss_candidate_id=f"loss-{i}",
                      loss_observation_id=f"obs-{i}", explanation_basis="composition_relation", region="unknown")
        rows.append(dict(candidate_id=f"loss-{i}", to_fragment_id=f"ff{i}", observation_id=f"obs-{i}",
                         formula_candidate_id=f"f{i%3}", assignment_fields=fields))
    packet = dict(fragment_relationships=dict(formula_loss_candidates=rows))
    wire, record = _roundtrip(packet, "S4")
    table = wire["fragment_relationships"]["formula_loss_candidates"]["$table"]
    assert "assignment_peak_id" in table["columns"]
    table["assignment_fields"] = {}
    record["request"]["messages"][0]["content"] = json.dumps(wire)
    with pytest.raises(ValueError, match="Unknown assignment"):
        recorded_request_payload(record)
    rows[-1]["assignment_fields"]["region"] = "A"
    text, _, _ = _encode_legacy_scaffold(packet, modification=True)
    assert json.loads(text)["fragment_relationships"]["formula_loss_candidates"] == rows


def test_peak_layers_share_only_exact_values_across_distinct_and_repeated_parents():
    common = dict(ion_formula="unknown", element_difference="unknown", mechanism="unknown",
                  rule_applicability="unknown", region="unknown", position="unknown")
    def block(target, other):
        return dict(target_id=target, columns=["peak_id", "evidence_layers", "status"],
                    rows=[[f"p{i}", dict(common, ion_formula=other if i == 1 else "unknown"),
                           "unexplained"] for i in range(14)])
    packet = dict(peak_analysis=[block("m1", "checked"), block("m2", "unknown"), block("m3", "checked")])
    wire, record = _roundtrip(packet, "S6")
    assert len(wire["$peak_layers"]) == 2
    assert wire["peak_analysis"][2]["rows"] == {"$same_row": 0}
    decoded = recorded_request_payload(record)["peak_analysis"]
    assert decoded[0]["rows"][0][1] is not decoded[0]["rows"][2][1]
    assert decoded[0]["rows"][0][1] is not decoded[2]["rows"][0][1]
    for invalid in (True, -1, 2, "1"):
        wire["peak_analysis"][0]["rows"][1][1] = invalid
        record["request"]["messages"][0]["content"] = json.dumps(wire)
        with pytest.raises(ValueError, match="Invalid shared column index"):
            recorded_request_payload(record)


def test_plans_preserve_atom_numbers_and_loss_refs_keep_order():
    plan = dict(plan_id="p", sites=[dict(atom_index=31-i, position=str(i), region="A",
                allowed_modifications=["hydroxy", "methoxy", "methyl"]) for i in range(8)])
    wire, _ = _roundtrip(dict(structure_assembly_plans=[plan]), "S5")
    assert "allowed_modifications" in wire["structure_assembly_plans"][0]["sites"]["$table"]["shared"]
    refs = ["call-0001", "call-0005", "call-0009"]
    losses = dict(columns=["candidate_id", "evidence_refs"],
                  rows=[[f"p{i}", refs if i%2 else refs[::-1]] for i in range(48)])
    wire, _ = _roundtrip(dict(derived_precursor_losses=losses), "S6")
    assert wire["$loss_refs"] == [refs[::-1], refs]
    losses["rows"] = losses["rows"][:2]
    text, _, audit = _encode_legacy_scaffold(dict(derived_precursor_losses=losses), delivery=True)
    assert audit["fallback"] == "no_size_reduction"
    assert json.loads(text)["derived_precursor_losses"] == losses
