"""Small constructed graphs, independent of the held-out spectra."""
from types import SimpleNamespace as NS

import pytest

from macfin.orchestration import structure_contrast as contrast
from macfin.orchestration.candidate_ranking import structure_comparison
from macfin.orchestration.scoring import load_scoring_config


def test_cut_uses_original_hydrogens_and_only_declared_charge():
    index = contrast.cut_index("C1CCCCC1", "C6H12")
    assert contrast._witness(index, "C3H7", 1) == dict(bond_indices=[0, 3], hydrogen_transfer=0)
    assert contrast._witness(index, "C3H5", -1)
    assert not contrast._witness(index, "C3H6", 1)
    assert not contrast._witness(index, "C2H5", 1)
    assert contrast.cut_index("C1CCCCC1", "C6H14") is None


@pytest.mark.parametrize("smiles", [
    "CCCC", "CCC.CCC", "[13CH3]CCCCC", "CCCCC[CH2]", "CCCCCC[O-]", "CCCCCCS",
    "C" * 65, "C1" + "C" * 33 + "1",
])
def test_unsupported_molecule_abstains(smiles):
    from rdkit import Chem
    from rdkit.Chem.rdMolDescriptors import CalcMolFormula
    assert contrast.cut_index(smiles, CalcMolFormula(Chem.MolFromSmiles(smiles))) is None


def signal(pid, ion, loss, **changes):
    return NS(**dict(dict(fragment_ion_formula=ion, fragment_charge=1, loss_formula=loss,
                         fragment_candidate_id="f" + pid, loss_candidate_id="l" + pid,
                         observation_id="o" + pid, source_kind="precursor", evidence_refs=["e" + pid]),
                     **changes))


def test_partition_concordance_deduplicates_pairs_and_abstains_on_conflicts():
    def row(pid, ion, loss, first=True):
        return pid, 1., signal(pid, ion, loss), {"a": first, "b": not first}
    a = row("1", "C2H6O", "C5H11")
    b = row("2", "C5H12", "C2H5O")
    c = row("3", "C2H4O", "C5H13")
    d = row("4", "C3H8", "C4H9O")
    e = row("5", "C3H8O", "C4H9", False)
    f = row("6", "C4H10O", "C3H7", False)
    select = contrast._select_differences
    assert select([a, b, c], set()) == ([], "unresolved")
    assert select([a, b, c, d, e], set()) == ([a, d], "concordant_partitions")
    assert select([a, d, e, f], set()) == ([], "unresolved")
    assert select([a, d, e], {"5"}) == ([e], "audited_strong")


@pytest.fixture
def competition(monkeypatch):
    card = NS(formula_candidates=[NS(candidate_id="f", formula="C7H16O", mass_conflict=False,
                                     window="standard", precursor_hypothesis_id="h")],
              precursor_hypotheses=[NS(hypothesis_id="h", adduct="[M+H]+", mz=117.)],
              spectrum=NS(declared_adduct="[M+H]+", peaks=[
                  NS(peak_id=pid, mz=mz, relative_intensity_pct=value)
                  for pid, mz, value in [("p", 46., 30), ("q", 58., 70), ("m", 117., 100)]
              ]))
    state = NS(scaffold_assessment=True, facts_result=NS(fact_card=card),
               structure_candidates=NS(candidates=[NS(candidate_id="a", smiles="CCCCCCCO"),
                                                    NS(candidate_id="b", smiles="CCCOCCCC")]))
    ledger = {"p": ("p", signal("p", "C2H6O", "C5H11")),
              "q": ("q", signal("q", "C4H10", "C3H7O"))}
    monkeypatch.setattr(contrast, "modification_loss_index", lambda *_: {"f": ledger})
    rows = [dict(candidate_id=cid, overall_score=42., dimensions=dict(peak_explainability=dict(
        evaluation_basis="strong_products", scored_composition_peak_ids=["p", "q"],
        scored_rule_peak_ids=[], scored_expanded_rule_peak_ids=[]))) for cid in ("a", "b")]
    args = (state, rows, {"a": "f", "b": "f"}, load_scoring_config())
    return args, card, ledger


