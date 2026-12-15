"""Fixed tool adapters, run-local cache, and a real deterministic S1 builder."""
import hashlib
import inspect
import importlib.util
import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path

# Load the deterministic tool module without importing the legacy ReAct tool
# registry (which initializes terminal/agent dependencies).
_tool_path = Path(__file__).resolve().parents[2] / "tools" / "msms_calc.py"
_spec = importlib.util.spec_from_file_location("_workflow_msms_calc", _tool_path)
calc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calc)
_library_path = _tool_path.with_name("spectral_library.py")
_library_spec = importlib.util.spec_from_file_location("_workflow_spectral_library", _library_path)
library = importlib.util.module_from_spec(_library_spec)
_library_spec.loader.exec_module(library)
from ..core.schemas import (
    ComplementaryIonCandidate, Evidence, FactCard, FactsResult, FormulaCandidate,
    FragmentFormulaCandidate, IsotopePeak, LossMatch, MissingField,
    NeutralLossObservation, ObservedIsotopes, PeakCoverage, PredictedIsotopes,
    PrecursorHypothesis, InputFieldRecord, FormulaSearch, OmittedFormula,
    FragmentComputation, ComplementarySearch, HypothesisFormulaSearch,
    FormulaLossCandidate, FormulaLossSearch, BasicPeakRelationships,
)
from ..core.workflow import WorkflowInterrupted
from ..llm.context_policy import STAGE_TOOLS
from ..core.schemas import Stage
from ..core.audit_evidence import AUDIT_TOOL, AuditEvidenceStore, audit_arguments_digest


def formula_counts(formula):
    parts = re.findall(r"([A-Z][a-z]?)(\d*)", formula)
    if not parts or "".join(e + n for e, n in parts) != formula:
        raise ValueError(f"unsupported molecular formula: {formula}")
    counts = {}
    for element, count in parts:
        if element not in calc.MASSES:
            raise ValueError(f"unsupported element: {element}")
        counts[element] = counts.get(element, 0) + int(count or 1)
    return counts


def format_formula(counts):
    return "".join(e + (str(counts[e]) if counts[e] != 1 else "")
                   for e in sorted(counts, key=lambda e: (e != "C", e != "H", e)) if counts[e] > 0)


def search_configuration(*,elements=None,max_formulas=None,max_peaks=20):
    """Make the element/candidate budget explicit and fingerprintable."""
    elements=elements if elements is not None else os.environ.get("WORKFLOW_ELEMENTS","CHNO")
    symbols=re.findall(r"[A-Z][a-z]?",elements)
    if not symbols or "".join(symbols)!=elements or len(set(symbols))!=len(symbols) or any(e not in calc.MASSES for e in symbols):
        raise ValueError("WORKFLOW_ELEMENTS必须是不重复的受支持元素符号，例如CHNO或CHNOPS")
    max_formulas=int(max_formulas if max_formulas is not None else os.environ.get("WORKFLOW_MAX_FORMULAS","12"))
    if not 1<=max_formulas<=128 or max_peaks<1:
        raise ValueError("分子式保留预算须为1～128，峰计算预算须为正数")
    return dict(elements=elements,max_formulas=max_formulas,max_peaks=max_peaks)


def fragment_formulas(peaks, parents, charge, ppm_tol=20.0):
    from .spectrum_evidence import FRAGMENT_STRICT_PPM, FRAGMENT_SEARCH_PPM
    if not 0 < ppm_tol <= FRAGMENT_SEARCH_PPM:
        raise ValueError("碎片搜索容差须大于0且不超过已迁移的20ppm窗口")
    rows = []
    elements = sorted({e for f in parents for e in formula_counts(f)})
    for peak_id, mz in peaks:
        # Ion mass = neutral-atom sum minus charge * electron mass.
        atom_mass = mz + charge * 0.000548580
        hits = calc._cf.enumerate_formulas(atom_mass, elements=elements, ppm_tol=ppm_tol,
                                           max_atoms=60, min_dbe=-2, max_dbe=50)
        for parent in parents:
            bounds = formula_counts(parent)
            bounds["H"] = bounds.get("H", 0) + max(0, charge)
            admissible = [h for h in hits if all(n <= bounds.get(e, 0) for e, n in h["counts"].items())]
            for hit in admissible[:3]:
                theoretical = calc._cf.calc_exact_mass(hit["counts"]) - charge * 0.000548580
                error = abs(mz - theoretical) / theoretical * 1e6
                if error > ppm_tol:
                    continue
                rows.append(dict(peak_id=peak_id, parent_formula=parent, ion_formula=format_formula(hit["counts"]),
                                 charge=charge, theoretical_mz=theoretical, ppm_abs=error,
                                 search_tolerance_ppm=ppm_tol,
                                 mass_match_tier="strict" if error <= FRAGMENT_STRICT_PPM else "expanded"))
    return {"rows": rows, "max_candidates_per_peak_and_formula": 3,
            "search_tolerance_ppm": ppm_tol, "strict_tolerance_ppm": FRAGMENT_STRICT_PPM,
            "mass_convention": "ion_mz=neutral_atom_mass-charge*electron_mass"}


