"""S4 count evidence and branch repair with synthetic ions and a local model transport."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
import json

import httpx
import pytest

from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES, CORE_TEMPLATES, core_decompositions
from macfin.orchestration.spectrum.calculations import calc, formula_counts, format_formula, library, validate_structure
from macfin.orchestration.core.execution import StageExecutor
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload, unpack_legacy_context
from macfin.orchestration.assembly.modification_counts import _count_basis, count_supplements, prepare_count_review
from macfin.orchestration.assembly.modification_scope import unrepairable_catalog_gap
from macfin.orchestration.core.routing import usable_modification
from macfin.orchestration.kg.scaffold_kg_store import load_scaffold_rule_catalog
from macfin.orchestration.core.schemas import CheckResult, ScaffoldCandidate, SpectrumInput, Stage
from macfin.orchestration.core.state import WorkflowPolicy, WorkflowState
from macfin.orchestration.assembly.structure_assembly import program_assembly, structure_assembly_plan
from test_real_integration import SETTINGS, service
from test_scaffold_evidence_first import S3Transport


def parent_for(subtype, target):
    family, formula = CORE_TEMPLATES[subtype]
    return ScaffoldCandidate(candidate_id=subtype, formula_candidate_id="f", subtype=subtype, family_id=family,
        core_formula=formula, core_smiles=CORE_SMILES[subtype], composition_options=core_decompositions(target, formula))


@pytest.mark.parametrize("subtype, intrinsic", [("flavonol", 1), ("flavone", 0), ("isoflavone", 0)])
def test_whole_counts_match_rdkit_across_different_cores_and_equal_formulas(subtype, intrinsic):
    target = "C18H16O7"
    parent = parent_for(subtype, target)
    basis = _count_basis(parent, target)
    assert basis["core"]["hydroxy"] == intrinsic
    assert len(basis["whole_by_option"]) > 1
    for option in parent.composition_options:
        parts = [m.model_dump() for m in option.modifications]
        result = program_assembly(parent.core_smiles, parts)
        checked = validate_structure(result["smiles"], target, core_subtype=subtype,
            core_smiles=parent.core_smiles, core_formula=parent.core_formula, modifications=parts)
        assert checked["formula_match"] and checked["core_match"] == "pass"
        features = checked["structure_features"]
        assert features["consistency_status"] == "pass"
        assert basis["whole_by_option"][option.option_id] == features["expected_counts"]


def test_complex_counts_unsupported_sites_and_malformed_units_do_not_become_shortcuts():
    parent = parent_for("flavone", "C21H20O7")
    basis = _count_basis(parent, "C21H20O7")
    sugar = next(o for o in parent.composition_options if any(m.name == "hexosyl" for m in o.modifications))
    assert basis["whole_by_option"][sugar.option_id] is None
    assert sugar.option_id in basis["outside_aromatic_site_edits"]
    parent = parent_for("flavone", "C15H10O13")
    basis = _count_basis(parent, "C15H10O13")
    option, = parent.composition_options
    assert option.option_id in basis["outside_aromatic_site_edits"]
    bad = option.model_copy(update={"modifications": (option.modifications[0].model_copy(update={"element_deltas": ()}),)})
    assert _count_basis(parent.model_copy(update={"composition_options": (bad,)}), "C15H10O13") is None
    assert _count_basis(parent, "C15H10O12") is None


def synthetic_spectrum(formula, losses):
    def mass(name):
        return calc._cf.calc_exact_mass(formula_counts(name))
    precursor = mass(formula) + calc.ADDUCTS_POS["[M+H]+"]
    pairs = [(str(precursor - mass(loss)), str(10 + i)) for i, loss in enumerate(losses)]
    return SpectrumInput.from_peak_pairs(spectrum_id="synthetic", precursor_source="user_declared",
        precursor_mz=str(precursor), declared_adduct="[M+H]+", pairs=pairs)


def run_to_s4(tmp_path, monkeypatch, formula, losses, *, subtypes=("flavone",), unassigned=(), force_repair=False,
              reference_tokens=6000):
    monkeypatch.setattr(library, "library_sources", lambda: [])

    def initial(packet, fid):
        packet = unpack_legacy_context(packet)
        rows = packet.get("strict_relations") or packet["fragment_relationships"]["formula_loss_candidates"]
        first = next(r for r in rows if r["formula_candidate_id"] == fid and not r["from_fragment_id"])
        proposals = []
        for subtype in subtypes:
            source = next(s for s in packet["scaffold_candidates"] if s["subtype"] == subtype)
            proposals.append(dict(candidate_id=subtype, formula_candidate_id=fid, subtype=subtype,
                family_id="flavonoid", evidence_refs=source["evidence_refs"], peak_assignments=[] if subtype in unassigned
                else [dict(first["assignment_fields"], channel="composition")]))
        return dict(candidates=proposals)

    upstream = S3Transport(formula, initial)
    packets = []

    def respond(request):
        record = job.client.records[-1]
        if record["stage"] in ("S2", "S3"):
            return upstream(request)
        data = recorded_request_payload(record)
        packets.append(data)
        parent = data["scaffolds"][0]
        proposal = dict(candidate_id="model-" + parent["candidate_id"], scaffold_candidate_id=parent["candidate_id"],
            composition_option_id=parent["composition_options"][-1]["option_id"], evidence_refs=parent["evidence_refs"])
        if len(packets) > 1:
            lid = data["missing_branch_tasks"][0]["inspect_loss_ids"][0]
            loss = next(r for r in data["fragment_relationships"]["formula_loss_candidates"] if r["candidate_id"] == lid)
            proposal["peak_assignments"] = [dict(loss["assignment_fields"], channel="composition")]
        reply = dict(candidates=[proposal])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    settings = replace(SETTINGS, s3_context_mode="evidence_first", s3_max_input_tokens=300000,
                       s3_total_input_tokens=300000, s3_kg_reference_tokens=reference_tokens)
    job = service(tmp_path, respond, settings=settings)

    def publish(state):
        if state.events[-1].kind == "stage_started":
            job.runner.begin_attempt(state.current_attempt_id)
            job.client.attempt_id = state.current_attempt_id

    state = WorkflowState.from_spectrum(run_id="count-check", spectrum=synthetic_spectrum(formula, losses),
                                       policy=WorkflowPolicy(memory_read=False, memory_write=False))
    executor = StageExecutor(job.nodes.mapping(), on_state=publish, evidence_provider=job.nodes.trusted_evidence)
    try:
        for stage in [Stage.FACTS, Stage.FORMULA, Stage.RETRIEVAL, Stage.SCAFFOLD, Stage.MODIFICATION] + (
                [Stage.MODIFICATION] if force_repair else []):
            assert state.current_stage == stage
            state, ok, retry = executor.attempt(state)
            if not ok:
                assert force_repair and stage == Stage.MODIFICATION and len(packets) == 1 and retry, state.attempt_history[-1].errors
            state, dest = executor.transition(state, ok, retry)
        assert dest == "S5"
        return state, packets, job.client.records
    finally:
        job.client.close()


@pytest.fixture
def series(tmp_path, monkeypatch):
    return run_to_s4(tmp_path, monkeypatch, "C18H16O6", ("CH3", "C2H6", "H2O", "CO"))


def test_connected_series_and_checked_table_generate_a_separately_audited_alternative(series):
    state, (packet,), records = series
    parent, = packet["scaffolds"]
    basis = parent["count_basis"]
    assert basis["screening_reference"]["scope"] == "neutral_formula_only"
    assert basis["screening_reference"]["rule_ref"] in packet["allowed_evidence_ids"]
    assert basis["preferred_option_id"] == parent["composition_options"][0]["option_id"]
    assert set(basis["whole_by_option"]) == {o.option_id for o in state.scaffold_assessment.candidates[0].composition_options}
    extra, model = state.modification_assessment.candidates
    assert extra.composition_option_id == basis["preferred_option_id"] != model.composition_option_id
    assert model.candidate_id == "model-flavone" and extra.analysis is None
    assert all(usable_modification(c) and c.peak_audit.target_id == c.candidate_id for c in (model, extra))
    assert extra.peak_assignments == model.peak_assignments and not any(m.position_candidates for m in extra.modifications)
    assert all(c.status == "pass" for c in extra.consistency_checks if not c.check_id.endswith("strong_peak_audit"))
    trace = records[-1]["modification_count_review"]
    assert trace["generated"][extra.candidate_id]["source_id"] == model.candidate_id
    assert trace["branches"]["flavone"]["screening_reference"] == basis["screening_reference"]
    assert trace["branches"]["flavone"]["strong_product_ids"]
    assert trace["branches"]["flavone"]["kg_reference"]["status"] == "signal_only"
    assert len(trace["branches"]["flavone"]["loss_ids"]) == 3
    assert any("independent_substituent_evidence" in q.missing_evidence for q in state.modification_assessment.unresolved)
    plan = structure_assembly_plan("flavone", extra.core_smiles, extra.core_formula,
                                   [m.model_dump() for m in extra.modifications])
    assert plan["status"] == "available"
    assert not list(count_supplements(state.scaffold_assessment, packet, [model, extra], (), set()))
    occupied = [model.model_copy(update={"candidate_id": f"occupied-{i}"}) for i in range(4)]
    assert not list(count_supplements(state.scaffold_assessment, packet, [model], occupied, set()))


def test_no_promotion_on_stale_or_disconnected_evidence(series):
    state, (packet,), records = series
    assessment, card = state.scaffold_assessment, state.facts_result.fact_card
    def compare(sc=assessment, source=card, logs=records):
        view = deepcopy(packet)
        row = view["scaffolds"][0]
        row.pop("count_basis")
        prepare_count_review(sc, source, view, logs)
        return row["count_basis"].get("preferred_option_id")

    assert compare()
    assert not compare(logs=[dict(r, attempt_id="other") for r in records])
    assert not compare(logs=[dict(r, scaffold_program_rule_tables=[]) for r in records])
    assert compare(logs=[dict(r, scaffold_kg_retrieval={}) for r in records]) == compare()
    for change in ("disconnect", "wrong_hypothesis", "bad_refs", "missing_direct"):
        groups = []
        for group in assessment.program_composition_evidence:
            alternatives = []
            for alt in group.alternatives:
                if alt.source_kind == "fragment" and alt.loss_formula == "CH3":
                    if change == "disconnect":
                        alt = alt.model_copy(update={"from_fragment_id": "other"})
                    if change == "wrong_hypothesis":
                        group = group.model_copy(update={"precursor_hypothesis_id": "other"})
                    if change == "bad_refs":
                        alt = alt.model_copy(update={"evidence_refs": ("other",)})
                if change == "missing_direct" and alt.source_kind == "precursor" and alt.loss_formula == "C2H6":
                    continue
                alternatives.append(alt)
            if alternatives:
                groups.append(group.model_copy(update={"alternatives": tuple(alternatives)}))
        assert not compare(sc=assessment.model_copy(update={"program_composition_evidence": tuple(groups)}))
    altered = tuple(f.model_copy(update={"ppm_abs": Decimal("10")}) for f in card.fragment_formula_candidates)
    assert not compare(source=card.model_copy(update={"fragment_formula_candidates": altered}))


def test_diagnostic_minimum_needs_an_independent_ion_and_matching_subtype(tmp_path, monkeypatch):
    formula = "C16H12O6"
    ion = load_scaffold_rule_catalog()["rules"]["DI-2"]["diagnostic_ion"]["ion_formula"]
    parent, target = formula_counts(formula), formula_counts(ion)
    parent["H"] += 1
    loss = format_formula({k: n - target.get(k, 0) for k, n in parent.items()})
    state, (packet,), records = run_to_s4(tmp_path, monkeypatch, formula, ("CH3", loss, "CO"))
    basis = packet["scaffolds"][0]["count_basis"]
    assert basis["conditional_rules"][0]["rule"] == "DI-2"
    trials = records[-1]["modification_count_review"]["branches"]["flavone"]["ring_trials"]
    assert trials[0]["a_ring"] == {"hydroxy": 1, "methoxy": 1}
    assert basis["whole_by_option"][basis["preferred_option_id"]]["methoxy"] == 1
    changed = deepcopy(records)
    kg = next(r["scaffold_kg_rule_execution"] for r in changed if "scaffold_kg_rule_execution" in r)
    for check in kg["checks"]:
        check["supporting_subtypes"] = ["other"]
    changed_review = prepare_count_review(state.scaffold_assessment, state.facts_result.fact_card, packet, changed)
    assert not changed_review.get("flavone", {}).get("ring_trials")
    assert "preferred_option_id" not in packet["scaffolds"][0]["count_basis"]


def test_omitted_unique_branch_uses_its_own_audited_peak_and_keeps_both_cores(tmp_path, monkeypatch):
    state, (packet,), records = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("H2O", "CO", "C2O2"),
                                        subtypes=("flavone", "flavonol"))
    assert all(t["only_registered_option"] for t in packet["missing_branch_tasks"])
    model, supplement = state.modification_assessment.candidates
    assert model.scaffold_candidate_id == "flavone" and supplement.scaffold_candidate_id == "flavonol"
    assert model.modifications[0].count == supplement.modifications[0].count + 1
    assert all(usable_modification(c) for c in (model, supplement))
    assert records[-1]["modification_count_review"]["generated"][supplement.candidate_id]["source_id"] == "flavonol"


def test_no_program_only_admission_and_repair_preserves_ready_order(tmp_path, monkeypatch):
    state, packets, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("H2O", "CO", "C2O2"),
        subtypes=("flavone", "flavonol"), unassigned=("flavonol",), force_repair=True)
    first, retry = packets
    assert first["scaffolds"][1]["peak_assignments"] == []
    assert retry["modification_task_scope"]["target_scaffold_ids"] == ["flavonol"]
    assert retry["missing_branch_tasks"][0]["inspect_loss_ids"]
    assert [c.scaffold_candidate_id for c in state.modification_assessment.candidates] == ["flavone", "flavonol"]
    assert all(usable_modification(c) for c in state.modification_assessment.candidates)


def test_repair_keeps_audit_for_closed_branch_locally_only(tmp_path, monkeypatch):
    state, packets, records = run_to_s4(tmp_path, monkeypatch, "C18H16O6", ("CH3", "C2H6", "CO"),
        subtypes=("flavone", "flavonol"), unassigned=("flavonol",), force_repair=True)
    first, retry = [r for r in records if r["stage"] == "S4"]
    receipt = retry["modification_count_review"]
    assert receipt["retained_from_attempt_id"] == first["attempt_id"]
    assert receipt["s3_attempt_id"] == state.scaffold_assessment.attempt_id
    assert receipt["branches"]["flavone"] == first["modification_count_review"]["branches"]["flavone"]
    assert [s["candidate_id"] for s in packets[-1]["scaffolds"]] == ["flavonol"]
    assert "modification_count_review" not in packets[-1]


def test_catalog_gap_requires_locked_core_complete_audit_and_no_other_issue(series):
    state, _, _ = series
    parent, = state.scaffold_assessment.candidates
    plan = state.modification_assessment.candidates[-1]

    def lock(target):
        return CheckResult(check_id=target + ":generic_core_definition", target_id=target, status="pass",
                           evidence_refs=("core-check",), reason="checked")

    parent = parent.model_copy(update=dict(composition_options=(), evaluation_checks=(lock(parent.candidate_id),)))
    checks = tuple(c.model_copy(update={"status": "unknown" if c.check_id.endswith(
        (":modification_identity", ":registered_composition")) else "pass"}) for c in plan.consistency_checks)
    full = plan.peak_audit.model_copy(update=dict(rows=tuple(r for r in plan.peak_audit.rows if r.assignment),
                                                unexplained_strong_peak_ids=()))
    pending = plan.model_copy(update=dict(peak_audit=full, consistency_checks=checks + (lock(plan.candidate_id),)))
    target = "C16H13NO3"
    assert unrepairable_catalog_gap(parent, target, [pending]) == ("N",)
    assert not usable_modification(pending)
    assert not unrepairable_catalog_gap(parent, "C16H12O3", [pending])
    assert not unrepairable_catalog_gap(parent.model_copy(update={"evaluation_checks": ()}), target, [pending])
    for change in (dict(peak_audit=plan.peak_audit),
                   dict(peak_audit=full.model_copy(update={"annotation_errors": ("bad",)})),
                   dict(scaffold_candidate_id="other"), dict(core_smiles=None),
                   dict(consistency_checks=checks + (lock("other"),))):
        assert not unrepairable_catalog_gap(parent, target, [pending, pending.model_copy(update=change)])
