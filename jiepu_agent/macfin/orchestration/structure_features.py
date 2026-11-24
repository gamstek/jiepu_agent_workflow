"""Defined functional-group counts for proposed structures, not sample identity."""
from collections import Counter


DEFINITIONS={
    "hydroxy":"游离C-OH，排除羧酸/直接连C=O、C=S、C=N的OH；不包括醚氧和水",
    "methoxy":"C-O-CH3，以末端甲基碳去重；不等于甲氧基位点已确证",
    "methyl":"C-CH3，以末端甲基碳去重；复杂修饰中的甲基不自动算独立取代基",
    "carboxylic_hydroxy":"羧酸C(=O)-OH，单独记录，不并入hydroxy"}
PATTERNS={"hydroxy":("[O;X2;H1]-[#6;!$([#6]=[O,S,N])]",0),
    "methoxy":("[#6]-[O;X2]-[CH3;X4]",2),"methyl":("[CH3;X4]-[#6]",0),
    "carboxylic_hydroxy":("[O;X2;H1]-[C](=[O])",0)}


def group_counts(molecule):
    from rdkit import Chem
    atoms={name:sorted({match[index] for match in molecule.GetSubstructMatches(Chem.MolFromSmarts(pattern))})
           for name,(pattern,index) in PATTERNS.items()}
    return {name:len(ids) for name,ids in atoms.items()},atoms


def characterize(molecule,core,modifications):
    counts,atoms=group_counts(molecule)
    core_counts=group_counts(core)[0] if core is not None else None
    added=Counter()
    for m in modifications or ():
        name={"羟基":"hydroxy","甲氧基":"methoxy","甲基":"methyl"}.get(m["name"],m["name"])
        added[name]+=m["count"]
    simple=core_counts is not None and modifications is not None and set(added)<={"hydroxy","methoxy","methyl"}
    expected={name:core_counts[name]+added[name] for name in ("hydroxy","methoxy","methyl")} if simple else None
    conflicts=[f"{name}: expected={value}, actual={counts[name]}" for name,value in (expected or {}).items()
               if counts[name]!=value]
    status="fail" if conflicts else "pass" if simple else "unknown"
    return dict(version="1",counts=counts,atom_indices=atoms,definitions=DEFINITIONS,
        core_counts=core_counts,added_modifications=dict(added),expected_counts=expected,
        consistency_status=status,
        report_counts={name:counts[name] for name in expected if counts[name]} if simple and not conflicts else None,
        scope="当前候选规范化SMILES内的基团计数，原子索引对应其RDKit编号；不证明样品身份、位点证据或裂解机制。简单羟基/甲氧基/甲基增量才核对整体数量；糖基/没食子酰基等复杂修饰不混算其内部OH。",
        reasons=conflicts or (["母核自带基团加附加修饰与完整候选结构计数一致"] if simple else
            ["缺少可核对母核或存在复杂修饰；整体取代基数量保持未核对，基团实数仅作候选结构描述"]))


def count_text(features,modifications):
    """Machine-facing counts must not silently use core-relative increments."""
    if features is not None and features.report_counts is not None:
        return "; ".join(f"{count}×{name}" for name,count in features.report_counts.items()) or "无所列基团"
    added="; ".join(f"{m.count}×{m.name}" for m in modifications)
    return "整体数量未核对"+("（附加修饰："+added+"）" if added else "")
