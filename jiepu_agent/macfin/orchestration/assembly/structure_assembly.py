"""Preserve a checked core graph and attach simple substituents with RDKit.

Atom indices belong to this exact plan, not to a model-written SMILES. This is
candidate construction, not evidence that a substituent position is correct.
"""
import hashlib
import json
from collections import Counter
from math import comb


_FRAGMENTS = {"hydroxy": "O", "methoxy": "OC", "methyl": "C", "acetyl": "C(=O)C"}
_MODEL_EDITS = ("hydroxy", "methoxy", "methyl")
_POSITION_PREVIEWS = 24


def _core(core_subtype, core_smiles):
    from rdkit import Chem
    from ..spectrum.analysis_tools import CORE_SMILES
    return Chem.MolFromSmiles(CORE_SMILES.get(core_subtype) or core_smiles or "")


def _site_labels(mol, subtype):
    from rdkit import Chem
    from ..reporting.prediction_records import POSITION_CORES

    pattern = POSITION_CORES.get(subtype)
    if not pattern:
        return {}
    query = Chem.MolFromSmarts(pattern)
    labels = {}
    for atom, index in zip(query.GetAtoms(), mol.GetSubstructMatch(query)):
        number = atom.GetAtomMapNum()
        if number >= 200:
            labels[index] = str(number - 200)
        elif number >= 100:
            labels[index] = str(number - 100) + "'"
        elif 2 <= number <= 8:
            labels[index] = str(number)
    return labels


def structure_assembly_plan(core_subtype, core_smiles, core_formula, modifications):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    from ..spectrum.analysis_tools import MODIFICATIONS
    from ..spectrum.calculations import formula_counts

    mol = _core(core_subtype, core_smiles)
    names = Counter()
    for m in modifications:
        names[m["name"]] += m["count"]
    if (mol is None or not mol.GetNumAtoms() or not core_formula
            or len(Chem.GetMolFrags(mol)) != 1 or Chem.GetFormalCharge(mol)
            or any(a.GetNumRadicalElectrons() for a in mol.GetAtoms())):
        return dict(status="unavailable", reason="母核定义未通过单一中性闭壳层结构/分子式核对，不提供编辑入口")
    try:
        if formula_counts(rdMolDescriptors.CalcMolFormula(mol)) != formula_counts(core_formula):
            return dict(status="unavailable", reason="母核图与母核分子式不一致")
    except ValueError:
        return dict(status="unavailable", reason="母核分子式格式无效")

    sites = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() == 6 and a.GetIsAromatic() and a.GetTotalNumHs() == 1]
    program_supported = (set(names) <= _FRAGMENTS.keys() and sum(names.values()) <= len(sites)
        and all(m["count"] > 0 and (not m.get("element_deltas") or
            {d["element"]: d["count"] for d in m["element_deltas"] if d["count"]} == MODIFICATIONS[m["name"]][0])
            for m in modifications))
    supported = program_supported and bool(names) and set(names) <= set(_MODEL_EDITS)
    labels = _site_labels(mol, core_subtype)
    flavonoid_numbering = core_subtype not in ("chalcone", "dihydrochalcone")
    seed = dict(core_subtype=core_subtype, core_smiles=Chem.MolToSmiles(mol, canonical=False),
                core_formula=core_formula, expected_edits=dict(names))
    plan_id = "assembly-"+hashlib.sha256(json.dumps(seed, sort_keys=True).encode()).hexdigest()[:16]
    return dict(status="available" if supported else "unavailable", plan_id=plan_id, **seed,
        program_assembly_available=program_supported,
        sites=[dict(atom_index=i, position=labels.get(i),
                    region="B" if flavonoid_numbering and "'" in labels.get(i, "") else
                    "A" if flavonoid_numbering and labels.get(i) in {"5", "6", "7", "8"} else "unknown",
                    allowed_modifications=list(_MODEL_EDITS)) for i in sites],
        reason="模型选择母核原子上的修饰；程序添加原子和键并校验，不重写母核芳香环。位置为候选，非确证。" if supported else
               "模型编辑入口限芳香C-H上的羟基/甲氧基/甲基；其余方案走完整SMILES。程序另支持直接C-乙酰及无修饰母核。" if program_supported else
               "修饰类型、增量或可用芳香C-H位点超出程序组装范围，仍可提交完整SMILES。")


