"""Small offline regression set. Mock LLM; real graph, chemistry and RDKit."""
import json

import httpx
import pytest

from macfin.orchestration.spectrum.calculations import ToolRunner, validate_structure
from macfin.orchestration.spectrum.formula_review import review_proposals, supplement_formulas
from macfin.orchestration.spectrum.input_parser import parse_spectrum
from macfin.orchestration.core.routing import usable_scaffold
from macfin.orchestration.core.schemas import CheckResult, ScaffoldCandidate, Stage
from macfin.orchestration.assembly.structure_assembly import structure_assembly_plan, assemble_structure
from macfin.orchestration.core.state import WorkflowState
from test_real_integration import ModelTransport, service, spectrum
from test_scaffold_definition_recovery import rewrite


def test_numbered_core_edits_construct_both_pmf_compositions_and_reject_invalid_edits():
    for methoxy, hydroxyl, target in [(5, 0, "C20H20O7"), (3, 2, "C18H16O7")]:
        mods = [dict(name="methoxy", count=methoxy)] + ([dict(name="hydroxy", count=hydroxyl)] if hydroxyl else [])
        plan = structure_assembly_plan("flavone", None, "C15H10O2", mods)
        sites = {s["position"]: s["atom_index"] for s in plan["sites"]}
        groups = {"methoxy": ["4'", "5", "6", "7", "8"] if methoxy == 5 else ["3'", "4'", "6"],
                  "hydroxy": ["5", "7"] if hydroxyl else []}
        edits = [dict(atom_index=sites[p], modification_name=name) for name, positions in groups.items() for p in positions]
        args = dict(core_subtype="flavone", core_smiles=None, core_formula="C15H10O2", modifications=mods, plan_id=plan["plan_id"])
        result = assemble_structure(**args, site_edits=edits)
        checked = validate_structure(result["smiles"], target, core_subtype="flavone", core_formula="C15H10O2", modifications=mods)
        assert checked["smiles_valid"] and checked["formula_match"] and checked["core_match"] == "pass"
        assert checked["structure_features"]["consistency_status"] == "pass"
        bad = [dict(e) for e in edits]; bad[1]["atom_index"] = bad[0]["atom_index"]
        assert assemble_structure(**args, site_edits=bad)["status"] == "rejected"
        assert assemble_structure(**{**args, "plan_id": "another-parent"}, site_edits=edits)["status"] == "rejected"
    unsupported = structure_assembly_plan("flavone", None, "C15H10O2", [dict(name="hexosyl", count=1)])
    assert unsupported["status"] == "unavailable"


def test_s5_service_accepts_site_selection_without_model_written_smiles(tmp_path):
    def change(title, payload, answer):
        if title != "StructureChoice": return
        plan = payload["structure_assembly_plans"][0]
        assert plan["status"] == "available"
        answer["candidates"][0].pop("smiles")
        answer["candidates"][0].update(assembly_plan_id=plan["plan_id"], site_edits=[
            dict(atom_index=s["atom_index"], modification_name="hydroxy") for s in plan["sites"][:2]])
    run = service(tmp_path, rewrite(ModelTransport(), change))
    run.run(spectrum(), run_id="site-edits")
    selected = run.latest.validation_report.selected_structure_ids
    assert len(selected) == 2 and selected[0] == "str1"
    candidate = run.latest.structure_candidates.candidates[0]
    assert candidate.generation_source == "model-site-selection+RDKit-assembly"
    alternative = run.latest.structure_candidates.candidates[1]
    assert alternative.smiles != candidate.smiles and alternative.computed_formula == candidate.computed_formula
    assert alternative.generation_source == "program-registered-substituents"
    assert candidate.assembly_role == "model" and alternative.assembly_role == "exploratory"
    assert len(alternative.evidence_refs) >= 3
    assert any(c["tool"] == "assemble_structure" for c in run.runner.records)
    assert next(s.attempts for s in run.latest.stages if s.stage_id == Stage.ASSEMBLY) == 1


def test_unknown_template_does_not_waive_explicit_core_contradiction():
    candidate = ScaffoldCandidate(candidate_id="sc", formula_candidate_id="f", family_id="flavonoid", subtype="flavone",
        applicability="needs_review", tool_verdict="not_run", evidence_refs=("call-1",), evaluation_checks=(
            CheckResult(check_id="sc:template_applicability", target_id="sc", status="unknown", reason="coverage missing", evidence_refs=("call-1",)),
            CheckResult(check_id="sc:generic_core_definition", target_id="sc", status="fail", reason="C15 exceeds C11", evidence_refs=("call-1",))))
    assert not usable_scaffold(candidate, ())
    missing = candidate.model_copy(update={"evaluation_checks": candidate.evaluation_checks[:1]})
    assert usable_scaffold(missing, ())  # Missing coverage alone is still reviewable.


