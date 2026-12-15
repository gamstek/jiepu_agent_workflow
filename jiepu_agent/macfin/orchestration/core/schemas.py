"""Versioned, immutable stage payloads; chemistry is evaluated by tools/nodes.

An observation, a tool match and a structural hypothesis are separate objects.
All collections in published payloads are tuples, including nested collections.
"""
from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Positive = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
Nonnegative = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[Decimal, Field(allow_inf_nan=False)]
Percent = Annotated[Decimal, Field(ge=0, le=100, allow_inf_nan=False)]
MAX_REPORT_ASSESSMENTS = 8


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Stage(str, Enum):
    FACTS = "S1"
    FORMULA = "S2"
    RETRIEVAL = "R"
    SCAFFOLD = "S3"
    MODIFICATION = "S4"
    ASSEMBLY = "S5"
    REPORT = "S6"


class CheckStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_RUN = "not_run"
    UNAVAILABLE = "unavailable"


class ObservationStatus(str, Enum):
    AVAILABLE = "available"
    MISSING_INPUT = "missing_input"
    NO_MATCH = "no_match"
    UNAVAILABLE = "unavailable"
    ERROR = "error"
    NOT_RUN = "not_run"


class Peak(Contract):
    peak_id: Text
    mz: Positive
    raw_intensity: Nonnegative
    relative_intensity_pct: Percent


class SpectrumInput(Contract):
    spectrum_id: Text
    peaks: Annotated[tuple[Peak, ...], Field(min_length=1)]
    precursor_mz: Positive | None = None
    declared_adduct: Text | None = None
    precursor_source: Literal["user_declared", "instrument", "unknown"] = "unknown"
    mass_convention: Literal["ion_mz", "neutral_mass", "unknown"] = "ion_mz"
    mass_field: Text = "precursor_mz"
    retention_time: Nonnegative | None = None
    retention_time_unit: Literal["seconds", "minutes", "unknown"] = "unknown"
    collision_energies_ev: tuple[Nonnegative, ...] = ()
    collision_energy_description: Text | None = None
    instrument: Text | None = None
    raw_text: str | None = None

    @model_validator(mode="after")
    def check_peaks(self) -> Self:
        ids = [p.peak_id for p in self.peaks]
        if len(ids) != len(set(ids)):
            raise ValueError("peak_id must be unique")
        base = max(p.raw_intensity for p in self.peaks)
        if base <= 0:
            raise ValueError("at least one peak must have positive intensity")
        for p in self.peaks:
            if abs(p.relative_intensity_pct - p.raw_intensity / base * 100) > Decimal("0.000001"):
                raise ValueError("relative_intensity_pct must use the base-peak=100 scale")
        return self

    @classmethod
    def from_peak_pairs(cls, *, spectrum_id: str,
                        pairs: tuple[tuple[str, str], ...], **metadata) -> Self:
        """Assign stable row IDs without sorting, truncating or rounding masses."""
        values = [(Decimal(mz), Decimal(intensity)) for mz, intensity in pairs]
        if not values or any(not m.is_finite() or not i.is_finite() for m, i in values):
            raise ValueError("peak pairs must be non-empty and finite")
        base = max(i for _, i in values)
        if base <= 0:
            raise ValueError("at least one intensity must be positive")
        peaks = tuple(Peak(peak_id=f"p{i:04d}", mz=mz, raw_intensity=intensity,
                           relative_intensity_pct=intensity / base * 100)
                      for i, (mz, intensity) in enumerate(values, 1))
        return cls(spectrum_id=spectrum_id, peaks=peaks, **metadata)


class Evidence(Contract):
    evidence_id: Text
    kind: Literal["input", "tool", "rule", "legacy_log"]
    reference: Text
    description: str = ""


class MissingField(Contract):
    field: Text
    reason: Text


class WorkflowError(Contract):
    error_type: Text
    message: Text
    retryable: bool = False
    tool_call_id: Text | None = None


class PrecursorHypothesis(Contract):
    hypothesis_id: Text
    mz: Positive
    adduct: Text
    neutral_mass: Positive
    source: Literal["user_declared", "instrument", "computed"]
    evidence_refs: tuple[Text, ...]
    confirmed: bool = False
    mass_convention: Literal["ion_mz", "neutral_mass"] = "ion_mz"
    reason: str = ""
    computed_peak_ids: tuple[Text, ...] = ()


class FormulaCandidate(Contract):
    candidate_id: Text
    precursor_hypothesis_id: Text
    formula: Text
    exact_mass: Positive
    dbe: Finite  # Negative DBE is not a universal rejection criterion.
    ppm_abs: Nonnegative
    evidence_refs: tuple[Text, ...]
    theoretical_precursor_mz: Positive | None = None
    neutral_ppm_abs: Nonnegative | None = None
    origin: Literal["mass_enumeration", "fragment_hypothesis"] = "mass_enumeration"
    mass_conflict: bool = False
    # Precursor search window is independent from the per-fragment mass tier.
    window: Literal["standard", "extended"] = "standard"
    support_peak_ids: tuple[Text, ...] = ()
    proposal_reason: str = ""


class FormulaProposal(Contract):
    formula: Text
    precursor_hypothesis_id: Text
    reason: Text
    support_peak_ids: Annotated[tuple[Text, ...], Field(min_length=2, max_length=8)]
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    rule_refs: Annotated[tuple[Text, ...], Field(min_length=1)]


class FormulaReviewTrigger(Contract):
    source_stage: Literal[Stage.SCAFFOLD, Stage.MODIFICATION]
    source_attempt_id: Text
    reason_codes: Annotated[tuple[Text, ...], Field(min_length=1)]
    active_formula_ids: tuple[Text, ...]
    unsupported_peak_ids: tuple[Text, ...] = ()
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    scope: Text = "程序发现当前假设与数值证据不相容，启动复核；不证明输入质量错误或新分子式成立"


