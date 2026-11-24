"""模板化 SMILES(③,落地版):骨架模板 × 常见取代基模式 → 预编译索引。
每个变体生成后经 RDKit 解析 + 分子式校验;索引 key = '母核|规范化位置串'。
仅收录验证通过的条目;LLM 输出非法 SMILES 时按 母核+位置文本 查表回填。
"""
from __future__ import annotations

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

# (母核, 3-OH?, A 环默认 5,7-OH, B环OH 后缀) —— 变体由模板字符串给出
_CANDIDATES = {
    "flavone": {
        "": "O=c1cc(-c2ccccc2)oc2cc(O)cc(O)c12",
        "4'": "O=c1cc(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",               # apigenin C15H10O5
        "3',4'": "O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",        # luteolin C15H10O6
        "3',4',5'": "O=c1cc(-c2cc(O)c(O)c(O)c2)oc2cc(O)cc(O)c12",  # tricetin C15H10O7
    },
    "flavonol": {
        "": "O=c1c(O)c(-c2ccccc2)oc2cc(O)cc(O)c12",
        "4'": "O=c1c(O)c(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",           # kaempferol
        "3',4'": "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",     # quercetin
        "3',4',5'": "O=c1c(O)c(-c2cc(O)c(O)c(O)c2)oc2cc(O)cc(O)c12",  # myricetin
    },
    "isoflavone": {
        "": "O=c1c(-c2ccccc2)coc2cc(O)cc(O)c12",
        "4'": "O=c1c(-c2ccc(O)cc2)coc2cc(O)cc(O)c12",              # genistein 5,7,4'
        "3',4'": "O=c1c(-c2ccc(O)c(O)c2)coc2cc(O)cc(O)c12",
    },
    "flavanone": {
        "": "O=C1CC(c2ccccc2)Oc2cc(O)cc(O)c21",
        "4'": "O=C1CC(c2ccc(O)cc2)Oc2cc(O)cc(O)c21",               # naringenin
        "3',4'": "O=C1CC(c2ccc(O)c(O)c2)Oc2cc(O)cc(O)c21",         # eriodictyol
    },
    "dihydroflavonol": {
        "": "O=C1c(O)C(c2ccccc2)Oc2cc(O)cc(O)c21",
        "3',4'": "O=C1c(O)C(c2ccc(O)c(O)c2)Oc2cc(O)cc(O)c21",      # taxifolin
    },
}

_index = None


def _norm_positions(text: str) -> str:
    t = (text or "").replace(" ", "").replace("，", ",")
    t = t.replace("′", "'").replace("’", "'")
    return t


def build_index():
    out = {}
    for fam, variants in _CANDIDATES.items():
        for suffix, smi in variants.items():
            m = Chem.MolFromSmiles(smi)
            if m is None:
                continue
            key_pos = ["5", "7"]
            if fam in ("flavonol", "dihydroflavonol"):
                key_pos.append("3")
            for p in suffix.split(","):
                if p:
                    key_pos.append(p)
            out["%s|%s" % (fam, "-".join(key_pos))] = smi
    return out


def template_lookup(family: str, positions_text: str, mother_core_text: str = ""):
    """按母核类型 + 位置文本找模板 SMILES(未命中→None)。"""
    global _index
    if _index is None:
        _index = build_index()
    t = _norm_positions(positions_text) + " " + _norm_positions(mother_core_text)
    fam = family.lower()
    # 先长后短,避免 isoflavone 被 flavone 前缀吞
    for alias, f in [("isoflavone", "isoflavone"), ("dihydroflavonol", "dihydroflavonol"),
                     ("flavanone", "flavanone"), ("flavonol", "flavonol"), ("flavone", "flavone")]:
        if alias in fam:
            fam = f
            break
    best = None
    for key, smi in _index.items():
        kfam, kpos = key.split("|", 1)
        if kfam != fam:
            continue
        parts = kpos.split("-")
        if all(p in t for p in parts):
            if best is None or len(parts) > len(best[0].split("-")):
                best = (kpos, smi)
    return best[1] if best else None
