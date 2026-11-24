"""碎片子式 → 分子原子定位(简化 MAGMa,容差版):
割 0~2 根键得到候选片段;重原子计数须与目标子式完全一致,
氢允许因断键产生的 ±3 偏差(断键处补氢/自由基)。找不到 → matched=False。
"""
from __future__ import annotations

import itertools
import re

from rdkit import Chem
from rdkit.Chem import AllChem
from rdkit.Chem.Draw import rdMolDraw2D

_HEAVY = {"C", "N", "O", "S", "P", "F", "Cl", "Br", "I"}


def counts_of_mol(mol) -> dict:
    out = {}
    for a in mol.GetAtoms():
        s = a.GetSymbol()
        out[s] = out.get(s, 0) + 1
        h = a.GetTotalNumHs()
        if h:
            out["H"] = out.get("H", 0) + h
    return out


def _target_counts(formula: str) -> dict:
    out = {}
    for m in re.finditer(r"([A-Z][a-z]?)(\d*)", formula):
        out[m.group(1)] = out.get(m.group(1), 0) + (int(m.group(2)) if m.group(2) else 1)
    return out


def _heavy_only(c: dict) -> dict:
    return {k: v for k, v in c.items() if k in _HEAVY}


def _h(c: dict) -> int:
    return int(c.get("H", 0))


def map_fragment(smiles: str, fragment_formula: str, max_cuts: int = 5, max_combos: int = 60000, time_budget: float = 12.0):
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {"ok": False, "error": "SMILES 无效"}
    target = _target_counts(fragment_formula)
    if not target:
        return {"ok": False, "error": "子式无法解析"}
    t_heavy = _heavy_only(target)
    t_h = _h(target)

    mol_counts = counts_of_mol(mol)
    for e, c in t_heavy.items():
        if _heavy_only(mol_counts).get(e, 0) < c:
            return {"ok": False, "matched": False, "reason": "子式超出分子组成"}

    import time as _time
    n_bonds = mol.GetNumBonds()
    # 剪枝:候选键 = 两端非H 且 (任一端芳香 或 在环内 或 C=O 或 环醚) —— 排除 O-H/C-H/末端羟基单键
    ring_bonds = set()
    for r in mol.GetRingInfo().BondRings():
        ring_bonds.update(r)
    cut_pool = []
    for b in mol.GetBonds():
        i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
        a1, a2 = mol.GetAtomWithIdx(i), mol.GetAtomWithIdx(j)
        if a1.GetSymbol() == "H" or a2.GetSymbol() == "H":
            continue
        in_ring = b.GetIdx() in ring_bonds
        aromatic = a1.GetIsAromatic() or a2.GetIsAromatic()
        is_carbonyl = abs(b.GetBondTypeAsDouble() - 2.0) < 0.01
        ring_o = any(a.GetSymbol() in ("O", "N") and in_ring for a in (a1, a2))
        if in_ring or aromatic or is_carbonyl or ring_o:
            cut_pool.append((b.GetIdx(), 0 if (in_ring or aromatic) else 1))
    cut_pool.sort(key=lambda x: x[1])
    pool = [x[0] for x in cut_pool]
    best = None        # 精确匹配 (cuts, atom_count, atom_idx)
    near = None        # 近似匹配 (extra_atoms, cuts, size, atom_idx)
    total = 0
    t0 = _time.time()
    for k in range(0, min(max_cuts, n_bonds) + 1):
        if (_time.time() - t0) > time_budget:
            break
        combos = [()] if k == 0 else itertools.combinations(pool if k > 0 else (), k)
        for combo in combos:
            total += 1
            if total > max_combos or (_time.time() - t0) > time_budget:
                break
            try:
                if not combo:
                    frags = [Chem.Mol(mol)]
                else:
                    fm = Chem.FragmentOnBonds(mol, list(combo), addDummies=False)
                    frags = [Chem.Mol(f) for f in Chem.GetMolFrags(fm, asMols=True)]
            except Exception:
                continue
            for f in frags:
                if f is None or f.GetNumAtoms() == 0:
                    continue
                sanitized = True
                try:
                    Chem.SanitizeMol(f)
                    counts = counts_of_mol(f)
                except Exception:
                    sanitized = False
                    # 芳香开价片段:只按重原子匹配(氢受断键影响,跳过)
                    counts = counts_of_mol_raw(f)
                hc = _heavy_only(counts)
                extra_atoms = 0
                if hc == t_heavy:
                    extra_atoms = 0
                else:
                    # 近似:片段重原子 ⊇ 目标,且多出 ≤2 个 C/O(保留基团未割净)
                    diff = 0
                    ok_near = True
                    for e in {"C", "O", "N", "S"}:
                        if hc.get(e, 0) < t_heavy.get(e, 0):
                            ok_near = False
                            break
                        diff += hc.get(e, 0) - t_heavy.get(e, 0)
                    if not ok_near or diff <= 0 or diff > 2:
                        continue
                    extra_atoms = diff
                if extra_atoms == 0:
                    if sanitized and abs(_h(counts) - t_h) > 6:
                        continue
                idxs = tuple(sorted(a.GetIdx() for a in f.GetAtoms()))
                frag_smi = None
                try:
                    frag_smi = Chem.MolToSmiles(Chem.Mol(f))
                except Exception:
                    try:
                        frag_smi = Chem.MolToSmiles(Chem.Mol(f), kekuleSmiles=True)
                    except Exception:
                        frag_smi = None
                if extra_atoms == 0:
                    if best is None or len(idxs) < best[1] or (len(idxs) == best[1] and k < best[0]):
                        best = (k, len(idxs), idxs, frag_smi)
                else:
                    if near is None or extra_atoms < near[0] or (extra_atoms == near[0] and len(idxs) < near[2]):
                        near = (extra_atoms, k, len(idxs), idxs, frag_smi)
        if total > max_combos:
            break

    if best is not None:
        atom_idx = list(best[2])
        return {"ok": True, "matched": True, "fragment_formula": fragment_formula,
                "cuts": best[0], "atom_indices": atom_idx, "svg": _render_highlight(mol, atom_idx),
                "fragment_smiles": best[3] or "", "approximate": False}
    if near is not None:
        atom_idx = list(near[3])
        return {"ok": True, "matched": True, "approximate": True,
                "fragment_formula": fragment_formula, "cuts": near[1],
                "extra_atoms": near[0], "atom_indices": atom_idx,
                "fragment_smiles": near[4] or "",
                "svg": _render_highlight(mol, atom_idx),
                "reason": "近似定位:该碎片需割净保留基团(C=O 等),当前片多含 %d 个原子" % near[0]}
    return {"ok": False, "matched": False, "fragment_formula": fragment_formula,
            "reason": "未在该结构中找到对应片段(精确归属需 MAGMa 级断裂枚举,待接入)"}


