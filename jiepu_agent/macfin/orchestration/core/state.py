"""Validated workflow snapshots and immutable execution history."""
import hashlib
import json
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal, Self, get_args, get_origin

from pydantic import Field, model_validator

from .schemas import (
    AnyStageResult, Contract, Evidence, FactsResult, FormulaAssessment, ModificationAssessment,
    ScaffoldAssessment, SpectrumInput, Stage, StructureCandidates, Text,
    ValidationReport, WorkflowError, RetrievalResult, FormulaProposal, FormulaReviewTrigger,
)


def _can_hold_reference(annotation):
    """Skip only statically scalar fields. Unknown layouts retain the full walk."""
    origin = get_origin(annotation)
    if origin is Literal:
        return False
    if origin is Annotated:
        return _can_hold_reference(get_args(annotation)[0])
    if origin is tuple:
        args = get_args(annotation)
        return not args or any(_can_hold_reference(t) for t in args if t is not Ellipsis)
    return not (isinstance(annotation, type) and
                issubclass(annotation, (str, int, float, bytes, Decimal, datetime, type(None))))


@lru_cache(maxsize=256)
def _evidence_layout(cls):
    # Store field names only. Every state still checks every actual reference
    # against the IDs of this run, including after a checkpoint is restored.
    fields = cls.model_fields
    return ("evidence_refs" in fields, "headline_evidence_refs" in fields, "rule_refs" in fields,
            tuple(name for name, field in fields.items() if _can_hold_reference(field.annotation)))