@pytest.mark.parametrize("upstream_proposal", [True, False])
def test_formula_review_runs_s2_again_preserves_mass_failure_and_rebuilds_downstream(tmp_path, upstream_proposal):
    source = parse_spectrum(">compound synthetic-review\n>parentmass 344.082724\n>ionization [M+H]+\n>ms2peaks\n"
        "168.0060 .203\n169.0140 .351\n269.0450 .062\n315.0510 .078\n329.0670 .097\n330.0740 1\n", spectrum_id="synthetic-review")
    calls = []
    selection_failed_once = False
    def remote(request):
        nonlocal selection_failed_once
        body = json.loads(request.content)
        payload = json.loads(body["messages"][1]["content"])
        title = json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        calls.append(title)
        formulas = payload.get("formula_candidates", [])
        extra = next((f for f in formulas if f.get("origin") == "fragment_hypothesis"), None)
        if title == "FormulaReviewChoice":
            assert payload["task"] == "formula_review"
            reasons=[proposal["reason"] for proposal in payload["upstream_formula_proposals"]]
            assert any(reason.startswith("synthetic fixture:") for reason in reasons) is upstream_proposal
            assert len(json.dumps(payload,ensure_ascii=False)) < 26000
            assert any("C18H16O7" in r["excerpt"] for r in payload["rules"])
            hypothesis=next(h for h in payload["precursor_hypotheses"] if h["mass_convention"] == "neutral_mass")
            answer=dict(reason="合成测试：按碎片与规则提出额外组成，待程序计算",formula_proposals=[dict(
                formula="C18H16O7", precursor_hypothesis_id=hypothesis["hypothesis_id"], reason="合成测试，仅验证复核链路",
                support_peak_ids=["p0004","p0006"],evidence_refs=payload["trigger"]["evidence_refs"][:1],
                rule_refs=[payload["rules"][0]["evidence_id"]])])
        elif title == "FormulaChoice":
            if extra and not upstream_proposal and not selection_failed_once:
                selection_failed_once = True
                return httpx.Response(429,json={"error":{"message":"synthetic temporary selection failure"}})
            fid = extra["candidate_id"] if extra else payload["eligible_formula_ids"][0]
            answer = dict(active_formula_ids=[fid])
        elif title == "ScaffoldChoice":
            if not extra:
                hypothesis = next(h for h in payload["precursor_interpretation"]["hypotheses"] if h["mass_convention"] == "neutral_mass")
                # Candidate proposals are backed by actual current tool/rule IDs.
                answer = dict(candidates=[], formula_proposals=[dict(formula="C18H16O7", precursor_hypothesis_id=hypothesis["hypothesis_id"],
                    reason="synthetic fixture: test fragment-led review only", support_peak_ids=["p0004", "p0006"],
                    evidence_refs=[formulas[0]["evidence_refs"][0]], rule_refs=[payload["rules"][0]["evidence_id"]])])
                if not upstream_proposal:
                    # Reproduce the real failure shape: only prose, no optional
                    # formula_proposals field. Program evidence must trigger S2.
                    answer=dict(candidates=[],unresolved=[dict(question="现有母式无法解释关键峰，需重新评估",
                        missing_evidence=["additional_formula"])])
            else:
                assert extra["mass_conflict"] and float(extra["ppm_abs"]) > 5
                answer = dict(candidates=[dict(candidate_id="sc", formula_candidate_id=extra["candidate_id"], family_id="flavonoid",
                    subtype="flavone", evidence_refs=extra["evidence_refs"])])
        elif title == "ModificationChoice":
            relations = payload["fragment_relationships"]["formula_loss_candidates"]
            row = next(r for r in relations if r["from_fragment_id"] is not None and r["assignment_fields"]["peak_id"] == "p0004")
            option = next(o for o in payload["scaffolds"][0]["composition_options"]
                if {m["name"]: m["count"] for m in o["modifications"]} == {"methoxy": 3, "hydroxy": 2})
            answer = dict(candidates=[dict(candidate_id="mod", scaffold_candidate_id="sc", composition_option_id=option["option_id"],
                core_formula="C15H10O2", modifications=option["modifications"], evidence_refs=extra["evidence_refs"],
                peak_assignments=[dict(**row["assignment_fields"], channel="synthetic composition relation")])])
        elif title == "StructureChoice":
            plan = payload["structure_assembly_plans"][0]
            sites = {s["position"]: s["atom_index"] for s in plan["sites"]}
            answer = dict(candidates=[dict(candidate_id="str", modification_candidate_id="mod", assembly_plan_id=plan["plan_id"],
                site_edits=[dict(atom_index=sites[p], modification_name=name) for name, positions in
                    [("methoxy", ["3'", "4'", "6"]), ("hydroxy", ["5", "7"])] for p in positions])])
        else:
            assert title == "ReportSynthesis"
            ref = payload["input_evidence_id"]
            assert payload["formula_mass_conflicts"]
            answer = dict(headline="合成测试：质量冲突假设，未确证", headline_evidence_refs=[ref],
                sections=[dict(topic=t, statements=[dict(text="合成测试，保留输入质量冲突", evidence_refs=[ref])])
                          for t in ("分子式", "母核", "取代基与位置", "碎片与路径", "结构与风险")],
                candidate_assessments=[dict(**t, confidence_level="weak", model_self_rating_pct=30,
                    supports=[dict(text="合成测试", evidence_refs=[ref])], uncertainty="未确证") for t in payload["report_targets"]])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})
    run = service(tmp_path, remote)
    report = run.run(source, run_id="formula-review")
    state = run.latest
    assert state.formula_review_count == 1 and state.backtrack_count == 0
    assert state.spectrum == source and state.facts_result.fact_card.spectrum == source
    assert len(state.validation_report.selected_structure_ids) == 2
    assert state.validation_report.selected_structure_ids[0] == "str"
    review = calls.index("FormulaReviewChoice")
    assert calls[0] == "FormulaChoice"
    assert all(call == "ScaffoldChoice" for call in calls[1:review]) and review > 1
    assert calls.count("FormulaReviewChoice") == 1
    assert calls[review+1:] == ["FormulaChoice"] * (1 if upstream_proposal else 2) + [
        "ScaffoldChoice", "ModificationChoice", "StructureChoice", "ReportSynthesis"]
    assert state.formula_review_trigger is not None
    assert "C18H16O7" in report and "前体质量冲突" in report
    audit=(tmp_path/"audit_report.md").read_text(encoding="utf-8")
    assert "质量冲突候选 C18H16O7" in audit and "未通过5 ppm" in audit
    assert any(c.check_id.endswith(":precursor_ppm") and c.status == "fail" and c.target_id.startswith("review") for c in state.formula_assessment.checks)
    checks = [r for r in run.runner.records if r["tool"] == "calc_ppm" and r["arguments"]["formula"] == "C18H16O7"]
    h = next(h for h in state.facts_result.fact_card.precursor_hypotheses if h.mass_convention == "neutral_mass")
    assert checks and all(r["arguments"]["measured_mz"] == float(h.mz) for r in checks)
    original = next(a.result.fact_card for a in state.attempt_history if a.stage_id == Stage.FACTS)
    assert state.facts_result.fact_card.formula_candidates[:len(original.formula_candidates)] == original.formula_candidates
    exported=json.loads((tmp_path/"fact_card_evidence.json").read_text(encoding="utf-8"))
    summary=json.loads((tmp_path/"fact_card_summary.json").read_text(encoding="utf-8"))
    assert exported==state.facts_result.fact_card.model_dump(mode="json")
    assert any(f["origin"]=="fragment_hypothesis" for f in summary["formula_candidates"])
    assert not review_proposals(state.model_copy(update={"current_stage": Stage.SCAFFOLD}), state.scaffold_assessment)
    record = json.loads((tmp_path / "prediction_record.json").read_text(encoding="utf-8"))
    assert record["primary_candidate"]["mass_validation_status"] == "conflict_hypothesis_only"
    assert record["primary_candidate"]["score_dimensions"]["formula_accuracy"]["score"] == 0

    # No extra LLM calls: check the same trigger with unsupported IDs, no rule,
    # a duplicate formula, and exhausted review budget.
    old_facts = next(a.result for a in state.attempt_history if a.stage_id == Stage.FACTS)
    first_s2 = next(a.result for a in state.attempt_history if a.stage_id == Stage.FORMULA)
    first_s3 = next(a.result for a in state.attempt_history if a.stage_id == Stage.SCAFFOLD)
    all_evidence = {e.evidence_id: e for e in state.facts_result.fact_card.evidence + state.evidence_registry}
    original_ids = {e.evidence_id for e in original.evidence}
    pre = WorkflowState.from_spectrum(run_id=state.run_id, spectrum=source).validated_update(
        facts_result=old_facts, formula_assessment=first_s2, current_stage=Stage.SCAFFOLD,
        evidence_registry=tuple(e for key, e in all_evidence.items() if key not in original_ids))
    proposal = state.formula_review_request[0]
    first_s3=first_s3.model_copy(update={"formula_proposals":(proposal,)})
    assert len(review_proposals(pre, first_s3)) == 1
    for fields in [dict(rule_refs=("rule-does-not-exist",)), dict(support_peak_ids=("p0004", "p9999")),
                   dict(formula=original.formula_candidates[0].formula, precursor_hypothesis_id=original.formula_candidates[0].precursor_hypothesis_id)]:
        bad = first_s3.model_copy(update={"formula_proposals": (proposal.model_copy(update=fields),)})
        assert not review_proposals(pre, bad)
    assert not review_proposals(pre.validated_update(formula_review_count=1), first_s3)
    unsupported = proposal.model_copy(update={"formula": "CH4"})
    pending = pre.validated_update(current_stage=Stage.FORMULA, formula_review_count=1, formula_review_request=(unsupported,))
    runner = ToolRunner(); runner.begin_attempt("support-reject:S2:1")
    assert supplement_formulas(pending, runner) == old_facts
