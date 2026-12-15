"""Synthetic spectra, real KG/graph operations, no evaluation labels or network."""
from copy import deepcopy

import pytest
from rdkit import Chem
from rdkit.Chem.rdMolDescriptors import CalcMolFormula

from macfin.orchestration.kg import kg_decisions, rule_checks
from macfin.orchestration.scoring.candidate_ranking import structure_comparison
from macfin.orchestration.kg.kg_decisions import decision_index
from macfin.orchestration.core.schemas import ScaffoldAssessment, StructureCandidate, StructureCandidates
from macfin.orchestration.scoring.scoring import load_scoring_config, score_candidates
from macfin.orchestration.assembly.structure_assembly import program_assembly, program_site_options, structure_assembly_plan
from test_modification_counts import run_to_s4


@pytest.fixture
def diagnostic(tmp_path, monkeypatch):
    return run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C8H6O2", "CO", "H2O"))


def _compete(state, smiles):
    mods = state.modification_assessment.candidates
    candidates = tuple(StructureCandidate(candidate_id=f"g{i}", modification_candidate_id=mods[i % len(mods)].candidate_id,
        smiles=s, computed_formula=CalcMolFormula(Chem.MolFromSmiles(s)), generation_source="fixture",
        smiles_validity="pass", formula_match="pass") for i, s in enumerate(smiles))
    return state.model_copy(update={"structure_candidates": StructureCandidates(
        attempt_id="S5", status="partial", candidates=candidates)})


def _score(state, enabled=True):
    return score_candidates(state, selected_ids=["g0", "g1"],
                            configuration=dict(load_scoring_config(), kg_contrast=enabled))


def _peaks(score):
    return score["dimensions"]["peak_explainability"]


def test_zero_excerpt_budget_keeps_cells_and_does_not_add_model_assignments(tmp_path, monkeypatch, diagnostic):
    state, (packet,), records = diagnostic
    limited, _, calls = run_to_s4(tmp_path / "zero", monkeypatch, "C15H10O6", ("C8H6O2", "CO", "H2O"),
                                  reference_tokens=0)
    receipt = state.scaffold_assessment.kg_decision_evidence
    assert receipt == limited.scaffold_assessment.kg_decision_evidence
    assert not next(c for c in calls if c["stage"] == "S3")["scaffold_kg_retrieval"]["added_tokens"]
    assert len(receipt.signals) == 3
    assert {src.kind for src in receipt.signals[0].sources} == {"ion", "clause"}
    checked = records[-1]["modification_count_review"]["branches"]["flavone"]["kg_checked_losses"]
    assert checked == {row.peak_id: row.loss_id for row in receipt.signals}
    assert set(packet["missing_branch_tasks"][0]["inspect_loss_ids"]) <= set(checked.values())
    assert len(packet["scaffolds"][0]["peak_assignments"]) == 1
    assert "kg_decision_evidence" not in packet


def test_restored_state_rebinds_peak_source_and_branch(diagnostic, tmp_path, monkeypatch):
    state, _, _ = diagnostic
    sc = ScaffoldAssessment.model_validate_json(state.scaffold_assessment.model_dump_json())
    receipt = sc.kg_decision_evidence
    sig = receipt.signals[-1]
    card = state.facts_result.fact_card

    def bound(row=sig, attempt=sc.attempt_id):
        data = receipt.model_copy(update=dict(attempt_id=attempt, signals=(row,)))
        current = sc.model_copy(update={"kg_decision_evidence": data})
        return decision_index(current, card, {sig.formula_candidate_id})[0]

    assert bound() and not bound(attempt="unrelated")
    for field in ("precursor_hypothesis_id", "peak_id", "loss_id", "observation_id", "fragment_id", "ion", "loss_formula"):
        assert not bound(sig.model_copy(update={field: "unrelated"}))
    assert not bound(sig.model_copy(update={"charge": -1}))
    for change in (dict(sha256="0" * 64), dict(line=1)):
        assert not bound(sig.model_copy(update={"sources": (sig.sources[0].model_copy(update=change),)}))
    assert not decision_index(sc, card, {"different-formula"})[0]
    monkeypatch.setattr(kg_decisions, "_ROOT", tmp_path)
    assert not bound()


def test_s5_preview_prefers_uncovered_strong_product_within_original_budget(diagnostic):
    state, _, _ = diagnostic
    sc = state.scaffold_assessment
    mod = state.modification_assessment.candidates[0]
    fid = sc.candidates[0].formula_candidate_id
    verified = decision_index(sc, state.facts_result.fact_card, {fid})[0][fid]
    pid = sc.kg_decision_evidence.signals[0].peak_id
    signals = [(pid, 10, verified[pid][0])]
    plan = structure_assembly_plan("flavone", mod.core_smiles, mod.core_formula,
                                   [m.model_dump() for m in mod.modifications])
    audit = {}
    options = program_site_options(plan, mod.core_smiles, target_formula="C15H10O6", kg_signals=signals,
                                   kg_audit=audit)
    assert len(options) == 3 and audit == {"peak_ids": [pid], "use": "sampling_only"}
    assert all(len(edits) == 4 for edits in options)


