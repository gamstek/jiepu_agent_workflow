"""Paired offline discrimination fixtures. The reference graph enters only evaluate_ties."""
from pathlib import Path

import pytest

from macfin.evaluation.prediction_metrics import evaluate_ties, load_predictions
from macfin.orchestration.assembly.assembly_scope import PROGRAM_SOURCE
from macfin.orchestration.spectrum.calculations import validate_structure
from macfin.orchestration.scoring.candidate_ranking import assign_tiers, structure_comparison, tie_diagnostics
from macfin.orchestration.reporting.prediction_records import build_prediction_record, save_prediction_record
from macfin.orchestration.core.real_nodes import RealNodes
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.core.routing import usable_structure
from macfin.orchestration.core.schemas import Evidence, StructureCandidates, ValidationReport
from macfin.orchestration.scoring.scoring import CONFIG_PATH, load_scoring_config, score_candidates
from macfin.orchestration.core.service import render_report
from test_modification_counts import run_to_s4
from test_real_integration import SETTINGS


TRI_FLAVONE = "O=c1cc(-c2ccc(O)cc2)oc2cc(O)cc(O)c12"
TRI_ISO = "O=c1c(-c2ccc(O)cc2)coc2cc(O)cc(O)c12"
OMETHYL = "O=c1cc(-c2ccc(OC)cc2)oc2ccccc12"
CMETHYL = "O=c1cc(-c2ccc(O)cc2)oc2cc(C)ccc12"
AA = "O=c1cc(-c2ccccc2)oc2cc(O)cc(O)c12"
AB = "O=c1cc(-c2ccc(O)cc2)oc2cc(O)ccc12"
AB_OTHER = "O=c1cc(-c2cc(O)ccc2)oc2cc(O)ccc12"


class ValidationRunner:
    """Give real RDKit checks a distinct test namespace alongside S1-S4."""
    def __init__(self):
        self.evidence = []

    def call(self, tool, **kwargs):
        assert tool == "validate_structure"
        result = validate_structure(**kwargs)
        evidence = Evidence(evidence_id=f"validation-{len(self.evidence)}", kind="tool",
                            description=tool, reference="offline/" + kwargs["smiles"])
        self.evidence.append(evidence)
        return result, evidence


def assemble(state, formula, proposals):
    runner = ValidationRunner()
    nodes = RealNodes(None, runner)
    structures = []
    for i, (index, smiles, role) in enumerate(proposals):
        mod = state.modification_assessment.candidates[index]
        parent = next(sc for sc in state.scaffold_assessment.candidates if sc.candidate_id == mod.scaffold_candidate_id)
        inputs = dict(core_subtype=parent.subtype, core_smiles=parent.core_smiles, core_formula=parent.core_formula,
                      modifications=[m.model_dump() for m in mod.modifications])
        candidate, _ = nodes._validate_assembly_candidate(f"s{i}", mod.candidate_id, smiles, inputs, formula,
                                                           "model" if role == "model" else PROGRAM_SOURCE)
        assert usable_structure(candidate)
        structures.append(candidate.model_copy(update={"assembly_role": role}))
    return state.validated_update(evidence_registry=state.evidence_registry + tuple(runner.evidence),
        structure_candidates=StructureCandidates(attempt_id="assembly", status="partial", candidates=structures),
        validation_report=ValidationReport(attempt_id="report", status="partial", decision="candidate_set",
            selected_structure_ids=[c.candidate_id for c in structures], exit_reason="offline"))


def metrics(record, reference, *, evidence=False):
    return evaluate_ties([record], {record["spectrum_id"]: {"smiles": reference}}, evidence_pool=evidence)


@pytest.fixture
def rings(tmp_path, monkeypatch):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O4", ("C8H6", "CO"))
    receipt = state.scaffold_assessment.kg_decision_evidence
    assert receipt and any(src.rule_key == "DI-1" for sig in receipt.signals for src in sig.sources)
    return state