class FragmentFormulaCandidate(Contract):
    candidate_id: Text
    formula_candidate_id: Text
    peak_id: Text
    ion_formula: Text
    charge: int
    ppm_abs: Nonnegative
    evidence_refs: tuple[Text, ...]
    theoretical_mz: Positive | None = None
    search_tolerance_ppm: Positive = Decimal("5")
    mass_match_tier: Literal["strict", "expanded", "unverified"] = "unverified"

    @model_validator(mode="after")
    def nonzero_charge(self) -> Self:
        if self.charge == 0:
            raise ValueError("a fragment ion cannot have charge=0")
        return self


class LossMatch(Contract):
    formula: Text
    exact_mass: Positive
    error_mda: Nonnegative
    rule_ref: Text


class NeutralLossObservation(Contract):
    observation_id: Text
    precursor_hypothesis_id: Text
    from_peak_id: Text | None = None  # None means the declared precursor mass.
    to_peak_id: Text
    delta_da: Positive
    tolerance_mda: Positive
    match_status: ObservationStatus
    matches: tuple[LossMatch, ...] = ()
    evidence_refs: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def match_semantics(self) -> Self:
        if self.match_status == ObservationStatus.AVAILABLE and not self.matches:
            raise ValueError("available loss matches must be non-empty; use no_match")
        if self.match_status != ObservationStatus.AVAILABLE and self.matches:
            raise ValueError("non-available loss match status cannot contain matches")
        return self


class ComplementaryIonCandidate(Contract):
    candidate_id: Text
    precursor_hypothesis_id: Text
    peak_ids: tuple[Text, Text]
    mass_convention: Text
    target_mass: Positive
    measured_sum: Positive
    error_da: Nonnegative
    tolerance_da: Positive
    evidence_refs: tuple[Text, ...]


class IsotopePeak(Contract):
    offset_da: Nonnegative
    relative_abundance_pct: Percent


class ObservedIsotopes(Contract):
    kind: Literal["observed"] = "observed"
    status: ObservationStatus
    peaks: tuple[IsotopePeak, ...] = ()
    evidence_refs: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def observed_means_measured(self) -> Self:
        if self.status == ObservationStatus.AVAILABLE:
            if not self.peaks or not self.evidence_refs:
                raise ValueError("observed isotope data requires peaks and provenance")
        elif self.peaks:
            raise ValueError("missing/unavailable observed data cannot contain peaks")
        return self


class PredictedIsotopes(Contract):
    kind: Literal["predicted"] = "predicted"
    formula_candidate_id: Text
    peaks: Annotated[tuple[IsotopePeak, ...], Field(min_length=1)]
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]


class PeakCoverage(Contract):
    computed_peak_ids: tuple[Text, ...] = ()
    not_computed_peak_ids: tuple[Text, ...] = ()
    reason: str = ""


class InputFieldRecord(Contract):
    field: Text
    value: str | None = None
    source: Literal["user_declared", "computed_from_adduct", "missing"]
    reason: Text


class OmittedFormula(Contract):
    formula: Text
    rank: Annotated[int, Field(ge=1)]
    neutral_ppm_abs: Nonnegative
    reason: Text
    precursor_hypothesis_id: Text | None = None


class FormulaSearch(Contract):
    elements: Text
    ppm_tolerance: Positive
    max_atoms_per_element: Annotated[int, Field(ge=1)]
    min_dbe: Finite
    max_dbe: Finite
    max_retained: Annotated[int, Field(ge=1)]
    total_found: Annotated[int, Field(ge=0)]
    retained_count: Annotated[int, Field(ge=0)]
    supplemented_count: Annotated[int, Field(ge=0)] = 0
    omitted: tuple[OmittedFormula, ...] = ()
    settings_source: Literal["workflow_configuration"] = "workflow_configuration"
    evidence_refs: tuple[Text, ...]


class HypothesisFormulaSearch(FormulaSearch):
    precursor_hypothesis_id: Text


class FragmentComputation(Contract):
    peak_id: Text
    formula_candidate_id: Text
    status: ObservationStatus
    candidate_ids: tuple[Text, ...] = ()
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class ComplementarySearch(Contract):
    status: ObservationStatus
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class FormulaLossCandidate(Contract):
    candidate_id: Text
    observation_id: Text
    formula_candidate_id: Text
    from_fragment_id: Text | None = None
    to_fragment_id: Text
    loss_formula: Text
    exact_mass: Positive
    error_mda: Nonnegative
    library_match_status: ObservationStatus
    evidence_refs: tuple[Text, ...] = ()


class FormulaLossSearch(Contract):
    status: ObservationStatus
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class BasicPeakEdge(Contract):
    observation_id: Text
    precursor_hypothesis_id: Text | None = None
    from_peak_id: Text | None = None
    to_peak_id: Text
    delta_da: Positive
    library_match_status: ObservationStatus
    library_loss_formulas: tuple[Text, ...] = ()
    formula_loss_candidate_ids: tuple[Text, ...] = ()


class BasicPeakRelationships(Contract):
    status: ObservationStatus
    edges: tuple[BasicPeakEdge, ...] = ()
    scope: Text
    evidence_refs: tuple[Text, ...] = ()