def loss_batch(peaks, precursor_mz, tolerance_mda=5.0):
    sources = [(None, precursor_mz)] + list(peaks)
    rows = []
    for source_id, mz in sources:
        for target_id, target in peaks:
            if mz > target and source_id != target_id:
                delta = mz - target
                data = json.loads(calc.match_neutral_loss(delta, tolerance_mda))
                rows.append(dict(from_peak_id=source_id, to_peak_id=target_id, delta_da=delta, matches=data["matches"]))
    return {"rows": rows, "tolerance_mda": tolerance_mda}


def composition_check(core_formula, modifications, target_formula):
    counts = formula_counts(core_formula)
    for modification in modifications:
        for delta in modification["element_deltas"]:
            e = delta["element"]
            counts[e] = counts.get(e, 0) + delta["count"] * modification["count"]
    valid = all(n >= 0 for n in counts.values())
    counts = {e: n for e, n in counts.items() if n}
    return {"matches": valid and counts == formula_counts(target_formula),
            "computed_formula": format_formula(counts) if valid else None, "target_formula": target_formula}


def search_spectral_library(precursor_mz, adduct, peaks, sources, formulas=()):
    """Same backend as the legacy retrieval_agent tool, with a saved source snapshot."""
    return library.search_library(precursor_mz, adduct, peaks, sources, formulas)


def retrieve_experience(query,keywords,configuration,stage):
    from ..llm.experience import retrieve_experience as retrieve
    return retrieve(query,keywords,configuration,stage)


def validate_structure(smiles, target_formula, stereo_supported=False, core_subtype=None,
                       core_smiles=None, core_formula=None, modifications=None):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        from ..assembly.structure_repair import parse_diagnostics
        diagnostics=parse_diagnostics(smiles)
        return {"smiles_valid": False, "formula_match": False, "computed_formula": None, "smiles": smiles,
                "target_formula":target_formula,"parse_diagnostics":diagnostics,"validation_issues":diagnostics}
    stereo_removed = False
    if not stereo_supported:
        stereo_removed = any(a.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED for a in mol.GetAtoms()) or any(
            b.GetStereo() != Chem.BondStereo.STEREONONE for b in mol.GetBonds())
        Chem.RemoveStereochemistry(mol)
    actual = rdMolDescriptors.CalcMolFormula(mol)
    scope_ok=(len(Chem.GetMolFrags(mol))==1 and Chem.GetFormalCharge(mol)==0
              and not any(a.GetNumRadicalElectrons() for a in mol.GetAtoms()))
    try:
        matches = formula_counts(actual) == formula_counts(target_formula)
    except ValueError:
        matches = False
    try:
        actual_counts, target_counts = formula_counts(actual), formula_counts(target_formula)
        delta = {e:actual_counts.get(e,0)-target_counts.get(e,0) for e in set(actual_counts)|set(target_counts)
                 if actual_counts.get(e,0)!=target_counts.get(e,0)}
    except ValueError:
        delta = None
    core_match = "not_run"
    core=None
    if core_subtype or core_smiles:
        from .analysis_tools import CORE_SMILES
        # Known classes keep their registered topology. A model cannot replace
        # that topology by supplying an easier substructure query.
        query = CORE_SMILES.get(core_subtype) or core_smiles
        core = Chem.MolFromSmiles(query) if query else None
        if core is not None:
            if len(Chem.GetMolFrags(core)) != 1 or Chem.GetFormalCharge(core) or any(a.GetNumRadicalElectrons() for a in core.GetAtoms()):
                core = None
            elif core_formula and formula_counts(rdMolDescriptors.CalcMolFormula(core)) != formula_counts(core_formula):
                core = None
        core_match = ("pass" if mol.HasSubstructMatch(core) else "fail") if core is not None else "unknown"
    from ..assembly.structure_features import characterize
    canonical_smiles=Chem.MolToSmiles(mol)
    features=characterize(Chem.MolFromSmiles(canonical_smiles),core,modifications)
    result={"smiles_valid": True, "formula_match": matches, "computed_formula": actual,
            "target_formula": target_formula, "actual_minus_target_elements": delta,
            "core_subtype": core_subtype, "core_match": core_match,
            "molecule_scope":"pass" if scope_ok else "fail",
            "molecule_scope_reason":"结构候选按单一连通、中性闭壳层分子交付；合法SMILES不等于满足此范围",
            "smiles": canonical_smiles, "stereo_removed": stereo_removed,"structure_features":features}
    from ..assembly.structure_repair import validation_issues
    result["validation_issues"]=validation_issues(result)
    return result