def assemble_structure(core_subtype, core_smiles, core_formula, modifications, plan_id, site_edits, program_selected=False):
    from rdkit import Chem
    plan = structure_assembly_plan(core_subtype, core_smiles, core_formula, modifications)
    available = plan.get("program_assembly_available") if program_selected else plan["status"] == "available"
    if not available or plan["plan_id"] != plan_id:
        return dict(status="rejected", reason="编辑计划不可用或plan_id不属于当前母核/修饰")
    counts = Counter(e["modification_name"] for e in site_edits)
    sites = [e["atom_index"] for e in site_edits]
    if (dict(counts) != plan["expected_edits"] or len(set(sites)) != len(sites)
            or not set(sites) <= {s["atom_index"] for s in plan["sites"]}):
        return dict(status="rejected", reason="修饰数量/种类、重复位点或原子索引不符合当前计划")
    try:
        result = _edited_core(_core(core_subtype, core_smiles), site_edits)
    except Exception as exc:
        return dict(status="rejected", reason="RDKit组装未通过："+str(exc)[:500])
    return dict(status="assembled", smiles=Chem.MolToSmiles(result), plan_id=plan_id,
                site_edits=site_edits, position_status="hypothesis_not_confirmed")


def _edited_core(core, site_edits):
    from rdkit import Chem
    edited = Chem.RWMol(core)
    for edit in site_edits:
        site = edit["atom_index"]
        atom = edited.GetAtomWithIdx(site)
        atom.SetNumExplicitHs(0)
        atom.SetNoImplicit(False)
        attachment = edited.GetNumAtoms()
        edited.InsertMol(Chem.MolFromSmiles(_FRAGMENTS[edit["modification_name"]]))
        edited.AddBond(site, attachment, Chem.BondType.SINGLE)
    result = edited.GetMol()
    Chem.SanitizeMol(result)
    return result


def _combination_at(sites, count, rank):
    """Select a ranked combination directly, without walking its predecessors."""
    chosen = []
    for index, site in enumerate(sites):
        if not count:
            break
        block_size = comb(len(sites) - index - 1, count - 1)
        if rank < block_size:
            chosen.append(site)
            count -= 1
        else:
            rank -= block_size
    return chosen


def matched_ring_trials(plan, edits, trials):
    """Check explicit ring counts only. Competing channels are alternatives."""
    if not trials:
        return []
    regions = {s["atom_index"]: s["region"] for s in plan["sites"]}
    if any(regions.get(e["atom_index"]) not in ("A", "B") for e in edits):
        return []
    counts = Counter(e["modification_name"] for e in edits if regions[e["atom_index"]] == "A")
    return [t for t in trials if t["a_ring"] and all(counts[k] == n for k, n in t["a_ring"].items())]


def _generic_placements(groups, available, fixed_edits):
    """Keep mixed-radix sampling for cores without the two-ring position map."""
    radices = []
    site_count = len(available)
    total = 1
    for _, count in groups:
        choices = comb(site_count, count)
        radices.append(choices)
        total *= choices
        site_count -= count
    sample_count = min(total, _POSITION_PREVIEWS)
    for i in range(sample_count):
        rank = i * (total - 1) // max(1, sample_count - 1)
        sites = available.copy()
        edits = list(fixed_edits)
        for (name, count), choices in zip(groups, radices):
            rank, group_rank = divmod(rank, choices)
            selected = _combination_at(sites, count, group_rank)
            edits.extend(dict(atom_index=site, modification_name=name) for site in selected)
            sites = [site for site in sites if site not in selected]
        yield edits, (), ()