def test_conditional_clause_and_source_cell_never_stack(diagnostic):
    state, _, _ = diagnostic
    state = _compete(state, ["O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12", "O=c1cc(-c2ccccc2)oc2c(O)c(O)c(O)c(O)c12"])
    rows = _score(state)
    pid = state.scaffold_assessment.kg_decision_evidence.signals[0].peak_id
    assert rows[1]["dimensions"]["chemical_evidence"]["kg_structure_mismatch"] == {pid: ["DI-1"]}
    assert rows[0]["overall_score"] > rows[1]["overall_score"]
    assert "kg_contrast" not in _peaks(_score(state, False)[0])
    peak = _peaks(rows[0])
    support = [item for key in ("graph_contrast", "kg_contrast") for item in peak.get(key, {}).get("support", ())
               if item["peak_id"] == pid]
    assert len(support) == 1
    assert structure_comparison(rows)["top_candidate_ids"] == ["g0"]
    old = state.scaffold_assessment.model_copy(update={"kg_decision_evidence": None})
    assert _score(state.model_copy(update={"scaffold_assessment": old})) == _score(state, False)


def test_exact_screening_needs_bound_column_and_independent_series(tmp_path, monkeypatch):
    state, _, records = run_to_s4(tmp_path, monkeypatch, "C18H16O6", ("CH3", "C2H6", "H2O", "CO"))
    sc, card = state.scaffold_assessment, state.facts_result.fact_card
    receipt = sc.kg_decision_evidence
    screen, = receipt.screening_rows
    assert records[-1]["modification_count_review"]["branches"]["flavone"]["exact_screening_line"] == screen.line
    assert decision_index(sc, card, {screen.formula_candidate_id})[1]
    mods = state.modification_assessment.candidates
    state = _compete(state, [program_assembly(m.core_smiles, [v.model_dump() for v in m.modifications])["smiles"]
                             for m in mods])
    rows = _score(state)
    hits = [hit for r in rows for hit in _peaks(r)["kg_contrast"]["support"]]
    assert [hit["methods"] for hit in hits] == [["SM-3_and_methyl_series"]]
    assert hits[0]["screening"] == {"rule_ref": screen.rule_ref, "line": screen.line}
    for update in (dict(line=screen.line + 1), dict(combination="OH"), dict(subtype="flavanone")):
        data = receipt.model_copy(update={"screening_rows": (screen.model_copy(update=update),)})
        changed = sc.model_copy(update={"kg_decision_evidence": data})
        assert not decision_index(changed, card, {screen.formula_candidate_id})[1]
    broken = sc.model_copy(update={"program_composition_evidence": tuple(
        group for group in sc.program_composition_evidence if not any(a.loss_formula == "C2H6" for a in group.alternatives))})
    assert not any(_peaks(r).get("kg_contrast", {}).get("support")
                   for r in _score(state.model_copy(update={"scaffold_assessment": broken})))


def test_diagnostic_contracts_follow_registry_and_require_the_registered_source(monkeypatch):
    registry = deepcopy(rule_checks.registered_rules())
    path = "skills/test/rules/synthetic.md"
    registry[path, "new"] = registry[rule_checks.SOURCE, "DI-1"]
    monkeypatch.setattr(rule_checks, "registered_rules", lambda: registry)
    item, = rule_checks.catalog({"ref": path})
    assert item["rule_key"] == "new"
    assert all(row["rule_key"] != "new" for row in rule_checks.catalog({"ref": rule_checks.SOURCE}))
    assert not rule_checks.catalog({"ref": "skills/flavonoid-pmf-msms/rules/pmf-flavone-dpi.md"})


def test_conditional_only_is_visible_but_never_a_standalone_vote(tmp_path, monkeypatch):
    # C15H11O6+ minus C7H4O4 leaves the registered C8H7O2+ channel.
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H4O4", "CO", "H2O"))
    sc = state.scaffold_assessment
    receipt = sc.kg_decision_evidence
    row = next(r for r in receipt.signals if r.ion == "C8H7O2")
    clause, = (s for s in row.sources if s.kind == "clause" and s.rule_key == "DI-BRING-135")
    receipt = receipt.model_copy(update={"signals": (row.model_copy(update={"sources": (clause,)}),)})
    state = state.model_copy(update={"scaffold_assessment": sc.model_copy(update={"kg_decision_evidence": receipt})})
    state = _compete(state, ["O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12", "O=c1cc(-c2ccccc2)oc2c(O)c(O)c(O)c(O)c12"])
    rows = _score(state)
    channel, = structure_comparison(rows)["conditional_channels"]
    assert channel["graph_matches"] == {"g0": True, "g1": False}
    assert not any(_peaks(r).get("kg_contrast", {}).get("support") for r in rows)
    assert [r["overall_score"] for r in rows] == [r["overall_score"] for r in _score(state, False)]