TOOLS = {f.__name__: f for f in (calc.enumerate_formulas, calc.calc_exact_mass, calc.calc_ppm,
         calc.calc_isotope_pattern, calc.find_complementary_ions, fragment_formulas, loss_batch,
         composition_check, validate_structure, search_spectral_library,retrieve_experience)}


class ToolRunner:
    def __init__(self, *, emit=None, cancelled=None, persist=None):
        self.emit = emit or (lambda *args: None)
        self.cancelled = cancelled or (lambda: False)
        self.cache, self.records, self.evidence = {}, [], []
        self.persist=persist or (lambda:None)
        self.attempt_id=None
        self.call_index=0
        self.stage=None
        self._audit_evidence = AuditEvidenceStore()
        self._audit_digests = {}
        _orch = Path(__file__).resolve().parents[1]
        paths = {Path(__file__), Path(calc.__file__), *Path(calc._SCRIPTS).glob("*.py"),
                 *(Path(inspect.getfile(function)) for function in TOOLS.values()),
                 _orch / "llm" / "protocol.py", Path(calc.__file__).with_name("scoring_tables.json")}
        paths.add(_orch / "llm" / "context_policy.py")
        paths.add(_orch / "assembly" / "structure_features.py")
        paths.add(_orch / "assembly" / "structure_repair.py")
        paths.add(_orch / "spectrum" / "peak_evidence.py")
        paths.add(_orch / "spectrum" / "fragment_paths.py")
        paths.add(_orch / "spectrum" / "fragment_search_bounds.py")
        paths.add(_orch / "spectrum" / "fragment_search_topology.py")
        paths.add(_orch / "spectrum" / "spectrum_evidence.py")
        paths.add(_orch / "spectrum" / "input_checks.py")
        paths.add(_orch / "spectrum" / "precursors.py")
        paths.add(_orch / "spectrum" / "peak_coverage.py")
        paths.add(_orch / "kg" / "rule_checks.py")
        paths.add(_orch / "core" / "audit_evidence.py")
        paths.add(_library_path)
        paths.add(_orch / "llm" / "experience.py")
        paths.update(_tool_path.with_name(name) for name in ("memory_store.py","memory.py","semantic_memory.py","terminal_binding.py"))
        self.version = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(paths))).hexdigest()

    def begin_attempt(self,attempt_id):
        self.attempt_id=attempt_id
        self.call_index=0
        self.stage=None
        if attempt_id:
            parts=attempt_id.rsplit(":",2)
            if len(parts)==3 and parts[1] in {s.value for s in Stage}:self.stage=Stage(parts[1])

    def restore(self,records):
        cache, evidence = {}, []
        audit_evidence, audit_digests = AuditEvidenceStore(), {}
        for record in records:
            name = record["tool"]
            if name == AUDIT_TOOL:
                arguments, snapshots = audit_evidence.load_record(record)
                canonical = record.get("arguments_sha256") if record.get("version") == self.version else None
                if canonical is None:
                    canonical = audit_arguments_digest(arguments, {f: s.digest for f, s in snapshots.items()}, self.version)
                audit_digests[record["call_id"]] = canonical
            if record.get("status")!="success":continue
            if record.get("version")!=self.version:raise ValueError("工具版本变化，不能复用旧运行的计算结果")
            if name != AUDIT_TOOL:
                canonical=json.dumps(record["arguments"],sort_keys=True,ensure_ascii=False,default=str)
            cache[(name,canonical,self.version)]=(record["output"],record["source_call_id"])
            evidence.append(Evidence(evidence_id=record["call_id"],kind="tool",
                reference=f"tool_calls.json#{record['call_id']}",description=name))
        self.records, self.cache, self.evidence = records, cache, evidence
        self._audit_evidence, self._audit_digests = audit_evidence, audit_digests

    def check_cancelled(self):
        if self.cancelled():
            raise WorkflowInterrupted("用户中止 workflow")

    def call_peak_audit(self, *, peaks, fragments, paths, formula_losses, loss_observations, **arguments):
        self.check_cancelled()
        snapshots = self._audit_evidence.from_models(peaks=peaks, fragments=fragments, paths=paths,
            formula_losses=formula_losses, loss_observations=loss_observations)
        return self.call(AUDIT_TOOL, **arguments, **snapshots)

    def call(self, name, **arguments):
        self.check_cancelled()
        if self.stage is not None and name not in STAGE_TOOLS[self.stage]:
            raise PermissionError(f"{self.stage.value}不允许调用工具{name}")
        function = TOOLS[name]
        bound = inspect.signature(function).bind(**arguments)
        bound.apply_defaults()
        tool_arguments = record_arguments = dict(bound.arguments)
        snapshots, metadata = {}, {}
        if name == AUDIT_TOOL:
            record_arguments, snapshots = self._audit_evidence.split(tool_arguments)
            references = {field: snapshot.digest for field, snapshot in snapshots.items()}
            canonical = audit_arguments_digest(record_arguments, references, self.version)
            tool_arguments = {**record_arguments, **snapshots}
        else:
            canonical = json.dumps(tool_arguments, sort_keys=True, ensure_ascii=False, default=str)
        self.call_index+=1
        invocation=f"{self.attempt_id}:{self.call_index}" if self.attempt_id else None
        previous=next((r for r in reversed(self.records) if invocation and r.get("invocation")==invocation),None)
        if previous:
            if previous["tool"]!=name:
                raise RuntimeError("恢复后的工具调用顺序或参数与已记录调用不一致")
            prior_key = (self._audit_digests[previous["call_id"]] if name == AUDIT_TOOL else
                         json.dumps(previous["arguments"], sort_keys=True, ensure_ascii=False, default=str))
            if prior_key != canonical:
                raise RuntimeError("恢复后的工具调用顺序或参数与已记录调用不一致")
            if previous["status"]=="success":
                previous["replay_count"]=previous.get("replay_count",0)+1
                self.persist()
                self.emit("tool_result",dict(tool_name=name,content="复用中断节点已完成的工具调用 "+previous["call_id"],replayed=True))
                return previous["output"],next(e for e in self.evidence if e.evidence_id==previous["call_id"])
        key = (name, canonical, self.version)
        call_id = f"call-{len(self.records) + 1:04d}"
        cached = self.cache.get(key)
        event_arguments = record_arguments
        if snapshots:
            metadata = self._audit_evidence.record_fields(snapshots, canonical)
            event_arguments = {**record_arguments, "argument_snapshot_refs": metadata["argument_snapshot_refs"],
                               "source_reference": f"tool_calls.json#{call_id}"}
        self.emit("tool_call", {"tool_name": name, "tool_args": event_arguments, "cache_hit": cached is not None})
        started = time.monotonic()
        try:
            if cached is None:
                output = function(**tool_arguments)
                data = json.loads(output) if isinstance(output, str) else output
                self.cache[key] = (data, call_id)
            else:
                data = cached[0]
            record = dict(call_id=call_id, tool=name, arguments=record_arguments, output=data,
                          status="success", cache_hit=cached is not None, source_call_id=cached[1] if cached else call_id,
                          elapsed_sec=time.monotonic() - started, version=self.version)
            record["invocation"]=invocation
            record["stage"]=self.stage.value if self.stage else None
        except Exception as exc:
            record = dict(call_id=call_id, tool=name, arguments=record_arguments,
                          status="error", error_type=type(exc).__name__, error=str(exc),invocation=invocation,version=self.version,
                          stage=self.stage.value if self.stage else None)
            self._append_record(record, metadata, snapshots)
            self.persist()
            self.emit("tool_result", {"tool_name": name, "content": f"{type(exc).__name__}: {exc}"})
            raise
        self._append_record(record, metadata, snapshots)
        evidence = Evidence(evidence_id=call_id, kind="tool", reference=f"tool_calls.json#{call_id}", description=name)
        self.evidence.append(evidence)
        self.persist()
        self.emit("tool_result", {"tool_name": name, "content": json.dumps(data, ensure_ascii=False, default=str),
                                  "cache_hit": cached is not None})
        self.check_cancelled()
        return data, evidence

    def _append_record(self, record, metadata, snapshots):
        record.update(metadata)
        self.records.append(record)
        if snapshots:
            self._audit_evidence.mark_recorded(snapshots)
            self._audit_digests[record["call_id"]] = metadata["arguments_sha256"]