class FactCard(Contract):
    schema_version: Literal["0.1", "0.2", "0.3", "0.4"] = "0.1"
    fact_card_id: Text
    input_hash: Text
    spectrum: SpectrumInput
    evidence: tuple[Evidence, ...] = ()
    precursor_hypotheses: tuple[PrecursorHypothesis, ...] = ()
    formula_candidates: tuple[FormulaCandidate, ...] = ()
    fragment_formula_candidates: tuple[FragmentFormulaCandidate, ...] = ()
    neutral_losses: tuple[NeutralLossObservation, ...] = ()
    complementary_ions: tuple[ComplementaryIonCandidate, ...] = ()
    isotope_observed: ObservedIsotopes
    isotope_predicted: tuple[PredictedIsotopes, ...] = ()
    coverage: PeakCoverage
    missing_fields: tuple[MissingField, ...] = ()
    errors: tuple[WorkflowError, ...] = ()
    input_fields: tuple[InputFieldRecord, ...] = ()
    formula_search: FormulaSearch | None = None
    formula_searches: tuple[HypothesisFormulaSearch, ...] = ()
    fragment_computations: tuple[FragmentComputation, ...] = ()
    complementary_search: ComplementarySearch | None = None
    formula_loss_candidates: tuple[FormulaLossCandidate, ...] = ()
    formula_loss_search: FormulaLossSearch | None = None
    basic_peak_relationships: BasicPeakRelationships | None = None

    @model_validator(mode="after")
    def references_exist(self) -> Self:
        def unique(items, label):
            if len(items) != len(set(items)):
                raise ValueError(f"duplicate {label}")
            return set(items)

        peaks = {p.peak_id for p in self.spectrum.peaks}
        evidence = unique([e.evidence_id for e in self.evidence], "evidence_id")
        precursors = unique([p.hypothesis_id for p in self.precursor_hypotheses], "precursor ID")
        formulas = unique([f.candidate_id for f in self.formula_candidates], "formula ID")
        unique([f.candidate_id for f in self.fragment_formula_candidates], "fragment ID")
        unique([n.observation_id for n in self.neutral_losses], "loss ID")
        unique([c.candidate_id for c in self.complementary_ions], "complement ID")

        def require(ref, ids, label):
            if ref not in ids:
                raise ValueError(f"unknown {label}: {ref}")

        referenced = [self.isotope_observed]
        if self.formula_search:
            search = self.formula_search
            if (search.retained_count != len(formulas) or search.retained_count > search.max_retained
                or search.total_found != search.retained_count + len(search.omitted)):
                raise ValueError("formula search counts must match retained and omitted candidates")
            if search.supplemented_count != sum(f.origin == "fragment_hypothesis" for f in self.formula_candidates):
                raise ValueError("supplemented formulas must have an explicit origin")
            ranks=[f.rank for f in search.omitted]
            if ranks != list(range(search.retained_count+1,search.total_found+1)):
                raise ValueError("omitted formula ranks must account for every truncated candidate")
            referenced.append(search)
        if self.complementary_search:
            status=self.complementary_search.status
            if (status == ObservationStatus.AVAILABLE) != bool(self.complementary_ions):
                raise ValueError("complementary search status must match its candidates")
            referenced.append(self.complementary_search)
        for p in self.precursor_hypotheses:
            if not set(p.computed_peak_ids)<=peaks or len(set(p.computed_peak_ids))!=len(p.computed_peak_ids):
                raise ValueError("hypothesis coverage must reference distinct input peaks")
            referenced.append(p)
        if self.formula_searches and {pid for p in self.precursor_hypotheses for pid in p.computed_peak_ids}!=set(self.coverage.computed_peak_ids):
            raise ValueError("global coverage must be the union of hypothesis coverage")
        if self.formula_searches and (len(self.formula_searches)!=len(precursors) or
                {s.precursor_hypothesis_id for s in self.formula_searches}!=precursors):
            raise ValueError("each hypothesis requires a formula search record")
        for search in self.formula_searches:
            require(search.precursor_hypothesis_id, precursors, "precursor ID")
            retained = sum(f.precursor_hypothesis_id == search.precursor_hypothesis_id for f in self.formula_candidates)
            if (search.retained_count != retained or retained > search.max_retained
                    or search.total_found != retained + len(search.omitted)):
                raise ValueError("per-hypothesis formula search counts disagree")
            if search.supplemented_count != sum(f.origin == "fragment_hypothesis" and f.precursor_hypothesis_id == search.precursor_hypothesis_id
                                                for f in self.formula_candidates):
                raise ValueError("per-hypothesis supplementary counts disagree")
            referenced.append(search)
        for f in self.formula_candidates:
            require(f.precursor_hypothesis_id, precursors, "precursor ID")
            referenced.append(f)
        for f in self.fragment_formula_candidates:
            require(f.formula_candidate_id, formulas, "formula ID")
            require(f.peak_id, peaks, "peak ID")
            referenced.append(f)
        for n in self.neutral_losses:
            require(n.precursor_hypothesis_id, precursors, "precursor ID")
            require(n.to_peak_id, peaks, "peak ID")
            if n.from_peak_id is not None:
                require(n.from_peak_id, peaks, "peak ID")
            referenced.append(n)
        for c in self.complementary_ions:
            require(c.precursor_hypothesis_id, precursors, "precursor ID")
            if c.peak_ids[0] == c.peak_ids[1]:
                raise ValueError("complementary ions require two distinct peaks")
            for peak_id in c.peak_ids:
                require(peak_id, peaks, "peak ID")
            referenced.append(c)
        for pattern in self.isotope_predicted:
            require(pattern.formula_candidate_id, formulas, "formula ID")
            referenced.append(pattern)
        derived_ids=unique([c.candidate_id for c in self.formula_loss_candidates], "formula loss ID")
        fragment_map={f.candidate_id:f for f in self.fragment_formula_candidates}
        loss_map={n.observation_id:n for n in self.neutral_losses}
        derived_by_loss={}
        for c in self.formula_loss_candidates:
            require(c.formula_candidate_id,formulas,"formula ID")
            require(c.observation_id,loss_map,"loss ID")
            require(c.to_fragment_id,fragment_map,"fragment ID")
            loss,target=loss_map[c.observation_id],fragment_map[c.to_fragment_id]
            source=fragment_map.get(c.from_fragment_id)
            if (target.peak_id!=loss.to_peak_id or target.formula_candidate_id!=c.formula_candidate_id
                or next(f for f in self.formula_candidates if f.candidate_id==c.formula_candidate_id).precursor_hypothesis_id!=loss.precursor_hypothesis_id
                or (loss.from_peak_id is None and c.from_fragment_id is not None)
                or (loss.from_peak_id is not None and (source is None or source.peak_id!=loss.from_peak_id
                    or source.formula_candidate_id!=c.formula_candidate_id))
                or c.library_match_status!=loss.match_status):
                raise ValueError("formula loss must reference same-formula fragments and original observation")
            derived_by_loss.setdefault(c.observation_id,set()).add(c.candidate_id)
            referenced.append(c)
        if self.formula_loss_search:
            if (self.formula_loss_search.status==ObservationStatus.AVAILABLE)!=bool(derived_ids):
                raise ValueError("formula loss search status disagrees with its candidates")
            referenced.append(self.formula_loss_search)
        if self.basic_peak_relationships:
            graph=self.basic_peak_relationships
            edge_ids=unique([e.observation_id for e in graph.edges],"basic edge observation ID")
            expected={n.observation_id for n in self.neutral_losses if n.matches or derived_by_loss.get(n.observation_id)}
            if edge_ids!=expected or (graph.status==ObservationStatus.AVAILABLE)!=bool(graph.edges):
                raise ValueError("basic relationship graph must retain all supported observations")
            for edge in graph.edges:
                loss=loss_map[edge.observation_id]
                if ((edge.from_peak_id,edge.to_peak_id,edge.delta_da,edge.library_match_status)!=
                    (loss.from_peak_id,loss.to_peak_id,loss.delta_da,loss.match_status)
                    or (edge.precursor_hypothesis_id is not None and edge.precursor_hypothesis_id!=loss.precursor_hypothesis_id)
                    or edge.library_loss_formulas!=tuple(m.formula for m in loss.matches)
                    or set(edge.formula_loss_candidate_ids)!=derived_by_loss.get(edge.observation_id,set())
                    or len(set(edge.formula_loss_candidate_ids))!=len(edge.formula_loss_candidate_ids)):
                    raise ValueError("basic edge must preserve its observation and formula-loss references")
            referenced.append(graph)
        for item in referenced:
            for ref in item.evidence_refs:
                require(ref, evidence, "evidence ID")
        covered = self.coverage.computed_peak_ids + self.coverage.not_computed_peak_ids
        if len(covered) != len(set(covered)) or set(covered) != peaks:
            raise ValueError("coverage must partition all input peak IDs exactly once")
        computed = set(self.coverage.computed_peak_ids)
        if any(f.peak_id not in computed for f in self.fragment_formula_candidates):
            raise ValueError("fragment formula references a peak marked not_computed")
        if self.schema_version in ("0.2", "0.3", "0.4"):
            if self.formula_search is None or self.complementary_search is None:
                raise ValueError("fact card 0.2 requires explicit search records")
            rows={(r.peak_id,r.formula_candidate_id):r for r in self.fragment_computations}
            if len(rows)!=len(self.fragment_computations) or set(rows)!={(p,f) for p in peaks for f in formulas}:
                raise ValueError("fragment computations must cover each peak/formula pair once")
            for (pid,fid),row in rows.items():
                expected={f.candidate_id for f in self.fragment_formula_candidates if f.peak_id==pid and f.formula_candidate_id==fid}
                if set(row.candidate_ids)!=expected or len(row.candidate_ids)!=len(expected):
                    raise ValueError("fragment computation references must match its peak/formula candidates")
                hypothesis = next(h for h in self.precursor_hypotheses if h.hypothesis_id ==
                    next(f.precursor_hypothesis_id for f in self.formula_candidates if f.candidate_id == fid))
                formula_computed = set(hypothesis.computed_peak_ids) if self.formula_searches else computed
                status="available" if expected else "no_match" if pid in formula_computed else "not_run"
                if row.status != status:
                    raise ValueError("fragment computation status disagrees with coverage and matches")
                for ref in row.evidence_refs:require(ref,evidence,"evidence ID")
        if self.schema_version in ("0.3", "0.4") and (self.formula_loss_search is None or self.basic_peak_relationships is None):
            raise ValueError("fact card 0.3 requires S1 formula-loss and basic-relationship records")
        if self.schema_version in ("0.3", "0.4") and (not self.formula_loss_search.evidence_refs
            or not self.basic_peak_relationships.evidence_refs or any(not c.evidence_refs for c in self.formula_loss_candidates)):
            raise ValueError("fact card 0.3 precomputed records require tool evidence")
        return self


