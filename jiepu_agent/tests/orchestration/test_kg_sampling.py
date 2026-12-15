"""Offline tests for the boundary between reverified KG data and S5 sampling."""
from copy import deepcopy

import pytest

from macfin.orchestration.kg import kg_decisions, kg_sampling
from macfin.orchestration.scoring import scoring, structure_contrast
from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES
from macfin.orchestration.kg.kg_sampling import plan_sampling, sampling_index
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.assembly.structure_assembly import assemble_structure, program_site_options, structure_assembly_plan
from macfin.orchestration.assembly.structure_repair import structure_identity
from test_kg_decisions import _compete, _score
from test_modification_counts import run_to_s4


@pytest.fixture
def branch(tmp_path, monkeypatch):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H4O4", "CO", "H2O"), reference_tokens=0)
    sc = state.scaffold_assessment
    parent = next(s for s in sc.candidates if s.subtype == "flavone")
    return state, sc, state.facts_result.fact_card, parent


def test_site_trials_survive_zero_prompt_budget_but_not_wrong_branch_or_source(branch, monkeypatch, tmp_path):
    _, sc, card, parent = branch
    fid = parent.formula_candidate_id
    plan = structure_assembly_plan("flavone", parent.core_smiles, parent.core_formula,
                                   [dict(name="hydroxy", count=4)])
    index = sampling_index(sc, card, {fid})
    review = index[fid]
    signals, trials, hints, audit = plan_sampling(review, parent, plan, card.spectrum, set(review.products), [])
    assert audit["use"] == "sampling_only" and audit["direct_peak_count"] >= 1
    assert signals and any(h.get("positions") == {"hydroxy": ["3'", "4'"]} for h in hints)
    assert not trials
    assert not sampling_index(sc, card, {"absent"})
    assert not sampling_index(sc.model_copy(update={"attempt_id": "other"}), card, {fid})
    assert not sampling_index(sc.model_copy(update={"kg_decision_evidence": None}), card, {fid})
    assert not sampling_index(sc, card.model_copy(update={
        "spectrum": card.spectrum.model_copy(update={"declared_adduct": "[M-H]-"})}), {fid})
    monkeypatch.setattr(kg_decisions, "_ROOT", tmp_path)
    rechecked = sampling_index(sc, card, {fid})[fid]
    assert not any(s for _, s in rechecked.verified.values())
    assert not any(h.get("rule_key") for h in plan_sampling(rechecked, parent, plan, card.spectrum, (), [])[2])


def test_table_sees_strict_unretrieved_peaks_and_rechecks_trial_ids(branch):
    _, sc, card, parent = branch
    fid = parent.formula_candidate_id
    receipt = sc.kg_decision_evidence.model_copy(update={"signals": ()})
    index = sampling_index(sc.model_copy(update={"kg_decision_evidence": receipt}), card, {fid})
    assert index[fid].verified and not any(s for _, s in index[fid].verified.values())
    plan = structure_assembly_plan("flavone", parent.core_smiles, parent.core_formula,
                                   [dict(name="hydroxy", count=4)])
    stale = dict(rule="DI-1", formula_candidate_id=fid, peak_id="absent", precursor_hypothesis_id="old",
                 a_ring={"hydroxy": 2})
    signals, trials, _, audit = plan_sampling(index[fid], parent, plan, card.spectrum, set(), [stale])
    assert not signals and not trials and audit["table_matches"]
    assert all(h["peak_id"] in index[fid].verified for h in audit["table_matches"])


def test_spare_slots_exclude_sibling_graph_before_assembly():
    data = dict(core_subtype="flavone", core_smiles=CORE_SMILES["flavone"], core_formula="C15H10O2",
                modifications=[dict(name="hydroxy", count=3)])
    plan = structure_assembly_plan(**data)
    def graph(edits):
        result = assemble_structure(**data, plan_id=plan["plan_id"], site_edits=edits, program_selected=True)
        return structure_identity(result["smiles"]).removeprefix("mol:")
    first = graph(program_site_options(plan, data["core_smiles"])[0])
    spare = program_site_options(plan, data["core_smiles"], excluded_graphs={first})
    assert spare and first not in {graph(edits) for edits in spare}


def test_one_loss_verification_per_scoring_call(branch, monkeypatch):
    state, _, _, _ = branch
    state = _compete(state, ["O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",
                             "O=c1cc(-c2ccccc2)oc2c(O)c(O)c(O)c(O)c12"])
    expected = _score(state)
    calls = []
    def counted(*args):
        calls.append(args[2])
        return kg_sampling.modification_loss_index(*args)
    monkeypatch.setattr(scoring, "modification_loss_index", counted)
    monkeypatch.setattr(structure_contrast, "modification_loss_index", counted)
    assert _score(state) == expected and len(calls) == 1


def test_cached_field_layout_still_rechecks_deep_evidence_after_restore(branch):
    state = branch[0]
    doc = state.model_dump(mode="json")
    WorkflowState.model_validate(deepcopy(doc))
    for row in [doc["facts_result"]["fact_card"]["formula_loss_candidates"][-1],
                doc["scaffold_assessment"]["program_composition_evidence"][0]["alternatives"][0]]:
        before = row["evidence_refs"]
        row["evidence_refs"] = ["unknown-evidence"]
        with pytest.raises(ValueError, match="unknown (run )?evidence ID: unknown-evidence"):
            WorkflowState.model_validate(deepcopy(doc))
        row["evidence_refs"] = before
