"""Protect the PMF screening table's scope, source and competing rows."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from macfin.orchestration.kg.pmf_screening import with_pmf_screening_projection


SOURCE = "skills/flavonoid-pmf-msms/rules/screening-table.md"


def _inputs(neutral_formula, observed_mz, *, adduct="[M+H]+"):
    source_path = Path(__file__).resolve().parents[2] / SOURCE
    rule = dict(source=SOURCE, evidence_id="rule-screening", excerpt=source_path.read_text(encoding="utf-8").rstrip())
    unrelated_rule = dict(source="skills/other/rules/example.md", evidence_id="rule-other", excerpt="unchanged")
    rules = [unrelated_rule, rule]
    plan = dict(packet=dict(rules=rules), required_records=dict(rules=rules), full_review_reasons=[])
    formula = dict(candidate_id="f1", precursor_hypothesis_id="h1", formula=neutral_formula,
                   theoretical_precursor_mz=observed_mz, mass_conflict=False)
    hypothesis = SimpleNamespace(hypothesis_id="h1", adduct=adduct, mass_convention="ion_mz", mz=Decimal(observed_mz))
    return plan, SimpleNamespace(precursor_hypotheses=[hypothesis]), [formula]


def test_pmf_table_keeps_context_example_rows_and_full_fallback():
    plan, card, formulas = _inputs("C17H14O5", "299.0914")
    result = with_pmf_screening_projection(plan, card, formulas)

    audit = result["pmf_screening_projection"]
    assert audit["status"] == "selected"
    assert audit["source_row_count"] == 21
    assert audit["retained_row_lines"] == [34, 35, 36]
    assert audit["example_row_lines"] == [35, 36]
    assert audit["branches"][0]["exact_formula_row_lines"] == [34]
    assert result["required_records"] == plan["required_records"]
    assert result["packet"]["rules"][0] == plan["packet"]["rules"][0]

    rule, selected = plan["packet"]["rules"][1], result["packet"]["rules"][1]
    assert selected["source"] == rule["source"] and selected["evidence_id"] == rule["evidence_id"]
    original_lines = rule["excerpt"].splitlines()
    selected_lines = selected["excerpt"].splitlines()
    displayed_rows = [line for line in selected_lines if line.startswith("|")]
    assert displayed_rows == [*original_lines[30:32], *(original_lines[index - 1] for index in (34, 35, 36))]
    assert selected_lines[:30] == original_lines[:30]
    assert selected_lines[-len(original_lines[53:]):] == original_lines[53:]


def test_pmf_table_keeps_both_competing_rows_for_matched_nominal_mass():
    plan, card, formulas = _inputs("C17H14O7", "331.0812")
    audit = with_pmf_screening_projection(plan, card, formulas)["pmf_screening_projection"]

    assert audit["branches"][0]["exact_formula_row_lines"] == [39]
    assert audit["branches"][0]["nominal_row_lines"] == [37, 39]
    assert [(r["line"], r["neutral_formula"]) for r in audit["verified_rows"]] == [(39, "C17H14O7")]
    assert audit["retained_row_lines"] == [35, 36, 37, 39]


def test_pmf_table_preserves_existing_excerpt_on_miss_or_source_mismatch():
    plan, card, formulas = _inputs("C17H14O3", "267.1016")
    miss = with_pmf_screening_projection(plan, card, formulas)
    assert miss["pmf_screening_projection"]["status"] == "no_reference_match"
    assert miss["packet"] == plan["packet"]

    plan["packet"]["rules"][1]["excerpt"] += "\nchanged text"
    mismatch = with_pmf_screening_projection(plan, card, formulas)
    assert mismatch["pmf_screening_projection"]["status"] == "source_unverified"
    assert mismatch["packet"] == plan["packet"]


def test_pmf_table_preserves_existing_excerpt_on_incompatible_precursor_or_full_review():
    plan, card, formulas = _inputs("C17H14O5", "299.0914", adduct="[M-H]-")
    incompatible = with_pmf_screening_projection(plan, card, formulas)
    assert incompatible["pmf_screening_projection"]["status"] == "precursor_unverified"
    assert incompatible["packet"] == plan["packet"]

    plan["full_review_reasons"].append("existing_fallback")
    fallback = with_pmf_screening_projection(plan, card, formulas)
    assert fallback["pmf_screening_projection"]["status"] == "full_review"
    assert fallback["packet"] == plan["packet"]