class FactCardBuilder:
    def __init__(self, runner, *, elements="CHNO", ppm_tol=5.0, fragment_ppm_tol=20.0, max_formulas=12, max_peaks=20):
        self.runner, self.elements, self.ppm_tol = runner, elements, ppm_tol
        self.fragment_ppm_tol = fragment_ppm_tol
        self.max_formulas, self.max_peaks = max_formulas, max_peaks

    def __call__(self, state):
        from .precursors import mass_hypotheses
        spectrum = state.spectrum
        shifts = {**calc.ADDUCTS_POS, **calc.ADDUCTS_NEG}
        if spectrum.declared_adduct not in shifts or spectrum.precursor_mz is None:
            raise ValueError("当前需要明确且受支持的单电荷加合物与质量字段")
        cards = [self._build_hypothesis(state, h) for h in mass_hypotheses(spectrum, shifts)]
        if len(cards) == 1:
            return FactsResult(attempt_id=state.current_attempt_id, status="partial", fact_card=cards[0])
        first = cards[0]
        updates = {field: tuple(item for card in cards for item in getattr(card, field)) for field in (
            "precursor_hypotheses", "formula_candidates", "fragment_formula_candidates", "neutral_losses",
            "complementary_ions", "isotope_predicted", "fragment_computations", "formula_loss_candidates", "formula_searches")}
        updates["evidence"] = tuple(self.runner.evidence)
        searches = [c.formula_search for c in cards]
        omitted = [o for s in searches for o in s.omitted]
        retained = sum(s.retained_count for s in searches)
        updates["formula_search"] = FormulaSearch(**{**first.formula_search.model_dump(),
            "max_retained":sum(s.max_retained for s in searches), "total_found":sum(s.total_found for s in searches),
            "retained_count":retained,
            "omitted":tuple(o.model_copy(update={"rank":retained+i}) for i,o in enumerate(omitted,1)),
            "evidence_refs":tuple(e for s in searches for e in s.evidence_refs)})
        computed = {p for c in cards for p in c.coverage.computed_peak_ids}
        updates["coverage"] = PeakCoverage(computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks if p.peak_id in computed),
            not_computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks if p.peak_id not in computed),
            reason="各质量假设计算峰的并集；逐公式的实际计算状态见fragment_computations")
        refs = tuple(e for c in cards for e in c.complementary_search.evidence_refs)
        updates["complementary_search"] = ComplementarySearch(status="available" if updates["complementary_ions"] else
            "no_match" if refs else first.complementary_search.status,
            reason="按各前体假设分别搜索；候选绑定precursor_hypothesis_id，不混用质量约定", evidence_refs=refs)
        updates["formula_loss_search"] = FormulaLossSearch(status="available" if updates["formula_loss_candidates"] else
            "no_match" if any(c.formula_loss_search.status.value=="no_match" for c in cards) else first.formula_loss_search.status,
            reason="各质量假设分别计算；组成差量不确认机制、位置或质量约定",
            evidence_refs=tuple(e for c in cards for e in c.formula_loss_search.evidence_refs))
        edges = tuple(e for c in cards for e in c.basic_peak_relationships.edges)
        updates["basic_peak_relationships"] = BasicPeakRelationships(status="available" if edges else first.basic_peak_relationships.status,
            edges=edges, scope="各质量假设的基础连接图并集；边及组成候选仍绑定原始观测与母式",
            evidence_refs=tuple(e for c in cards for e in c.basic_peak_relationships.evidence_refs))
        updates["missing_fields"] = first.missing_fields + (MissingField(field="mass_convention",
            reason="parentmass含义未明确，已分别计算离子m/z和中性质量假设；候选支持不等于前体身份确证"),)
        card = FactCard.model_validate({**first.model_dump(), **updates})
        return FactsResult(attempt_id=state.current_attempt_id, status="partial", fact_card=card)

    def _build_hypothesis(self, state, hypothesis):
        spectrum = state.spectrum
        adduct = spectrum.declared_adduct
        shifts = {**calc.ADDUCTS_POS, **calc.ADDUCTS_NEG}
        if adduct not in shifts or spectrum.precursor_mz is None:
            raise ValueError("当前需要明确且受支持的单电荷加合物与前体m/z")
        precursor = float(hypothesis["mz"])
        neutral_mass = float(hypothesis["neutral_mass"])
        hid = hypothesis["hypothesis_id"]
        prefix = "" if hid == "h1" else hid + "-"
        data, enum_ev = self.runner.call("enumerate_formulas", neutral_mass=neutral_mass,
                                        ppm_tol=self.ppm_tol, elements=self.elements, max_atoms=40, min_dbe=-2, max_dbe=50)
        formulas, patterns = [], []
        for index, hit in enumerate(data["candidates"][:self.max_formulas], 1):
            formula = hit["formula"]
            ppm, ppm_ev = self.runner.call("calc_ppm", measured_mz=precursor, formula=formula, adduct=adduct)
            isotopes, isotope_ev = self.runner.call("calc_isotope_pattern", formula=formula, top=3)
            cid = f"{prefix}f{index}"
            formulas.append(FormulaCandidate(candidate_id=cid, precursor_hypothesis_id=hid, formula=formula,
                                              exact_mass=hit["exact_mass"], dbe=hit["dbe"], ppm_abs=ppm["ppm"],
                                              neutral_ppm_abs=hit["ppm"], theoretical_precursor_mz=ppm["theoretical_mz"],
                                              evidence_refs=(enum_ev.evidence_id, ppm_ev.evidence_id)))
            patterns.append(PredictedIsotopes(formula_candidate_id=cid,
                peaks=tuple(IsotopePeak(offset_da=m, relative_abundance_pct=Decimal(str(a))*100) for m, a in isotopes["peaks"]),
                evidence_refs=(isotope_ev.evidence_id,)))
        eligible = sorted((p for p in spectrum.peaks if float(p.mz) < precursor - .01),
                          key=lambda p: p.raw_intensity, reverse=True)
        # Keep every strong peak and weak diagnostic matches in addition to top-N.
        # Diagnostic tables select evidence to inspect; they never identify a compound.
        diagnostic_masses = {v["mz"] for table in calc._SCORING_TABLES.values()
            for channel, entries in table.get("channels", {}).items()
            if calc._channel_polarity(channel) == ("-" if adduct.endswith("-") else "+")
            and not calc._MOTHER_CHANNEL_RE.match(channel) for v in entries.values()}
        mandatory = [p for p in eligible if p.relative_intensity_pct > 3]
        from .spectrum_evidence import CHANNEL_PPM, CHANNEL_FLOOR_MDA
        diagnostic = [p for p in eligible if any(abs(float(p.mz)-mz)*1000 <= max(CHANNEL_FLOOR_MDA, CHANNEL_PPM*mz/1000)
                                                for mz in diagnostic_masses)]
        chosen = {p.peak_id for p in mandatory + eligible[:self.max_peaks] + diagnostic}
        # Bounded weak-peak additions; strong peaks are never dropped by the cap.
        selected = mandatory + [p for p in eligible if p.peak_id in chosen and p not in mandatory][:max(0, 80-len(mandatory))]
        peaks = [(p.peak_id, float(p.mz)) for p in selected]
        fragments, losses, complements = [], [], []
        fragment_evidence=()
        complementary_search=ComplementarySearch(status="unavailable",reason="旧互补搜索仅适用于声明的[M+H]+；其他离子类型不作反证")
        if adduct == "[M+H]+":
            complementary_search=ComplementarySearch(status="not_run",reason="尚无可计算峰或母分子式候选")
        if peaks and formulas:
            charge = -1 if adduct.endswith("-") else 1
            annotated, frag_ev = self.runner.call("fragment_formulas", peaks=peaks,
                parents=[f.formula for f in formulas], charge=charge, ppm_tol=self.fragment_ppm_tol)
            fragment_evidence=(frag_ev.evidence_id,)
            formula_ids = {f.formula: f.candidate_id for f in formulas}
            fragments = [FragmentFormulaCandidate(candidate_id=f"{prefix}ff{i}", formula_candidate_id=formula_ids[row["parent_formula"]],
                         peak_id=row["peak_id"], ion_formula=row["ion_formula"], charge=charge,
                         ppm_abs=row["ppm_abs"], theoretical_mz=row["theoretical_mz"],
                         search_tolerance_ppm=row["search_tolerance_ppm"], mass_match_tier=row["mass_match_tier"],
                         evidence_refs=(frag_ev.evidence_id,))
                         for i, row in enumerate(annotated["rows"], 1)]
            batch, loss_ev = self.runner.call("loss_batch", peaks=peaks, precursor_mz=precursor)
            losses = [NeutralLossObservation(observation_id=f"{prefix}loss{i}", precursor_hypothesis_id=hid,
                       from_peak_id=row["from_peak_id"], to_peak_id=row["to_peak_id"], delta_da=row["delta_da"], tolerance_mda=5,
                       match_status="available" if row["matches"] else "no_match",
                       matches=tuple(LossMatch(formula=m["formula"], exact_mass=m["exact"], error_mda=m["error_mDa"],
                                               rule_ref=m["source"]) for m in row["matches"]), evidence_refs=(loss_ev.evidence_id,))
                      for i, row in enumerate(batch["rows"], 1)]
            # Legacy complementary-ion rules assume protonated positive ions.
            if adduct == "[M+H]+":
                pairs, pair_ev = self.runner.call("find_complementary_ions", precursor_mz=precursor,
                    fragments=",".join(str(mz) for _, mz in peaks), tolerance_da=.01)
                ids = {mz: pid for pid, mz in peaks}
                for group in ("complementary_ions", "direct_cleavage"):
                    for row in pairs.get(group, []):
                        complements.append(ComplementaryIonCandidate(candidate_id=f"{prefix}pair{len(complements)+1}",
                            precursor_hypothesis_id=hid, peak_ids=(ids[row["mz_a"]], ids[row["mz_b"]]),
                            mass_convention=f"legacy_nominal_precursor_plus_or_minus_1:{group}", target_mass=row["target"],
                            measured_sum=row["sum"], error_da=row["error"], tolerance_da=.01, evidence_refs=(pair_ev.evidence_id,)))
                complementary_search=ComplementarySearch(status="available" if complements else "no_match",
                    reason="已按旧前体±1质量和约定搜索选中峰；命中只是关系候选，不是机理确认",evidence_refs=(pair_ev.evidence_id,))
        derived,derived_ev=self.runner.call("formula_loss_candidates",
            formulas=[f.model_dump(mode="json") for f in formulas],
            fragments=[f.model_dump(mode="json") for f in fragments],
            losses=[n.model_dump(mode="json") for n in losses],adduct=adduct)
        formula_losses=tuple(FormulaLossCandidate(**row,evidence_refs=(derived_ev.evidence_id,)) for row in derived["rows"])
        basic,basic_ev=self.runner.call("basic_peak_relationships",losses=[n.model_dump(mode="json") for n in losses],
            formula_losses=[c.model_dump(mode="json") for c in formula_losses])
        computed = {p.peak_id for p in selected} if formulas else set()
        has_ms1 = bool(re.search(r"(?im)^MSLEVEL\s*=\s*1\s*$", spectrum.raw_text or ""))
        missing = [MissingField(field="isotope_observed", reason=(
                       "输入含MS1块，但尚未实现前体同位素包络归属，不作实测核对" if has_ms1 else
                       "未提供可归属的实测同位素包络；理论模式不作实测核对")),
                   MissingField(field="search_scope", reason=f"元素范围{self.elements}；每个质量假设保留质量排序前{self.max_formulas}个公式；非全元素唯一性证明")]
        matches={}
        for f in fragments:matches.setdefault((f.peak_id,f.formula_candidate_id),[]).append(f.candidate_id)
        computations=tuple(FragmentComputation(peak_id=p.peak_id,formula_candidate_id=f.candidate_id,
            status="available" if matches.get((p.peak_id,f.candidate_id)) else "no_match" if p.peak_id in computed else "not_run",
            candidate_ids=tuple(matches.get((p.peak_id,f.candidate_id),())),
            reason="已执行当前母式约束下的单电荷碎片式搜索" if p.peak_id in computed else
                "前体附近/高于前体的峰不作碎片式搜索" if float(p.mz)>=precursor-.01 else "未纳入本次计算峰选择；原峰保留",
            evidence_refs=fragment_evidence if p.peak_id in computed else ()) for p in spectrum.peaks for f in formulas)
        search=FormulaSearch(elements=self.elements,ppm_tolerance=self.ppm_tol,max_atoms_per_element=40,
            min_dbe=-2,max_dbe=50,max_retained=self.max_formulas,total_found=len(data["candidates"]),retained_count=len(formulas),
            omitted=tuple(OmittedFormula(formula=h["formula"],rank=i,neutral_ppm_abs=h["ppm"],
                reason="达到当前假设候选数量上限；按中性质量ppm排序截断，未作化学否决", precursor_hypothesis_id=hid)
                for i,h in enumerate(data["candidates"][self.max_formulas:],self.max_formulas+1)),evidence_refs=(enum_ev.evidence_id,))
        input_fields=tuple(InputFieldRecord(field=field,value=None if value is None else str(value),
            source="missing" if value is None else source,reason=reason) for field,value,source,reason in (
                ("precursor_mz",spectrum.precursor_mz,"user_declared",f"保留原始{spectrum.mass_field}，质量约定={spectrum.mass_convention}；各假设m/z另行记录"),
                ("adduct",adduct,"user_declared","输入假设，未独立确认"),
                ("charge",1 if adduct.endswith("+") else -1,"computed_from_adduct","按受支持单电荷加合物换算"),
                ("polarity","positive" if adduct.endswith("+") else "negative","computed_from_adduct","来自加合物符号，不是实测确认"),
                ("collision_energy",spectrum.collision_energy_description,"user_declared","保留描述；未建立逐峰分能量记录"),
                ("instrument",spectrum.instrument,"user_declared","未提供时保持缺失")))
        card = FactCard(schema_version="0.3",fact_card_id=f"{state.run_id}:facts", input_hash=state.input_hash, spectrum=spectrum,
            evidence=tuple(self.runner.evidence), precursor_hypotheses=(PrecursorHypothesis(**hypothesis,
                computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks if p.peak_id in computed),evidence_refs=(enum_ev.evidence_id,)),),
            formula_candidates=tuple(formulas), fragment_formula_candidates=tuple(fragments),
            neutral_losses=tuple(losses), complementary_ions=tuple(complements),
            isotope_observed=ObservedIsotopes(status="not_run" if has_ms1 else "missing_input"), isotope_predicted=tuple(patterns),
            input_fields=input_fields,formula_search=search,
            formula_searches=(HypothesisFormulaSearch(**search.model_dump(),precursor_hypothesis_id=hid),),
            fragment_computations=computations,complementary_search=complementary_search,
            formula_loss_candidates=formula_losses,
            formula_loss_search=FormulaLossSearch(status=derived["status"],reason=derived["scope"],evidence_refs=(derived_ev.evidence_id,)),
            basic_peak_relationships=BasicPeakRelationships(**basic,evidence_refs=(basic_ev.evidence_id,)),
            coverage=PeakCoverage(computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks if p.peak_id in computed),
                not_computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks if p.peak_id not in computed),
                reason=f"包含全部>3%强峰、强度前{self.max_peaks}峰及同极性弱诊断峰；弱峰补入上限使总数最多80，强峰不截断；其余峰保留"), missing_fields=tuple(missing))
        return card


from .analysis_tools import (
    evaluate_scaffold, formula_program_checks, formula_loss_candidates, basic_peak_relationships, fragment_relationships,
    modification_plan_check, peak_assignment_audit, scaffold_screen,
)
TOOLS.update({f.__name__: f for f in (evaluate_scaffold, formula_program_checks,
    formula_loss_candidates, basic_peak_relationships, fragment_relationships, modification_plan_check, peak_assignment_audit, scaffold_screen)})
from .family_review import family_review_check
TOOLS["family_review_check"]=family_review_check
from ..assembly.structure_assembly import structure_assembly_plan, assemble_structure
TOOLS.update(structure_assembly_plan=structure_assembly_plan, assemble_structure=assemble_structure)
from .formula_seeds import formula_review_seeds
TOOLS["formula_review_seeds"]=formula_review_seeds