def spectrum_input_hash(spectrum: SpectrumInput) -> str:
    payload = json.dumps(spectrum.model_dump(mode="json"), ensure_ascii=False,
                         sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class WorkflowPolicy(Contract):
    policy_version: Literal["0.1"] = "0.1"
    mode: Literal["flow_observation", "assisted", "blind"] = "flow_observation"
    max_retries_per_stage: Annotated[int, Field(ge=0, le=2)] = 2
    max_backtracks: Annotated[int, Field(ge=0, le=1)] = 1
    max_formula_reviews: Annotated[int, Field(ge=0, le=1)] = 1
    memory_read: bool = False
    memory_write: bool = False
    external_library_access: bool = False


class Capability(Contract):
    name: Text
    status: Literal["available", "unavailable", "unchecked"] = "unchecked"
    reason: str = ""


class ComponentVersion(Contract):
    name: Text
    version: Text


class StageRuntime(Contract):
    stage_id: Stage
    status: Literal["not_run", "running", "completed", "partial", "failed", "interrupted"] = "not_run"
    attempts: Annotated[int, Field(ge=0)] = 0


class AttemptRecord(Contract):
    formula_review_round: Annotated[int, Field(ge=0, le=1)] = 0
    stage_id: Stage
    attempt_id: Text
    attempt_number: Annotated[int, Field(ge=1)]
    started_at: datetime
    finished_at: datetime
    input_attempt_ids: tuple[Text, ...] = ()
    outcome: Literal["completed", "partial", "failed", "invalid_output"]
    result: AnyStageResult | None = None
    added_evidence: tuple[Evidence, ...] = ()
    errors: tuple[WorkflowError, ...] = ()
    raw_output_json: str | None = None


class WorkflowEvent(Contract):
    sequence: Annotated[int, Field(ge=1)]
    timestamp: datetime
    kind: Literal["stage_started", "stage_finished", "retry", "route", "backtrack", "report_fallback", "finished", "interrupted"]
    stage_id: Stage
    attempt_id: Text | None = None
    reason: Text
    retained_candidate_ids: tuple[Text, ...] = ()
    superseded_attempt_ids: tuple[Text, ...] = ()


class WorkflowState(Contract):
    schema_version: Literal["0.1"] = "0.1"
    run_id: Text
    spectrum: SpectrumInput
    input_hash: Text
    code_version: Text = "unrecorded"
    model_profile: Text = "not_configured"
    tool_versions: tuple[ComponentVersion, ...] = ()
    rule_versions: tuple[ComponentVersion, ...] = ()
    policy: WorkflowPolicy = Field(default_factory=WorkflowPolicy)
    capabilities: tuple[Capability, ...] = ()
    evidence_registry: tuple[Evidence, ...] = ()
    current_stage: Stage = Stage.FACTS
    current_attempt_id: Text | None = None
    run_status: Literal["not_started", "running", "finished", "interrupted"] = "not_started"
    stages: tuple[StageRuntime, ...] = Field(
        default_factory=lambda: tuple(StageRuntime(stage_id=s) for s in Stage))
    backtrack_count: Annotated[int, Field(ge=0)] = 0
    formula_review_count: Annotated[int, Field(ge=0, le=1)] = 0
    formula_review_request: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)] = ()
    formula_review_attempt_offsets: tuple[StageRuntime, ...] = ()
    formula_review_trigger: FormulaReviewTrigger | None = None
    excluded_family_ids: tuple[Text, ...] = ()
    allowed_backtrack_family_ids: tuple[Text, ...] = ()
    termination_reason: Text | None = None
    attempt_history: tuple[AttemptRecord, ...] = ()
    events: tuple[WorkflowEvent, ...] = ()
    facts_result: FactsResult | None = None
    formula_assessment: FormulaAssessment | None = None
    retrieval_result: RetrievalResult | None = None
    scaffold_assessment: ScaffoldAssessment | None = None
    modification_assessment: ModificationAssessment | None = None
    structure_candidates: StructureCandidates | None = None
    validation_report: ValidationReport | None = None

    @classmethod
    def from_spectrum(cls, *, run_id: str, spectrum: SpectrumInput, **metadata) -> Self:
        return cls(run_id=run_id, spectrum=spectrum,
                   input_hash=spectrum_input_hash(spectrum), **metadata)

    @model_validator(mode="after")
    def check_links_and_budgets(self) -> Self:
        if self.input_hash != spectrum_input_hash(self.spectrum):
            raise ValueError("input_hash does not match spectrum")
        ids = [r.stage_id for r in self.stages]
        if len(ids) != len(Stage) or set(ids) != set(Stage):
            raise ValueError("stages must contain each stage exactly once")
        if self.formula_review_count > self.policy.max_formula_reviews:
            raise ValueError("formula review budget exceeded")
        if self.formula_review_trigger is not None and self.formula_review_count != 1:
            raise ValueError("formula trigger requires one recorded review cycle")
        if self.formula_review_attempt_offsets:
            offsets = {r.stage_id: r.attempts for r in self.formula_review_attempt_offsets}
            if (not self.formula_review_count or len(offsets) != len(Stage)
                    or len(self.formula_review_attempt_offsets) != len(Stage)
                    or any(offsets.get(r.stage_id, r.attempts+1) > r.attempts for r in self.stages)):
                raise ValueError("invalid formula review attempt offsets")
        revisitable = {Stage.FORMULA, Stage.RETRIEVAL, Stage.SCAFFOLD, Stage.MODIFICATION, Stage.ASSEMBLY}
        if any(r.attempts > (1 + self.policy.max_retries_per_stage) *
               (1 + self.formula_review_count if r.stage_id in revisitable else 1) for r in self.stages):
            raise ValueError("stage attempt budget exceeded")
        if self.backtrack_count > self.policy.max_backtracks:
            raise ValueError("backtrack budget exceeded")
        card = self.facts_result.fact_card if self.facts_result else None
        if card and (card.input_hash != self.input_hash or card.spectrum != self.spectrum):
            raise ValueError("fact card belongs to a different input")
        all_evidence = (card.evidence if card else ()) + self.evidence_registry
        evidence_ids = {e.evidence_id for e in all_evidence}
        if len(evidence_ids) != len(all_evidence):
            raise ValueError("evidence IDs must be unique across the run")
        rule_ids = {e.evidence_id for e in all_evidence if e.kind == "rule"}

        def validate_evidence(value):
            if isinstance(value, Contract):
                has_evidence, has_headline, has_rules, children = _evidence_layout(type(value))
                for ref in value.evidence_refs if has_evidence else ():
                    if ref not in evidence_ids:
                        raise ValueError(f"unknown run evidence ID: {ref}")
                for ref in value.headline_evidence_refs if has_headline else ():
                    if ref not in evidence_ids:raise ValueError(f"unknown report headline evidence ID: {ref}")
                for ref in value.rule_refs if has_rules else ():
                    if ref not in rule_ids:
                        raise ValueError(f"unknown run rule ID: {ref}")
                for name in children:
                    child = getattr(value, name)
                    if isinstance(child, (Contract, tuple)):
                        validate_evidence(child)
            elif isinstance(value, tuple):
                for item in value:
                    if isinstance(item, (Contract, tuple)):
                        validate_evidence(item)

        if self.retrieval_result and self.retrieval_result.query_input_hash != self.input_hash:
            raise ValueError("library search belongs to a different input")
        for value in (self.facts_result, self.formula_assessment, self.retrieval_result, self.scaffold_assessment,
                       self.modification_assessment, self.structure_candidates, self.validation_report, self.formula_review_request,
                       self.formula_review_trigger):
            validate_evidence(value)

        def unique(candidates):
            result = {c.candidate_id: c for c in candidates}
            if len(result) != len(candidates):
                raise ValueError("duplicate candidate IDs within stage")
            return result

        formulas = unique(card.formula_candidates) if card else {}
        if self.formula_review_trigger and (not set(self.formula_review_trigger.active_formula_ids) <= formulas.keys()
                or not set(self.formula_review_trigger.unsupported_peak_ids) <= {p.peak_id for p in self.spectrum.peaks}):
            raise ValueError("formula review trigger must reference existing candidates and peaks")
        active = self.formula_assessment.active_formula_ids if self.formula_assessment else ()
        if len(active) != len(set(active)) or not set(active) <= formulas.keys():
            raise ValueError("active formula IDs must be unique and exist in fact card")
        if self.retrieval_result and self.retrieval_result.hypothesis_searches and card:
            hypotheses={h.hypothesis_id:h for h in card.precursor_hypotheses}
            searched=[]
            for query in self.retrieval_result.hypothesis_searches:
                h=hypotheses.get(query.precursor_hypothesis_id)
                if h is None or query.query_precursor_mz!=h.mz:
                    raise ValueError("library query must use its recorded precursor hypothesis")
                if any(fid not in active or formulas[fid].precursor_hypothesis_id!=h.hypothesis_id for fid in query.formula_candidate_ids):
                    raise ValueError("library query formulas must belong to its active hypothesis")
                if any(m.precursor_hypothesis_id!=h.hypothesis_id for m in query.search.matches):
                    raise ValueError("library matches must retain their query hypothesis")
                searched.extend(query.formula_candidate_ids)
            if len(searched)!=len(set(searched)) or set(searched)!=set(active):
                raise ValueError("library queries must cover each active formula once")
        if self.formula_assessment and self.formula_assessment.selection_records:
            records=self.formula_assessment.selection_records
            if len(records)!=len(formulas) or {r.candidate_id for r in records}!=set(formulas):
                raise ValueError("formula selection records must cover each fact-card formula once")
            if {r.candidate_id for r in records if r.disposition=="retained"}!=set(active):
                raise ValueError("formula selection records must agree with active formulas")
        if self.formula_assessment:
            review=self.formula_assessment.review_records
            if any(r.status=="pending" for r in review):
                raise ValueError("published formula review records must be processed or explicitly deferred")
            pairs=[(r.precursor_hypothesis_id,r.formula) for r in review]
            if len(pairs)!=len(set(pairs)):raise ValueError("duplicate formula review pool records")
            for record in review:
                cid=record.fact_card_candidate_id
                if cid and (cid not in formulas or formulas[cid].formula!=record.formula or
                            formulas[cid].precursor_hypothesis_id!=record.precursor_hypothesis_id):
                    raise ValueError("review record must bind its actual appended formula")
                if record.status=="admitted" and not cid:raise ValueError("admitted review record requires a fact-card candidate")
        if self.scaffold_assessment and self.scaffold_assessment.template_coverage:
            coverage=self.scaffold_assessment.template_coverage
            if len(coverage)!=len(active) or {r.formula_candidate_id for r in coverage}!=set(active):
                raise ValueError("template coverage must cover each active formula once")
        scaffolds = unique(self.scaffold_assessment.candidates) if self.scaffold_assessment else {}
        if any(c.formula_candidate_id not in active for c in scaffolds.values()):
            raise ValueError("scaffold must reference an active formula candidate")
        mods = unique(self.modification_assessment.candidates) if self.modification_assessment else {}
        if any(c.scaffold_candidate_id not in scaffolds for c in mods.values()):
            raise ValueError("modification must reference an existing scaffold")
        structures = unique(self.structure_candidates.candidates) if self.structure_candidates else {}
        if any(c.modification_candidate_id not in mods for c in structures.values()):
            raise ValueError("structure must reference an existing modification candidate")
        for result,parents,kind in ((self.modification_assessment,scaffolds,"scaffold"),(self.structure_candidates,mods,"modification")):
            if result and result.branches:
                ids=[b.target_id for b in result.branches]
                if len(ids)!=len(set(ids)) or any(b.target_id not in parents or b.target_kind!=kind for b in result.branches):
                    raise ValueError("候选分支记录须对应唯一的当前父候选与正确类型")
        if self.formula_assessment and any(c.target_id not in formulas and not (
                c.target_id=="input_consistency" and c.check_id.startswith("input_consistency:")
                and c.status=="unknown" and c.evidence_refs) for c in self.formula_assessment.checks):
            raise ValueError("formula check must target an existing formula")
        if self.formula_assessment and any(a.target_kind!="formula" or a.target_id not in formulas for a in self.formula_assessment.analysis):
            raise ValueError("formula analysis must target an existing formula")
        for kind,items in (("scaffold",scaffolds),("modification",mods),("structure",structures)):
            for candidate in items.values():
                a=candidate.analysis
                if a and (a.target_kind!=kind or a.target_id!=candidate.candidate_id):
                    raise ValueError("candidate analysis must target its own kind and ID")
        if self.scaffold_assessment:
            relationships = self.scaffold_assessment.fragment_relationships
            if relationships and card:
                peaks = {p.peak_id for p in card.spectrum.peaks}
                losses = {n.observation_id: n for n in card.neutral_losses}
                fragments = {f.candidate_id:f for f in card.fragment_formula_candidates}
                for derived in relationships.formula_loss_candidates:
                    loss=losses.get(derived.observation_id)
                    target=fragments.get(derived.to_fragment_id)
                    source=fragments.get(derived.from_fragment_id) if derived.from_fragment_id else None
                    if (loss is None or target is None or target.peak_id!=loss.to_peak_id or
                        target.formula_candidate_id!=derived.formula_candidate_id or
                        (loss.from_peak_id is not None and (source is None or source.peak_id!=loss.from_peak_id or source.formula_candidate_id!=derived.formula_candidate_id))):
                        raise ValueError("derived loss must reference matching fact-card fragments and observation")
                path_losses = unique(relationships.formula_loss_candidates)
                if len({p.path_id for p in relationships.paths}) != len(relationships.paths):
                    raise ValueError("path IDs must be unique")
                for path in relationships.paths:
                    if len(path.peak_ids) != len(path.loss_ids)+1 or len(path.possible_loss_formulas) != len(path.loss_ids):
                        raise ValueError("path edge/node lengths differ")
                    for i, lid in enumerate(path.loss_ids):
                        loss = losses.get(lid)
                        if (loss is None or (loss.from_peak_id, loss.to_peak_id) != path.peak_ids[i:i+2]
                                or ((path.formula_loss_candidate_ids or path.precursor_hypothesis_id is not None)
                                    and loss.precursor_hypothesis_id != path.precursor_hypothesis_id)):
                            raise ValueError("path must reference connected fact-card losses")
                        if not path.formula_loss_candidate_ids:
                            continue
                        cid = path.formula_loss_candidate_ids[i]
                        if cid is None:
                            if (path.edge_evidence_kinds[i] != "library_match" or not loss.matches
                                    or set(path.possible_loss_formulas[i]) != {m.formula for m in loss.matches}):
                                raise ValueError("path library edge must retain its observed matches")
                            continue
                        row = path_losses.get(cid)
                        if (row is None or row.observation_id != lid
                                or (row.formula_candidate_id,) != path.formula_candidate_ids
                                or formulas[row.formula_candidate_id].precursor_hypothesis_id != loss.precursor_hypothesis_id
                                or (row.from_fragment_id, row.to_fragment_id) != path.fragment_candidate_ids[i:i+2]
                                or (row.loss_formula,) != path.possible_loss_formulas[i]
                                or path.edge_evidence_kinds[i] != ("library_and_formula"
                                    if any(m.formula == row.loss_formula for m in loss.matches) else "formula_difference")):
                            raise ValueError("path must retain its formula, fragment and loss candidate bindings")
                for audit in self.scaffold_assessment.peak_audits:
                    if audit.target_id not in scaffolds or {r.peak_id for r in audit.rows} != peaks or len(audit.rows)!=len(peaks):
                        raise ValueError("scaffold peak audit must cover each input peak once")
        if card:
            peaks = {p.peak_id for p in card.spectrum.peaks}
            if self.modification_assessment and any(c.target_id not in scaffolds for c in self.modification_assessment.family_checks):
                raise ValueError("family review must target a current scaffold")
            for mod in mods.values():
                if mod.peak_audit and (mod.peak_audit.target_id != mod.candidate_id or
                    {r.peak_id for r in mod.peak_audit.rows} != peaks or len(mod.peak_audit.rows)!=len(peaks)):
                    raise ValueError("modification peak audit must cover each input peak once")
        if self.validation_report:
            synthesis=self.validation_report.synthesis
            if synthesis:
                maps=dict(formula=formulas,scaffold=scaffolds,modification=mods,structure=structures)
                for assessment in synthesis.candidate_assessments:
                    if assessment.target_id not in maps[assessment.target_kind]:
                        raise ValueError("report analysis targets an unknown candidate")
                    if assessment.target_kind=="structure" and assessment.target_id not in self.validation_report.selected_structure_ids:
                        raise ValueError("report cannot promote an unselected structure")
            selected = self.validation_report.selected_structure_ids
            if len(selected) != len(set(selected)):
                raise ValueError("selected structure IDs must be unique")
            for cid in self.validation_report.selected_structure_ids:
                c = structures.get(cid)
                if c is None or c.smiles_validity != "pass" or c.formula_match != "pass":
                    raise ValueError("selected structure must pass SMILES and formula checks")
                if any(check.status != "pass" for check in c.checks):
                    raise ValueError("selected structure must pass its recorded program checks")
                if any(check.target_id == cid and check.status == "fail"
                       for check in self.validation_report.checks):
                    raise ValueError("selected structure has a failed validation check")
        return self

    def cycle_attempts(self, stage):
        """Retries are bounded per formula review cycle; attempt IDs stay global."""
        if not self.formula_review_count or stage in (Stage.FACTS, Stage.REPORT):
            return next(r.attempts for r in self.stages if r.stage_id == stage)
        if self.formula_review_attempt_offsets:
            baseline = next(r.attempts for r in self.formula_review_attempt_offsets if r.stage_id == stage)
            return next(r.attempts for r in self.stages if r.stage_id == stage) - baseline
        completed = sum(a.stage_id == stage and a.formula_review_round == self.formula_review_count
                        for a in self.attempt_history)
        running = self.current_stage == stage and next(r.status for r in self.stages if r.stage_id == stage) == "running"
        return completed + int(running)

    def validated_update(self, **updates) -> Self:
        """Create a checked replacement; model_copy(update=...) skips validation.

        This does not authorize stage transitions; a future router owns that policy.
        Fact cards may be attached once, but never silently replaced within a run.
        """
        existing = self.facts_result.fact_card if self.facts_result else None
        if existing and "facts_result" in updates:
            replacement = updates["facts_result"]
            proposed = replacement.fact_card if isinstance(replacement, FactsResult) else None
            if proposed != existing:
                raise ValueError("published fact card cannot be replaced in this run")
        # S1 contains the immutable fact card twice (published result and attempt
        # history). Rebuilding its entire loss graph on every event is expensive.
        # Reuse only frozen S1 values; later stages can contain mutable audit maps.
        data = self.model_dump(exclude={"facts_result", "attempt_history", *updates})
        data["facts_result"] = self.facts_result
        if "attempt_history" not in updates:
            data["attempt_history"] = tuple(
                attempt if isinstance(attempt.result, FactsResult) else attempt.model_dump()
                for attempt in self.attempt_history
            )
        # Recheck the whole snapshot, including cross-stage references and budgets.
        return type(self).model_validate({**data, **updates})

    def attach_formula_supplement(self, facts, **updates) -> Self:
        """Explicit append-only revision; ordinary updates still cannot edit S1."""
        old, new = self.facts_result.fact_card, facts.fact_card
        if facts.model_dump(exclude={"fact_card"}) != self.facts_result.model_dump(exclude={"fact_card"}):
            raise ValueError("formula review cannot overwrite the S1 result metadata")
        if old == new:
            return self.validated_update(**updates)
        if self.current_stage != Stage.FORMULA or not self.formula_review_request or self.formula_review_count != 1:
            raise ValueError("formula supplements require an authorized S2 review")
        append_fields = {"evidence", "formula_candidates", "fragment_formula_candidates", "fragment_computations",
                         "isotope_predicted", "formula_loss_candidates"}
        changed_fields = append_fields | {"schema_version", "formula_search", "formula_searches", "formula_loss_search", "basic_peak_relationships"}
        for field in type(old).model_fields:
            before, after = getattr(old, field), getattr(new, field)
            if field in append_fields:
                if after[:len(before)] != before:
                    raise ValueError("formula review cannot overwrite original calculations")
            elif field not in changed_fields and before != after:
                raise ValueError("formula review cannot change input or precursor observations")
        extra = new.formula_candidates[len(old.formula_candidates):]
        if not extra or len(extra) > 3 or any(f.origin != "fragment_hypothesis" for f in extra):
            raise ValueError("invalid formula supplement")
        requested = {(p.precursor_hypothesis_id, p.formula) for p in self.formula_review_request}
        if any((f.precursor_hypothesis_id, f.formula) not in requested for f in extra):
            raise ValueError("supplement must correspond to the recorded review request")
        return type(self).model_validate({**self.model_dump(), **updates, "facts_result": facts})