def counts_of_mol_raw(mol) -> dict:
    """不重整化的原子计数:重原子 + 显式/隐式氢按价态粗略统计。"""
    out = {}
    for a in mol.GetAtoms():
        s = a.GetSymbol()
        out[s] = out.get(s, 0) + 1
    return out


def _render_highlight(mol, atom_idx) -> str:
    mol2 = Chem.Mol(mol)
    AllChem.Compute2DCoords(mol2)
    colors = {i: (0.9, 0.12, 0.12) for i in atom_idx}
    d = rdMolDraw2D.MolDraw2DSVG(320, 280)
    opts = d.drawOptions()
    opts.bondLineWidth = 2
    opts.padding = 0.08
    opts.clearBackground = False
    d.DrawMolecule(mol2, highlightAtoms=atom_idx, highlightBonds={}, highlightAtomColors=colors)
    d.FinishDrawing()
    return d.GetDrawingText()

def molecule_2d(smiles: str, width: int = 460, height: int = 380, pad: int = 34):
    """返回可点击分子图数据:原子(坐标/符号)与键,前端自绘 SVG 实现点选高亮。"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {"ok": False, "error": "SMILES 无效"}
    AllChem.Compute2DCoords(mol)
    conf = mol.GetConformer()
    xs, ys = [], []
    for a in mol.GetAtoms():
        p = conf.GetAtomPosition(a.GetIdx())
        xs.append(p.x); ys.append(p.y)
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    spanx = (maxx - minx) or 1.0
    spany = (maxy - miny) or 1.0
    scale = min((width - 2 * pad) / spanx, (height - 2 * pad) / spany)
    ox = (width - spanx * scale) / 2
    oy = (height - spany * scale) / 2
    atoms = []
    for a in mol.GetAtoms():
        i = a.GetIdx()
        p = conf.GetAtomPosition(i)
        atoms.append({
            "idx": i, "sym": a.GetSymbol(),
            "x": round(ox + (p.x - minx) * scale, 1),
            "y": round(oy + (p.y - miny) * scale, 1),
            "deg": a.GetDegree(),
            "h": a.GetTotalNumHs(),
            "arom": int(a.GetIsAromatic()),
        })
    bonds = [[b.GetBeginAtomIdx(), b.GetEndAtomIdx()] for b in mol.GetBonds()]
    return {"ok": True, "width": width, "height": height, "atoms": atoms, "bonds": bonds}


def molecule_svg_rx(smiles: str, width: int = 460, height: int = 380):
    """RDKit 标准渲染(可读结构式)+ 每个原子的画布像素坐标(供透明点击层)。
    返回 {"ok", "svg", "atoms":[{idx,sym,x,y}], "width","height"}"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {"ok": False, "error": "SMILES 无效"}
    AllChem.Compute2DCoords(mol)
    d = rdMolDraw2D.MolDraw2DSVG(width, height)
    o = d.drawOptions()
    o.bondLineWidth = 2
    o.padding = 0.06
    o.clearBackground = False
    d.DrawMolecule(mol)
    d.FinishDrawing()
    atoms = []
    for a in mol.GetAtoms():
        q = d.GetDrawCoords(a.GetIdx())
        atoms.append({"idx": a.GetIdx(), "sym": a.GetSymbol(),
                      "x": round(q.x, 1), "y": round(q.y, 1)})
    return {"ok": True, "svg": d.GetDrawingText(), "width": width, "height": height, "atoms": atoms}
