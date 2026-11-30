"""Preserve a checked core graph and attach simple substituents with RDKit.

Atom indices belong to this exact plan, not to a model-written SMILES. This is
candidate construction, not evidence that a substituent position is correct.
"""
import hashlib
import json
from collections import Counter


def _core(core_subtype, core_smiles):
    from rdkit import Chem
    from .analysis_tools import CORE_SMILES
    return Chem.MolFromSmiles(CORE_SMILES.get(core_subtype) or core_smiles or "")


def structure_assembly_plan(core_subtype, core_smiles, core_formula, modifications):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    mol = _core(core_subtype, core_smiles)
    names = Counter()
    for m in modifications:
        names[m["name"]] += m["count"]
    if (mol is None or not mol.GetNumAtoms() or not core_formula or rdMolDescriptors.CalcMolFormula(mol) != core_formula
            or len(Chem.GetMolFrags(mol)) != 1 or Chem.GetFormalCharge(mol)
            or any(a.GetNumRadicalElectrons() for a in mol.GetAtoms())):
        return dict(status="unavailable", reason="母核定义未通过单一中性闭壳层结构/分子式核对，不提供编辑入口")
    sites = [a.GetIdx() for a in mol.GetAtoms() if a.GetAtomicNum() == 6 and a.GetIsAromatic() and a.GetTotalNumHs() == 1]
    supported = bool(names) and set(names) <= {"hydroxy", "methoxy", "methyl"} and sum(names.values()) <= len(sites)
    # Numbering is mapped onto the registered core. No atom indices from an
    # alternative, possibly invalid proposal are used.
    labels = {}
    templates = {
        "flavone": "O=[c:4]1[cH:3][c:2](-[c:101]2[cH:102][cH:103][cH:104][cH:105][cH:106]2)[o:1][c:109]2[cH:8][cH:7][cH:6][cH:5][c:110]12",
        "flavonol": "O=[c:4]1[c:3](O)[c:2](-[c:101]2[cH:102][cH:103][cH:104][cH:105][cH:106]2)[o:1][c:109]2[cH:8][cH:7][cH:6][cH:5][c:110]12",
    }
    if core_subtype in templates:
        numbered = Chem.MolFromSmiles(templates[core_subtype])
        match = mol.GetSubstructMatch(numbered) if numbered is not None else ()
        for atom, idx in zip(numbered.GetAtoms() if numbered else (), match):
            n = atom.GetAtomMapNum()
            if n:
                labels[idx] = str(n-100)+"'" if 101 <= n <= 106 else str(n) if n < 100 else "8a" if n == 109 else "4a"
    seed = dict(core_subtype=core_subtype, core_smiles=Chem.MolToSmiles(mol, canonical=False),
                core_formula=core_formula, expected_edits=dict(names))
    plan_id = "assembly-"+hashlib.sha256(json.dumps(seed, sort_keys=True).encode()).hexdigest()[:16]
    return dict(status="available" if supported else "unavailable", plan_id=plan_id, **seed,
        sites=[dict(atom_index=i, position=labels.get(i), region="B" if "'" in labels.get(i, "") else
                    "A" if labels.get(i) in {"5", "6", "7", "8"} else "unknown",
                    allowed_modifications=["hydroxy", "methoxy", "methyl"]) for i in sites],
        reason="模型选择母核原子上的修饰；程序添加原子和键并校验，不重写母核芳香环。位置为候选，非确证。" if supported else
               "仅支持芳香C-H位点添加羟基/甲氧基/甲基；其他修饰继续使用完整SMILES路线，不自动替代。")