def program_site_options(plan, core_smiles, *, existing_smiles=(), fixed_edits=(), ring_trials=(), limit=3,
                         kg_signals=(), target_formula=None, kg_audit=None, site_hints=(), excluded_graphs=()):
    """Sample bounded placements, then choose distinct graphs with diverse local environments.

    Fingerprint distances choose which hypotheses to inspect. They never score
    experimental support. Fixed edits come from independently checked sites.
    """
    from rdkit import Chem, DataStructs
    from rdkit.Chem import rdFingerprintGenerator
    from .site_search import site_placements

    if not plan.get("program_assembly_available") or limit < 1:
        return []
    available = [site["atom_index"] for site in plan["sites"]]
    remaining = Counter(plan["expected_edits"])
    for edit in fixed_edits:
        name, site = edit["modification_name"], edit["atom_index"]
        if site not in available or remaining[name] < 1:
            return []
        available.remove(site)
        remaining[name] -= 1
    groups = sorted((name, count) for name, count in remaining.items() if count)
    budget = (_POSITION_PREVIEWS if kg_signals and target_formula else
              min(_POSITION_PREVIEWS, max(8, limit * 3) + len(existing_smiles)))
    placements = site_placements(plan, fixed_edits, groups, ring_trials, site_hints, budget)
    mapped = placements is not None
    if not mapped:
        placements = _generic_placements(groups, available, fixed_edits)
    core = _core(plan["core_subtype"], core_smiles)
    generator = rdFingerprintGenerator.GetMorganGenerator(radius=2)
    existing = [mol for smiles in existing_smiles if (mol := Chem.MolFromSmiles(smiles)) is not None]
    seen = {Chem.MolToSmiles(mol) for mol in existing}
    anchors = [generator.GetFingerprint(mol) for mol in existing]
    previews = []
    for edits, priority, hints in placements:
        try:
            mol = _edited_core(core, edits)
        except (ValueError, RuntimeError):
            continue
        smiles = Chem.MolToSmiles(mol)
        # Exclude sibling graphs before spending an assembly tool call and
        # assigning its evidence ID. Siblings are not anchors for peak coverage.
        if smiles in seen or smiles in excluded_graphs:
            continue
        seen.add(smiles)
        previews.append((edits, generator.GetFingerprint(mol), smiles, priority, hints))

    # Try one compatible placement within the existing preview budget. Keep
    # the other hypotheses available if assembly or validation fails.
    options = []
    while previews and len(options) < limit:
        pool = range(len(previews))
        if mapped and not options:
            best = min(p[3] for p in previews)
            pool = [i for i in pool if previews[i][3] == best]
        elif ring_trials and not options:
            pool = [i for i in pool if matched_ring_trials(plan, previews[i][0], ring_trials)] or pool
        covered = {}
        if not options and kg_signals and target_formula:
            from ..scoring.structure_contrast import preview_coverage
            covered = preview_coverage([previews[i][2] for i in pool], existing_smiles, target_formula, kg_signals)
            if covered:
                pool = [i for i in pool if previews[i][2] in covered]
        if mapped and not options:
            index = pool[0]
        else:
            index = min(pool, key=lambda i: max(DataStructs.BulkTanimotoSimilarity(
                previews[i][1], anchors))) if anchors else pool[len(pool) // 2]
        edits, fingerprint, smiles, _, hints = previews.pop(index)
        if not options and (covered or hints) and kg_audit is not None:
            peak_ids = set(covered.get(smiles, ())) | {h["peak_id"] for h in hints}
            kg_audit.update(peak_ids=sorted(peak_ids), use="sampling_only")
            if hints:
                kg_audit["site_hints"] = hints
        options.append(edits)
        anchors.append(fingerprint)
    return options


def program_assembly(core_smiles, modifications):
    """Compatibility entry point for a single checked construction proposal."""
    from rdkit.Chem import rdMolDescriptors

    core = _core(None, core_smiles)
    formula = rdMolDescriptors.CalcMolFormula(core) if core is not None else None
    plan = structure_assembly_plan(None, core_smiles, formula, modifications)
    options = program_site_options(plan, core_smiles, limit=1)
    if not options:
        return dict(status="unavailable", reason=plan["reason"])
    built = assemble_structure(None, core_smiles, formula, modifications, plan["plan_id"], options[0], program_selected=True)
    return dict(built, positions=options[0])