class RejectedCandidate(Contract):
    candidate_id: Text
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class UnresolvedQuestion(Contract):
    question: Text
    missing_evidence: tuple[Text, ...] = ()


class CheckResult(Contract):
    check_id: Text
    target_id: Text
    status: CheckStatus
    reason: Text
    evidence_refs: tuple[Text, ...] = ()
    failure_scope: Literal["candidate", "proposal", "family", "structure"] = "candidate"


class RuleClaim(Contract):
    rule_ref: Text
    rule_key: Text


class PeakAssignment(Contract):
    """A proposed interpretation, never an observed mechanism."""
    peak_id: Text
    fragment_candidate_id: Text | None = Field(default=None, description="碎片式候选ID，如ff17；必须属于当前分子式和当前峰")
    path_id: Text | None = Field(default=None, description="连续丢失路径ID，形如path-...；没有对应路径则省略")
    loss_candidate_id: Annotated[str, StringConstraints(pattern=r"^floss-[0-9a-f]{12}$")] | None = Field(
        default=None, description="补充丢失组成候选的candidate_id，必须以floss-开头；这里不能填loss3等观测ID")
    loss_observation_id: Text | None = Field(default=None, description="事实卡质量差观测ID，例如loss3；与floss-组成候选、path-路径ID区分")
    region: Literal["core", "A_ring", "B_ring", "modification", "unknown"] = "unknown"
    channel: Text
    explanation_basis: Literal["rule_hypothesis", "composition_relation"] = Field(default="rule_hypothesis",
        description="composition_relation表示已核对的前体到碎片或碎片间元素差量，须提供floss候选及目标碎片ID、region=unknown；前体仅支持声明[M+H]+/[M-H]-，不确认机制、环来源或位点")
    rule_refs: tuple[Text, ...] = ()
    rule_claims: tuple[RuleClaim, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    confidence_level: Literal["strong", "medium", "weak"] | None = None


class PeakEvidenceLayers(Contract):
    ion_formula: CheckStatus = CheckStatus.UNKNOWN
    element_difference: CheckStatus = CheckStatus.UNKNOWN
    rule_applicability: CheckStatus = CheckStatus.UNKNOWN
    mechanism: CheckStatus = CheckStatus.UNKNOWN
    region: CheckStatus = CheckStatus.UNKNOWN
    position: CheckStatus = CheckStatus.UNKNOWN


class PeakAuditRow(Contract):
    peak_id: Text
    relative_intensity_pct: Percent
    is_strong: bool
    status: Literal["precursor", "proposed", "composition_supported", "unexplained", "not_computed"]
    assignment: PeakAssignment | None = None
    checks: tuple[CheckResult, ...] = ()
    evidence_layers: PeakEvidenceLayers = Field(default_factory=PeakEvidenceLayers)
    mass_match_tier: Literal["strict", "expanded", "unverified"] = "unverified"
    fragment_ppm_abs: Nonnegative | None = None
    search_tolerance_ppm: Positive | None = None
    program_composition_assignment: PeakAssignment | None = None


class PeakAudit(Contract):
    target_id: Text
    strong_threshold_pct: Nonnegative = Decimal("3")
    rows: tuple[PeakAuditRow, ...]
    unexplained_strong_peak_ids: tuple[Text, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    annotation_errors: tuple[Text, ...] = ()
    spectrum_profile: dict = Field(default_factory=dict)
    missing_peak_applicability: dict = Field(default_factory=dict)


class LossPath(Contract):
    precursor_hypothesis_id: Text | None = None
    path_id: Text
    peak_ids: tuple[Text | None, ...]
    loss_ids: tuple[Text, ...]
    possible_loss_formulas: tuple[tuple[Text, ...], ...]
    net_loss_da: Positive
    repeated_loss_formulas: tuple[Text, ...] = ()
    formula_candidate_ids: tuple[Text, ...] = ()
    edge_evidence_kinds: tuple[Literal["library_match", "formula_difference", "library_and_formula"], ...] = ()
    formula_loss_candidate_ids: tuple[Text | None, ...] = ()
    fragment_candidate_ids: tuple[Text | None, ...] = ()

    @model_validator(mode="after")
    def aligned_bindings(self) -> Self:
        if self.formula_loss_candidate_ids or self.fragment_candidate_ids:
            if not (len(self.formula_loss_candidate_ids) == len(self.edge_evidence_kinds) == len(self.loss_ids)
                    == len(self.possible_loss_formulas) == len(self.peak_ids) - 1 == len(self.fragment_candidate_ids) - 1):
                raise ValueError("path candidate bindings must align with edges and peaks")
            if len(self.formula_candidate_ids) != int(any(self.formula_loss_candidate_ids)):
                raise ValueError("a composition path must bind exactly one formula")
        return self


class BranchTopology(Contract):
    precursor_hypothesis_id: Text | None
    formula_candidate_id: Text | None
    branch_peak_ids: tuple[Text | None, ...]
    convergence_peak_ids: tuple[Text, ...]
    ambiguous_endpoint_pairs: tuple[tuple[Text | None, Text], ...]


class PathSearchStats(Contract):
    expanded: int = Field(ge=0, le=6000)
    expansion_limit_reached: bool
    paths_found: int = Field(ge=0)
    # Older saved records only contain the three counters above.
    stop_reason: Literal["exhausted", "proven_bound", "expansion_limit"] | None = None
    bound_pruned: int = Field(default=0, ge=0)
    topology_complete: bool | None = None
    topology_transitions: int = Field(default=0, ge=0)
    topology_budget: int = Field(default=0, ge=0)
    topology_additions: int = Field(default=0, ge=0)
    branch_count: int = Field(default=0, ge=0)
    branches_with_paths: int = Field(default=0, ge=0)


class FragmentRelationships(Contract):
    paths: tuple[LossPath, ...] = ()
    branch_topology: tuple[BranchTopology, ...] = ()
    search_stats: PathSearchStats | None = None
    branch_peak_ids: tuple[Text | None, ...] = ()
    convergence_peak_ids: tuple[Text, ...] = ()
    ambiguous_endpoint_pairs: tuple[tuple[Text | None, Text], ...] = ()
    scope: Text
    evidence_refs: tuple[Text, ...] = ()
    formula_loss_candidates: tuple[FormulaLossCandidate, ...] = ()


class CoreComposition(Contract):
    option_id: Text | None = None
    core_formula: Text
    modifications: tuple["Modification", ...] = ()


RuleTopic=Literal["pmf_fragmentation","glycoside_fragmentation","galloyl_composition","basic_fragmentation","scaffold_comparison","position_limits"]


class ExperienceBackendCall(Contract):
    tool: Literal["semantic_search_memory","search_memory","read_memory"]
    status: Text
    reason: str = ""
    keyword: str = ""
    category: str = ""
    title: str = ""
    hit_count: int | None = None


class ExperienceSmilesCheck(Contract):
    smiles: Text
    status: Literal["parseable","invalid"]
    scope: Text


class ExperienceHit(Contract):
    category: Text
    title: Text
    path: Text
    sha256: Text
    metadata_json: str
    experience_kind: Literal["failure_experience","historical_answer","general_experience"]
    excerpt: str
    truncated: bool
    validation_status: Literal["unverified_historical_claim"]
    smiles_checks: tuple[ExperienceSmilesCheck, ...] = ()


class ExperienceRetrieval(Contract):
    mode: Literal["disabled","read_only"]
    status: Literal["disabled","unavailable","matched","no_match","partial","error"]
    snapshot_sha256: Text
    root: Text
    hits: tuple[ExperienceHit, ...] = ()
    backend_calls: tuple[ExperienceBackendCall, ...] = ()
    limitation: Text
    reason: str = ""
    evidence_refs: tuple[Text, ...] = ()


class StageResult(Contract):
    schema_version: Literal["0.1"] = "0.1"
    attempt_id: Text
    status: Literal["completed", "partial", "failed"]
    input_refs: tuple[Text, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    rule_refs: tuple[Text, ...] = ()
    rejected: tuple[RejectedCandidate, ...] = ()
    unresolved: tuple[UnresolvedQuestion, ...] = ()
    errors: tuple[WorkflowError, ...] = ()
    experience_retrieval: ExperienceRetrieval | None = None
    requested_rule_topics: tuple[RuleTopic, ...] = ()


class FactsResult(StageResult):
    stage_id: Literal[Stage.FACTS] = Stage.FACTS
    fact_card: FactCard | None = None

    @model_validator(mode="after")
    def completed_has_facts(self) -> Self:
        if self.status == "completed" and (self.fact_card is None or not self.fact_card.formula_candidates):
            raise ValueError("completed S1 requires a fact card with formula candidates")
        return self


class FormulaSelection(Contract):
    candidate_id: Text
    disposition: Literal["retained", "program_rejected", "model_rejected", "not_selected"]
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class FormulaReviewRecord(Contract):
    formula: Text
    precursor_hypothesis_id: Text
    sources: tuple[Text, ...] = ()
    status: Literal["pending", "admitted", "not_admitted", "proposal_invalid", "precheck_insufficient", "budget_deferred", "tool_error"]
    reason: Text
    prechecked: bool = False
    admission_attempted: bool = False
    claimed_support_peak_ids: tuple[Text, ...] = ()
    verified_support_peak_ids: tuple[Text, ...] = ()
    unmatched_support_peak_ids: tuple[Text, ...] = ()
    # Precursor window and per-fragment tiers stay audit fields: they are not
    # downgraded or merged with the "unmatched" state.
    window: Literal["standard", "extended"] | None = None
    strict_support_peak_ids: tuple[Text, ...] = ()
    expanded_support_peak_ids: tuple[Text, ...] = ()
    searched_no_match_peak_ids: tuple[Text, ...] = ()
    not_computed_strong_peak_ids: tuple[Text, ...] = ()
    fact_card_candidate_id: Text | None = None
    mass_conflict: bool | None = None
    program_eligible: bool | None = None
    selected_by_s2: bool | None = None
    evidence_refs: tuple[Text, ...] = ()
    rule_refs: tuple[Text, ...] = ()


class FormulaAssessment(StageResult):
    stage_id: Literal[Stage.FORMULA] = Stage.FORMULA
    active_formula_ids: tuple[Text, ...] = ()
    checks: tuple[CheckResult, ...] = ()
    selection_records: tuple[FormulaSelection, ...] = ()
    review_records: tuple[FormulaReviewRecord, ...] = ()
    analysis: tuple["CandidateAssessment", ...] = ()


class LibrarySource(Contract):
    name: Text
    path: Text
    kind: Literal["spectral_library", "text_knowledge"]
    format: str
    size_bytes: int | None = None
    sha256: str | None = None
    status: Literal["available", "unavailable", "not_spectral", "unsupported", "error"]
    inspected_records: int = 0
    valid_records: int = 0
    rejected_records: int = 0
    precursor_candidates: int = 0
    truncated: bool = False
    reason: Text


class LibraryMatch(Contract):
    source: Text
    source_path: Text
    source_sha256: Text
    record_id: Text
    name: Text
    precursor_mz: Positive
    adduct: Text
    formula: str | None = None
    inchikey: str | None = None
    cas: str | None = None
    smiles: str | None = None
    precursor_ppm_abs: Nonnegative
    matched_peak_count: int
    query_intensity_coverage: Annotated[float, Field(ge=0, le=1)]
    score: Annotated[float, Field(ge=0, le=1)]
    formula_consistency: Literal["unknown", "match", "conflict"]
    precursor_hypothesis_id: Text | None = None


class LibraryParameters(Contract):
    precursor_ppm: float
    fragment_ppm: float
    min_matched_peaks: int
    top_k: int
    score_algorithm: Literal["sqrt_intensity_cosine_one_to_one_v1"]


class LibrarySearch(Contract):
    status: Literal["matched", "no_match", "unavailable", "partial", "error"]
    sources: tuple[LibrarySource, ...]
    matches: tuple[LibraryMatch, ...] = ()
    incomplete: bool = False
    parameters: LibraryParameters
    limitations: tuple[Text, ...]

    @model_validator(mode="after")
    def check_match_sources(self) -> Self:
        if bool(self.matches) != (self.status=="matched"):
            raise ValueError("matched status must contain actual library matches")
        sources={(s.path,s.sha256) for s in self.sources if s.status=="available" and s.kind=="spectral_library"}
        if any((m.source_path,m.source_sha256) not in sources or m.matched_peak_count<self.parameters.min_matched_peaks for m in self.matches):
            raise ValueError("library match must reference a searched spectral source and enough matched peaks")
        return self


class HypothesisLibrarySearch(Contract):
    precursor_hypothesis_id: Text
    query_precursor_mz: Positive
    formula_candidate_ids: tuple[Text, ...]
    search: LibrarySearch
    evidence_refs: tuple[Text, ...]


class RetrievalResult(StageResult):
    stage_id: Literal[Stage.RETRIEVAL] = Stage.RETRIEVAL
    query_input_hash: Text
    search: LibrarySearch
    hypothesis_searches: tuple[HypothesisLibrarySearch, ...] = ()
    interface_source: Literal["macfin/tools/spectral_library.py#search_spectral_library"] = "macfin/tools/spectral_library.py#search_spectral_library"
    legacy_prompt_source: Literal["config/default_sub_agents.json#retrieval_agent"] = "config/default_sub_agents.json#retrieval_agent"


class ScaffoldCandidate(Contract):
    candidate_id: Text
    formula_candidate_id: Text
    family_id: Text
    subtype: Text | None = None
    core_formula: Text | None = None
    core_smiles: Text | None = None
    possible_modifications: tuple[Text, ...] = ()
    tool_verdict: Literal["support", "weak", "reject", "not_run"] = "not_run"
    applicability: Literal["applicable", "not_applicable", "needs_review"] = "needs_review"
    model_objection: str = ""
    applicability_checks: tuple[CheckResult, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    evaluation_checks: tuple[CheckResult, ...] = ()
    composition_options: tuple[CoreComposition, ...] = ()
    peak_assignments: tuple[PeakAssignment, ...] = ()
    analysis: "CandidateAssessment | None" = None


class TemplateCoverage(Contract):
    formula_candidate_id: Text
    status: Literal["covered", "out_of_scope"]
    template_count: Annotated[int, Field(ge=0)]
    reason: Text
    evidence_refs: tuple[Text, ...] = ()


class ScaffoldPendingCandidate(Contract):
    """A registered combination still awaiting model-backed review."""

    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    family_id: Text
    subtype: Text
    status: Literal["eligible", "template_gap"]
    evidence_refs: tuple[Text, ...] = ()


class ScaffoldCompositionAlternative(Contract):
    """An original, strictly matched difference within one conditional formula."""

    loss_candidate_id: Text
    observation_id: Text
    loss_formula: Text
    loss_exact_mass: Positive
    observed_delta_da: Positive
    error_mda: Nonnegative
    source_kind: Literal["precursor", "fragment"]
    source_mz: Positive
    from_peak_id: Text | None = None
    from_fragment_id: Text | None = None
    fragment_ion_formula: Text
    fragment_candidate_id: Text
    fragment_charge: Literal[-1, 1]
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        if self.source_kind == "precursor":
            if self.from_peak_id is not None or self.from_fragment_id is not None:
                raise ValueError("a conditional precursor has no source fragment identifiers")
        elif self.from_peak_id is None or self.from_fragment_id is None:
            raise ValueError("a fragment source requires its observed peak and formula candidate")
        return self


class ScaffoldCompositionEvidence(Contract):
    """Conditional composition alternatives for one observed peak, without a structural assignment."""

    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    peak_id: Text
    observed_mz: Positive
    alternatives: Annotated[tuple[ScaffoldCompositionAlternative, ...], Field(min_length=1)]


class KGSignalSource(Contract):
    """Audited source of an equality or a conditional clause, never a vote count."""

    kind: Literal["ion", "loss", "clause"]
    source: Text
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    line: Annotated[int, Field(ge=1)] | None = None
    rule_key: Text | None = None
    subtypes: tuple[Text, ...] = ()
    unknown_conditions: tuple[Text, ...] = ()


class KGPeakSignal(Contract):
    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    peak_id: Text
    fragment_id: Text
    ion: Text
    charge: Literal[-1, 1]
    loss_id: Text
    loss_formula: Text
    observation_id: Text
    sources: Annotated[tuple[KGSignalSource, ...], Field(min_length=1)]


class KGScreeningRow(Contract):
    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    neutral_formula: Text
    subtype: Text
    combination: Text
    rule_ref: Text
    line: Annotated[int, Field(ge=1)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class KGDecisionEvidence(Contract):
    attempt_id: Text
    signals: tuple[KGPeakSignal, ...] = ()
    screening_rows: tuple[KGScreeningRow, ...] = ()


class ScaffoldAssessment(StageResult):
    formula_proposals: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)] = ()
    stage_id: Literal[Stage.SCAFFOLD] = Stage.SCAFFOLD
    candidates: tuple[ScaffoldCandidate, ...] = ()
    alternative_family_ids: tuple[Text, ...] = ()
    fragment_relationships: FragmentRelationships | None = None
    peak_audits: tuple[PeakAudit, ...] = ()
    template_coverage: tuple[TemplateCoverage, ...] = ()
    pending_candidates: tuple[ScaffoldPendingCandidate, ...] = ()
    program_composition_evidence: tuple[ScaffoldCompositionEvidence, ...] = ()
    kg_decision_evidence: KGDecisionEvidence | None = None


class ElementDelta(Contract):
    element: Annotated[str, StringConstraints(pattern=r"^[A-Z][a-z]?$")]
    count: int


class Modification(Contract):
    name: Text
    count: Annotated[int, Field(ge=1)]
    element_deltas: tuple[ElementDelta, ...] = ()
    position_candidates: tuple[Text, ...] = ()
    evidence_refs: tuple[Text, ...] = ()


class ModificationCandidate(Contract):
    candidate_id: Text
    scaffold_candidate_id: Text
    core_formula: Text | None = None
    core_smiles: Text | None = None
    composition_option_id: Text | None = None
    modifications: tuple[Modification, ...] = ()
    stereo_status: Literal["unknown", "ambiguous", "supported"] = "unknown"
    consistency_checks: tuple[CheckResult, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    peak_assignments: tuple[PeakAssignment, ...] = ()
    peak_audit: PeakAudit | None = None
    position_checks: tuple[CheckResult, ...] = ()
    analysis: "CandidateAssessment | None" = None

    @model_validator(mode="after")
    def checks_target_this_candidate(self) -> Self:
        if any(c.target_id != self.candidate_id for c in self.consistency_checks):
            raise ValueError("consistency check must target its modification candidate")
        return self


class CandidateBranch(Contract):
    target_id: Text
    target_kind: Literal["scaffold", "modification"] = "scaffold"
    status: Literal["ready", "pending", "not_proposed", "excluded", "budget_exhausted"]
    reason: Text
    generated_candidate_ids: tuple[Text, ...] = ()
    missing_peak_ids: tuple[Text, ...] = ()
    evidence_refs: tuple[Text, ...] = ()


class CountPreference(Contract):
    scaffold_candidate_id: Text
    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    preferred_option_id: Text
    loss_ids: tuple[Text, ...]


class ModificationAssessment(StageResult):
    formula_proposals: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)] = ()
    stage_id: Literal[Stage.MODIFICATION] = Stage.MODIFICATION
    candidates: tuple[ModificationCandidate, ...] = ()
    count_preferences: tuple[CountPreference, ...] = ()
    family_checks: tuple[CheckResult, ...] = ()
    branches: tuple[CandidateBranch, ...] = ()


class StructuralFeatures(Contract):
    version: Literal["1"] = "1"
    counts: dict[str, Annotated[int, Field(ge=0)]]
    atom_indices: dict[str, tuple[int, ...]]
    definitions: dict[str, str]
    core_counts: dict[str, int] | None = None
    added_modifications: dict[str, int]
    expected_counts: dict[str, int] | None = None
    consistency_status: CheckStatus
    report_counts: dict[str, int] | None = None
    scope: Text
    reasons: tuple[Text, ...]
    evidence_refs: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def checked_counts_agree(self) -> Self:
        if any(len(set(ids))!=len(ids) or self.counts.get(name)!=len(ids) for name,ids in self.atom_indices.items()):
            raise ValueError("基团计数必须与去重原子索引一致")
        if self.consistency_status==CheckStatus.PASS and (self.expected_counts is None or
                any(self.counts.get(name)!=count for name,count in self.expected_counts.items())):
            raise ValueError("已通过的基团核对必须与期望计数一致")
        if self.report_counts is not None and (self.consistency_status!=CheckStatus.PASS or
                any(self.counts.get(name)!=count for name,count in self.report_counts.items())):
            raise ValueError("交付基团数量须来自已通过核对的完整结构计数")
        return self


class StructureCandidate(Contract):
    candidate_id: Text
    modification_candidate_id: Text
    smiles: Text
    generation_source: Text
    # None preserves provenance for checkpoints predating explicit S5 roles.
    assembly_role: Literal["model", "coverage", "exploratory"] | None = None
    computed_formula: Text | None = None
    smiles_validity: CheckStatus = CheckStatus.NOT_RUN
    formula_match: CheckStatus = CheckStatus.NOT_RUN
    stereo_ambiguity: tuple[Text, ...] = ()
    evidence_refs: tuple[Text, ...] = ()
    checks: tuple[CheckResult, ...] = ()
    analysis: "CandidateAssessment | None" = None
    structure_features: StructuralFeatures | None = None

    @model_validator(mode="after")
    def formula_check_has_computed_formula(self) -> Self:
        if self.formula_match in (CheckStatus.PASS, CheckStatus.FAIL) and not self.computed_formula:
            raise ValueError("formula comparison requires a computed_formula")
        return self


class StructureCandidates(StageResult):
    stage_id: Literal[Stage.ASSEMBLY] = Stage.ASSEMBLY
    candidates: tuple[StructureCandidate, ...] = ()
    branches: tuple[CandidateBranch, ...] = ()


class ValidationReport(StageResult):
    stage_id: Literal[Stage.REPORT] = Stage.REPORT
    checks: tuple[CheckResult, ...] = ()
    decision: Literal["candidate_set", "abstain"]
    selected_structure_ids: tuple[Text, ...] = ()
    partial_findings: tuple[Text, ...] = ()
    exit_reason: Text
    synthesis: "ReportSynthesis | None" = None
    synthesis_status: Literal["completed", "unavailable", "not_run"] = "not_run"

    @model_validator(mode="after")
    def decision_matches_selection(self) -> Self:
        if (self.synthesis is not None)!=(self.synthesis_status=="completed"):
            raise ValueError("completed synthesis must contain its interpretation")
        if self.decision == "candidate_set" and not self.selected_structure_ids:
            raise ValueError("candidate_set requires selected structures")
        if self.decision == "abstain" and self.selected_structure_ids:
            raise ValueError("abstain cannot select structures")
        return self


class EvidenceStatement(Contract):
    text: Annotated[Text, Field(max_length=1200)]
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]


class ReportSection(Contract):
    topic: Literal["分子式", "母核", "取代基与位置", "碎片与路径", "结构与风险"]
    statements: Annotated[tuple[EvidenceStatement, ...], Field(max_length=5)] = ()


class CandidateAssessment(Contract):
    target_id: Text
    target_kind: Literal["formula", "scaffold", "modification", "structure"]
    confidence_level: Literal["strong", "medium", "weak", "insufficient"]
    model_self_rating_pct: Percent | None = None
    supports: Annotated[tuple[EvidenceStatement, ...], Field(max_length=4)] = ()
    cautions: Annotated[tuple[EvidenceStatement, ...], Field(max_length=4)] = ()
    uncertainty: Annotated[Text, Field(max_length=800)]
    confidence_source: Literal["model_self_assessment"] = "model_self_assessment"
    calibrated: Literal[False] = False


class ProgramFactAssertion(Contract):
    fact_id: Text
    value: Text


class ReportSynthesis(Contract):
    headline: Annotated[Text, Field(max_length=800)]
    headline_evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    sections: Annotated[tuple[ReportSection, ...], Field(min_length=5,max_length=5)]
    candidate_assessments: Annotated[tuple[CandidateAssessment, ...], Field(max_length=MAX_REPORT_ASSESSMENTS)] = ()
    next_evidence_needed: Annotated[tuple[Text, ...], Field(max_length=6)] = ()
    program_fact_assertions: tuple[ProgramFactAssertion, ...] = ()


for _model in (FormulaAssessment,ScaffoldCandidate,ModificationCandidate,StructureCandidate,ValidationReport):
    _model.model_rebuild()


AnyStageResult = Annotated[
    FactsResult | FormulaAssessment | RetrievalResult | ScaffoldAssessment | ModificationAssessment
    | StructureCandidates | ValidationReport,
    Field(discriminator="stage_id"),
]