def assemble_structure(core_subtype, core_smiles, core_formula, modifications, plan_id, site_edits):
    from rdkit import Chem
    plan = structure_assembly_plan(core_subtype, core_smiles, core_formula, modifications)
    if plan["status"] != "available" or plan["plan_id"] != plan_id:
        return dict(status="rejected", reason="编辑计划不可用或plan_id不属于当前母核/修饰")
    counts = Counter(e["modification_name"] for e in site_edits)
    sites = [e["atom_index"] for e in site_edits]
    if (dict(counts) != plan["expected_edits"] or len(set(sites)) != len(sites)
            or not set(sites) <= {s["atom_index"] for s in plan["sites"]}):
        return dict(status="rejected", reason="修饰数量/种类、重复位点或原子索引不符合当前计划")
    mol = Chem.RWMol(_core(core_subtype, core_smiles))
    for edit in site_edits:
        name, site = edit["modification_name"], edit["atom_index"]
        atom = mol.GetAtomWithIdx(site)
        atom.SetNumExplicitHs(0); atom.SetNoImplicit(False)
        idx = mol.AddAtom(Chem.Atom("C" if name == "methyl" else "O"))
        mol.AddBond(site, idx, Chem.BondType.SINGLE)
        if name == "methoxy":
            carbon = mol.AddAtom(Chem.Atom("C"))
            mol.AddBond(idx, carbon, Chem.BondType.SINGLE)
    try:
        result = mol.GetMol()
        Chem.SanitizeMol(result)
    except Exception as exc:
        return dict(status="rejected", reason="RDKit组装未通过："+str(exc)[:500])
    return dict(status="assembled", smiles=Chem.MolToSmiles(result), plan_id=plan_id,
                site_edits=site_edits, position_status="hypothesis_not_confirmed")


def program_assembly(core_smiles, modifications):
    """Deterministic fallback after model assembly is exhausted.

    Registered substituent units are attached to aromatic C-H sites in atom
    order. The result is a position hypothesis, not a chemical validation.
    """
    from rdkit import Chem
    mol = Chem.MolFromSmiles(core_smiles or "")
    if (mol is None or not mol.GetNumAtoms() or len(Chem.GetMolFrags(mol)) != 1
            or Chem.GetFormalCharge(mol) or any(a.GetNumRadicalElectrons() for a in mol.GetAtoms())):
        return dict(status="unavailable", reason="母核定义未通过单一中性闭壳层结构核对")
    units = []
    for modification in modifications:
        name = modification.get("name"); count = int(modification.get("count") or 0)
        if name not in ("hydroxy", "methoxy", "methyl", "acetyl") or count < 1:
            return dict(status="unavailable", reason="存在未登记的取代类型，程序不猜测连接方式")
        units.extend([name] * count)
    sites = [a.GetIdx() for a in mol.GetAtoms()
             if a.GetAtomicNum() == 6 and a.GetIsAromatic() and a.GetTotalNumHs() == 1]
    if len(sites) < len(units):
        return dict(status="unavailable", reason="可取代芳香C-H位点不足")
    edited = Chem.RWMol(mol); positions = []
    for name, site in zip(units, sites):
        atom = edited.GetAtomWithIdx(site)
        atom.SetNumExplicitHs(0); atom.SetNoImplicit(False)
        if name == "hydroxy":
            oxygen = edited.AddAtom(Chem.Atom("O"))
            edited.AddBond(site, oxygen, Chem.BondType.SINGLE)
        elif name == "methoxy":
            oxygen = edited.AddAtom(Chem.Atom("O"))
            edited.AddBond(site, oxygen, Chem.BondType.SINGLE)
            carbon = edited.AddAtom(Chem.Atom("C"))
            edited.AddBond(oxygen, carbon, Chem.BondType.SINGLE)
        elif name == "methyl":
            carbon = edited.AddAtom(Chem.Atom("C"))
            edited.AddBond(site, carbon, Chem.BondType.SINGLE)
        else:  # acetyl: Ar-C(=O)-CH3, net C2H2O1 after replacing an aromatic H.
            carbon = edited.AddAtom(Chem.Atom("C"))
            edited.AddBond(site, carbon, Chem.BondType.SINGLE)
            oxygen = edited.AddAtom(Chem.Atom("O"))
            edited.AddBond(carbon, oxygen, Chem.BondType.DOUBLE)
            methyl = edited.AddAtom(Chem.Atom("C"))
            edited.AddBond(carbon, methyl, Chem.BondType.SINGLE)
        positions.append(dict(modification_name=name, atom_index=site))
    try:
        result = edited.GetMol()
        Chem.SanitizeMol(result)
    except Exception as exc:
        return dict(status="unavailable", reason="RDKit程序组装未通过："+str(exc)[:300])
    return dict(status="assembled", smiles=Chem.MolToSmiles(result), positions=positions,
                position_status="hypothesis_not_confirmed",
                reason="程序按已登记取代清单在芳香C-H位点确定性组装；位置为假设，非化学验证通过")