@pytest.mark.parametrize("formula,losses,cores,proposals,kind,diagnosis", [
    ("C15H10O5", ("CO", "C2O2", "H2O"), ("flavone", "isoflavone"),
     [(0, TRI_FLAVONE, "model"), (1, TRI_ISO, "model")], "aligned_relative", "cross_scaffold"),
    ("C16H12O3", ("CH3", "CH4O", "CO"), ("flavone",),
     [(1, CMETHYL, "model"), (0, OMETHYL, "model")], "methyl_pair", "cross_count"),
])
def test_branch_contests(tmp_path, monkeypatch, formula, losses, cores, proposals, kind, diagnosis):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, formula, losses, subtypes=cores)
    state = assemble(state, formula, proposals)
    off = dict(load_scoring_config(), branch_contrast=False, graph_contrast=False)
    before = build_prediction_record(state, off)
    after = build_prediction_record(state)
    assert before["evidence_tie_diagnostics"]["pair_counts"] == {diagnosis: 1}
    assert after["evidence_top_candidate_ids"] == after["tied_top_candidate_ids"] == ["s1"]
    assert after["candidate_count"] == 2
    best = after["primary_candidate"]
    dim = best["score_dimensions"]
    peak, chemical = dim["peak_explainability"], dim["chemical_evidence"]
    item, = peak["branch_support"]
    assert item["kind"] == kind
    trusted = {e.evidence_id for e in state.facts_result.fact_card.evidence + state.evidence_registry}
    assert item["evidence_refs"] and set(item["evidence_refs"]) <= trusted
    assert set(chemical["allocated_peak_ids"]).isdisjoint(peak["peak_credits"])
    assert item["peak_id"] in peak["reserved_peak_ids"]
    # Branch-reserved peak is never double-counted by graph_contrast or kg_contrast.
    for extra_key in ("graph_contrast", "kg_contrast"):
        assert all(s["peak_id"] != item["peak_id"] for s in peak.get(extra_key, {}).get("support", ()))
    if kind == "aligned_relative":
        assert chemical["point_factors"]["diagnostic_channels"] > 0
    assert best["position_evidence_status"] == "unverified"
    assert structure_comparison(score_candidates(state))["top_candidate_ids"] == ["s1"]
    assert metrics(before, proposals[1][1], evidence=True)["expected_random_tie_hit_rate"] == .5
    assert metrics(after, proposals[1][1])["expected_random_tie_hit_rate"] == 1
    assert metrics(after, proposals[1][1])["unique_top1_wrong_rate"] == 0
    # No stale program support when the discriminating observation disappears.
    sc = state.scaffold_assessment
    for signal in (item, item.get("corroboration", item)):
        stripped = sc.model_copy(update={"program_composition_evidence": tuple(
            g for g in sc.program_composition_evidence if g.peak_id != signal["peak_id"])})
        weakened = state.validated_update(scaffold_assessment=stripped)
        assert all(not r["dimensions"]["peak_explainability"]["branch_support"] for r in score_candidates(weakened))


def test_cross_ring_di1_promotes_exploratory_candidate_without_double_counting(rings):
    state = assemble(rings, "C15H10O4", [(0, AB, "model"), (0, AA, "exploratory")])
    off = dict(load_scoring_config(), branch_contrast=False, graph_contrast=False, kg_contrast=False)
    before = build_prediction_record(state, off)
    after = build_prediction_record(state)
    assert before["evidence_tie_diagnostics"]["pair_counts"] == {"cross_ring": 1}
    assert after["evidence_top_candidate_ids"] == after["tied_top_candidate_ids"] == ["s1"]
    best = after["primary_candidate"]
    assert best["ranking_tier"] == "promoted"
    assert best["position_evidence_status"] == "unverified"
    peak = best["score_dimensions"]["peak_explainability"]
    di1_pid = next(sig.peak_id for sig in rings.scaffold_assessment.kg_decision_evidence.signals
                   if any(src.rule_key == "DI-1" for src in sig.sources))
    # DI-1 peak is credited at most once across branch_support, graph_contrast, and kg_contrast.
    credited = ([s["peak_id"] for s in peak.get("branch_support", ())]
                + [s["peak_id"] for s in peak.get("graph_contrast", {}).get("support", ())]
                + [s["peak_id"] for s in peak.get("kg_contrast", {}).get("support", ())])
    assert credited.count(di1_pid) == 1
    assert metrics(before, AA, evidence=True)["expected_random_tie_hit_rate"] == .5
    assert metrics(after, AA)["expected_random_tie_hit_rate"] == 1
    assert metrics(after, AA)["unique_top1_wrong_rate"] == 0