def test_audited_product_is_order_independent_and_reported(competition):
    args, _, ledger = competition
    ledger["duplicate"] = ("duplicate", signal("duplicate", "C2H6O", "C5H11"))
    result = contrast.compare_tied_graphs(*args)
    assert result["a"]["additional_peak_points"] == 9
    assert result["a"]["support"][0]["bond_indices"] == [4]
    assert result["a"]["compared_peak_ids"] == ["p"]
    assert result["b"]["support"] == []
    rows = args[1]
    rows.reverse()
    assert contrast.compare_tied_graphs(*args) == result
    for row in rows:
        details = result[row["candidate_id"]]
        row["dimensions"]["peak_explainability"]["graph_contrast"] = details
        row["overall_score"] += details["additional_peak_points"] * .2
    summary = structure_comparison(rows)
    assert summary["graph_compatible_peaks"] == {"a": ["p"], "b": []}
    assert summary["position_evidence_status"] == "unverified"
    assert summary["top_candidate_ids"] == ["a"]


@pytest.mark.parametrize("reason", [
    "different_score", "different_branch", "conflict", "wide_window", "adduct", "missing_candidate",
    "unsupported_graph", "ruled", "untraced", "ambiguous", "indirect", "weak_only", "one_secondary",
])
def test_no_extra_credit_without_safe_comparison(competition, reason):
    args, card, ledger = competition
    state, rows, branches, _ = args
    peaks = rows[0]["dimensions"]["peak_explainability"]
    if reason == "different_score":
        rows[0]["overall_score"] += .01
    elif reason == "different_branch":
        branches["b"] = "other"
    elif reason == "conflict":
        card.formula_candidates[0].mass_conflict = True
    elif reason == "wide_window":
        card.formula_candidates[0].window = "expanded"
    elif reason == "adduct":
        card.spectrum.declared_adduct = "[M+Na]+"
    elif reason == "missing_candidate":
        state.structure_candidates.candidates.pop()
    elif reason == "unsupported_graph":
        state.structure_candidates.candidates[1].smiles = "CCCCC"
    elif reason == "ruled":
        peaks["scored_expanded_rule_peak_ids"] = ["p"]
    elif reason == "untraced":
        ledger["p"][1].evidence_refs.clear()
    elif reason == "ambiguous":
        ledger["other"] = ledger["p"]
    elif reason == "indirect":
        ledger["p"][1].source_kind = "fragment"
    elif reason == "weak_only":
        peaks["evaluation_basis"] = "weak_products_fallback"
    elif reason == "one_secondary":
        peaks["scored_composition_peak_ids"] = ["q"]
    assert not contrast.compare_tied_graphs(*args)


def test_two_secondary_partitions_share_one_weak_uplift(competition):
    args, card, ledger = competition
    state, rows, _, _ = args
    state.structure_candidates.candidates[1].smiles = "CC(C)(C)C(O)(C)C"
    card.spectrum.peaks[0].relative_intensity_pct = 2
    card.spectrum.peaks.append(NS(peak_id="r", mz=44., relative_intensity_pct=1))
    ledger["r"] = ("r", signal("r", "C3H8", "C4H9O"))
    for row in rows:
        row["dimensions"]["peak_explainability"]["scored_composition_peak_ids"] = ["q"]
    result = contrast.compare_tied_graphs(*args)
    assert result["a"]["basis"] == "concordant_partitions"
    assert result["a"]["compared_peak_ids"] == ["p", "r"]
    assert result["a"]["additional_peak_points"] == round(100 * .3 * .4 * 3 / 73, 4)
    assert result["b"]["additional_peak_points"] == 0


def test_each_formula_votes_once_for_the_most_intense_peak():
    indices = {"a": contrast.cut_index("CCCCCCCO", "C7H16O"),
               "b": contrast.cut_index("CCCOCCCC", "C7H16O")}
    ions = [(p, i, signal(p, "C2H6O", "C5H11")) for p, i in [("a", 1), ("c", 5), ("b", 5)]]
    assert [r[0] for r in contrast._differences(indices, ions)] == ["b"]
