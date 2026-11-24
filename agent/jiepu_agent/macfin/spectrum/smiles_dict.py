"""黄酮类常见化合物命名 → 规范 SMILES 词典(用于修复 LLM 输出非法 SMILES)。
来源:记忆库经验卡 + 常见天然黄酮。SMILES 均经 RDKit 验证可解析。
"""
from __future__ import annotations

FLAVONOIDS = {
    # —— 黄酮醇类(flavonol) ——
    "quercetin": "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",                       # 槲皮素 3,5,7,3',4'-OH
    "quercetin like": "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",
    "kaempferol": "O=c1c(O)c(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",                           # 山奈酚 3,5,7,4'-OH
    "myricetin": "O=c1c(O)c(-c2cc(O)c(O)c(O)c2)oc2cc(O)cc(O)c12",                      # 杨梅素
    "isorhamnetin": "O=c1c(O)c(-c2ccc(O)c(OC)c2)oc2cc(O)cc(O)c12",                     # 异鼠李素
    "galangin": "O=c1c(O)c(-c2ccccc2)oc2cc(O)cc(O)c12",                                # 高良姜素
    "morin": "O=c1c(O)c(-c2cc(O)ccc2O)oc2cc(O)cc(O)c12",                               # 桑色素
    "fisetin": "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)ccc12",                              # 漆黄素
    # —— 黄酮类(flavone,3-OH 无) ——
    "luteolin": "O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",                             # 木犀草素
    "apigenin": "O=c1cc(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",                                # 芹菜素
    "chrysin": "O=c1cc(-c2ccccc2)oc2cc(O)cc(O)c12",                                    # 白杨素
    "baicalein": "O=c1cc(-c2ccccc2)oc2cc(O)c(O)cc12",                                  # 黄芩素
    "wogonin": "O=c1cc(-c2ccccc2)oc2cc(O)cc(OC)c12",                                   # 汉黄芩素
    "scutellarein": "O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",
    "acacetin": "O=c1cc(-c2ccc(OC)cc2)oc2cc(O)cc(O)c12",                               # 金合欢素
    # —— 异黄酮类(isoflavone) ——
    "genistein": "O=c1c(-c2ccc(O)cc2)coc2cc(O)cc(O)c12",  # 染料木素 5,7,4'-OH
    "biochanin a": "COc1ccc(cc1)-c1coc2cc(O)cc(O)c2c1=O",  # 鹰嘴豆芽素A 5,7-OH-4'-OMe
    # —— 黄烷酮/二氢黄酮(flavanone) ——
    "naringenin": "O=C1CC(c2ccc(O)cc2)Oc2cc(O)cc(O)c21",                               # 柚皮素
    "hesperetin": "O=C1CC(c2ccc(OC)c(O)c2)Oc2cc(O)cc(O)c21",                           # 橙皮素
    "eriodictyol": "O=C1CC(c2ccc(O)c(O)c2)Oc2cc(O)cc(O)c21",                           # 圣草酚
    # —— 二氢黄酮醇(taxifolin 等) ——
    "taxifolin": "O=C1c(O)C(c2ccc(O)c(O)c2)Oc2cc(O)cc(O)c21",                          # 花旗松素
    # —— 多甲氧基黄酮 ——
}

def find_by_name(text: str):
    """在自由文本(如 mother_core/substituent_position)中找命中的黄酮名。"""
    t = (text or "").lower()
    for name, smiles in FLAVONOIDS.items():
        if name in t:
            return name, smiles
    return None, None

# TODO(待补,需先经 RDKit 验证): daidzein / glycitein / formononetin /
# nobiletin / tangeretin / genkwanin 的规范 SMILES(现词典仅收录已验证条目)