def test_same_ring_ties_and_diversity_only_affects_registration(rings, tmp_path):
    for roles in (("model", "model"), ("model", "exploratory"), ("coverage", "exploratory")):
        state = assemble(rings, "C15H10O4", [(0, AB, roles[0]), (0, AB_OTHER, roles[1])])
        record = build_prediction_record(state)
        comparison = structure_comparison(score_candidates(state))
        assert comparison["evidence_top_candidate_ids"] == record["evidence_top_candidate_ids"] == ["s0", "s1"]
        main = ["s0"] if roles[1] == "exploratory" else ["s0", "s1"]
        assert comparison["top_candidate_ids"] == record["tied_top_candidate_ids"] == main
        assert record["evidence_tie_diagnostics"]["pair_counts"] == {"same_ring_position": 1}
        assert metrics(record, AB, evidence=True)["expected_random_tie_hit_rate"] == .5
        assert metrics(record, AB)["expected_random_tie_hit_rate"] == 1 / len(main)
        text = render_report(state)
        assert "2 个结构并列最高分" in text and "本次用于Top-1记录的唯一首选" not in text
        assert all(c["position_evidence_status"] == "unverified" for c in record["ranked_candidates"])
    save_prediction_record(record, tmp_path / "run", tmp_path)
    exported, _, _ = load_predictions(tmp_path / "predictions.csv")
    assert metrics(exported[0], AB_OTHER, evidence=True) == metrics(record, AB_OTHER, evidence=True)
    assert metrics(exported[0], AB_OTHER)["unique_top1_wrong_rate"] == 1


def test_mixed_set_classification_abstention_and_old_csv(rings):
    state = assemble(rings, "C15H10O4", [(0, AB, "model"), (0, AB_OTHER, "model")])
    record = build_prediction_record(state)
    a, b = record["ranked_candidates"]
    assert tie_diagnostics([a, b, dict(b, mother_core="isoflavone")])["pair_counts"] == {
        "same_ring_position": 1, "cross_scaffold": 2}
    labels = {record["spectrum_id"]: {"smiles": AB}}
    result = evaluate_ties([record, dict(prediction_status="no_valid_structure")], labels)
    assert result["tie_case_rate"] == result["intra_scaffold_isomer_tie_rate"] == .5
    assert result["tie_case_rate_given_output"] == 1 and result["mean_top_tie_size"] == 1
    assert result["expected_random_tie_hit_rate"] == .25
    unknown = metrics(dict(record, ranked_candidates=None), AB)
    assert unknown["status"] == "incomplete" and unknown["unique_top1_correct_rate"] is None
    with pytest.raises(ValueError):
        metrics(dict(record, tied_top_candidate_ids=["s1", "s1"]), AB)


def test_configuration_in_recovery_digest(monkeypatch):
    old = fingerprint(SETTINGS, "synthetic")[0]
    original = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: original(p).replace(b'"graph_min_margin": 0.25',
        b'"graph_min_margin": 0.5') if p == CONFIG_PATH else original(p))
    assert fingerprint(SETTINGS, "synthetic")[0] != old


def test_explorer_beating_its_branch_retains_equal_evidence_against_other_scaffolds():
    rows = [dict(candidate_id=cid, assembly_role=role, overall_score=value) for cid, role, value in (
        ("a", "model", 33), ("b", "coverage", 34), ("c", "exploratory", 34), ("d", "exploratory", 34))]
    assign_tiers(rows, {"a": "one", "c": "one", "b": "two", "d": "two"})
    comparison = structure_comparison(rows)
    assert comparison["top_candidate_ids"] == ["b", "c"]
    assert comparison["evidence_top_candidate_ids"] == ["b", "c", "d"]
    assert [r["ranking_tier"] for r in rows] == ["primary", "primary", "promoted", "exploratory"]


def test_continuous_ch3_alone_and_neutral_table_do_not_confirm_ome_in_branch_contrast(tmp_path, monkeypatch):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C18H16O6", ("CH3", "C2H6", "H2O", "CO"))
    preference, = state.modification_assessment.count_preferences
    assert len(preference.loss_ids) == 3
    from macfin.orchestration.assembly.structure_assembly import program_assembly
    proposals = [(i, program_assembly(m.core_smiles, [g.model_dump() for g in m.modifications])["smiles"], "model")
                 for i, m in enumerate(state.modification_assessment.candidates)]
    state = assemble(state, "C18H16O6", proposals)
    for row in score_candidates(state):
        assert not row["dimensions"]["peak_explainability"]["branch_support"]


@pytest.mark.parametrize("bad", [dict(graph_min_margin=-1), dict(graph_min_margin=True),
                                  dict(graph_min_margin=float("inf")), dict(branch_contrast=1),
                                  dict(kg_contrast=1)])
def test_invalid_contrast_settings(tmp_path, bad):
    import json
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(dict(load_scoring_config(), **bad)), encoding="utf-8")
    with pytest.raises(ValueError):
        load_scoring_config(path)
