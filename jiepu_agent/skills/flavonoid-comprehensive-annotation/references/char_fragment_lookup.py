#!/usr/bin/env python3
"""FlavonQ-2.0v SI 负离子特征碎片查表（flavonoid-comprehensive-annotation skill）。

数据来源: SI 表 S2/S3（加标验证，p6-15），负离子 [M-H]- 模式。
用法:
    python3 char_fragment_lookup.py 609.1456      # 查询前体离子
    python3 char_fragment_lookup.py --aglycone 301 # 反查苷元
所有数值与原文一致（status: 原始）；[derived] 字段为归纳层，见 provenance.md。
"""
import sys

# 苷元 [M-H]- 特征碎片总表（加标验证）
# key: 前体 m/z -> (分子式, 中性质量, 误差ppm, 化合物, [(碎片, 状态), ...])
PRECURSOR_TABLE = {
    "191.0556": ("C7H12O6", "192.0634", "-5.2", "Quinic acid", [("127", "Match")]),
    "179.0344": ("C9H8O4", "180.0423", "+0.72", "Caffeic acid", [("135", "Match")]),
    "193.0501": ("C10H10O4", "194.0579", "-3.82", "Ferulic acid", [("178", "Match")]),
    "163.0395": ("C9H8O3", "164.0473", "-3.87", "p-Coumaric acid", [("119", "Match")]),
    "353.0873": ("C16H18O9", "354.0951", None, "Chlorogenic acid", []),
    "289.0712": ("C15H14O6", "290.0790", "-0.36", "Catechin/Epicatechin", [("245", "Match")]),
    "457.0771": ("C22H18O11", "458.0849", "-3.22", "EGCG", [("169", "Match"), ("305", "Match")]),
    "269.0450": ("C15H10O5", "270.0528", "-1.59", "Apigenin", [("151", "Match")]),
    "285.0399": ("C15H10O6", "286.0477", "+1.58", "Luteolin", [("151", "Match")]),
    "301.0348": ("C15H10O7", "302.0427", "-2.20", "Quercetin", [("151", "Match")]),
    "255.0657": ("C15H12O4", "256.0736", "-0.26", "Liquiritigenin", [("135", "Match"), ("151", "No Match,pinocembrin")]),
    "287.0556": ("C15H12O6", "288.0634", "-0.82", "Eriodictyol", [("No MSn", "")]),
    "301.0712": ("C16H14O6", "302.0790", "+0.65", "Hesperetin", [("243", "Match"), ("286", "Match")]),
    "285.0763": ("C16H14O5", "286.0841", "+1.63", "甲氧基黄烷酮类", [("227", "Match"), ("270", "Match")]),
    "345.0610": ("C17H14O8", "346.0689", "+0.18", "甲氧基黄酮类(hexahydroxyflavone Di-Me ether)", [("330", "Match, [M-H-CH3]-")]),
    "415.1029": ("C21H20O9", "416.1107", "+0.13", "Puerarin(C-糖苷异黄酮)", [("253", "Match,[M-H-162]- daidzein"), ("283", "Match")]),
    "267.0657": ("C16H12O4", "268.0736", "+1.24", "Dihydroxyisoflavone(Daidzein类)", [("252", "No MSn")]),
    "253.0501": ("C15H10O4", "254.0579", "-2.10", "Chrysin类", [("No MSn", "")]),
    "609.1456": ("C27H30O16", "610.1534", "+1.97", "Rutin(quercetin二糖苷)", [("301", "Match"), ("315", "No Match,isorhamnetin"), ("285", "No Match,kaempferol"), ("317", "No Match,myricetin")]),
    "595.1663": ("C27H32O15", "596.1741", "+0.35", "Naringin/Neoeriocitrin", [("287", "Match")]),
    "579.1714": ("C27H32O14", "580.1792", "-3.62", "黄烷酮二糖苷", [("271", "Match")]),
    "609.1819": ("C28H34O15", "610.1898", "-3.05/-3.42", "Neohesperidin/Hesperidin", [("301", "Match"), ("285", "Match,dihydroxy-methoxyflavanone型"), ("315", "No Match")]),
    "447.0927": ("C21H20O11", "448.1006", "-1.97", "Kaempferol己糖苷", [("285", "Match"), ("315", "No Match,isorhamnetin"), ("301", "No Match,quercetin")]),
    "449.1084": ("C21H22O11", "450.1162", "-1.01", "黄烷酮单糖苷", [("287", "Match")]),
    "461.0720": ("C21H18O12", "462.0798", "-4.31", "Kaempferol葡萄糖醛酸苷", [("285", "No MSn")]),
    "227.0708": ("C14H12O3", "228.0786", "+0.16", "Resveratrol", [("183", "Match")]),
}

# 花色苷 [M-2H]-（表 S4 蓝莓验证，Type C）: key: [M-H]- -> (阳离子式, 人工核验)
ANTHOCYANIN_TABLE = {
    "463.0877": ("C21H21O12", "Delphinidin-3-O-galactoside"),
    "447.0927": ("C21H21O11", "Cyanidin-3-O-galactoside / Petunidin-3-O-arabinoside"),
    "477.1033": ("C22H23O12", "Petunidin-3-O-glucoside"),
    "417.0822": ("C20H19O10", "Cyanidin-3-O-arabinoside"),
    "491.1190": ("C23H25O12", "Malvidin-3-O-galactoside"),
    "461.1084": ("C22H23O11", "Peonidin-3-O-glucoside"),
}


def lookup_precursor(mz: str) -> None:
    if mz in PRECURSOR_TABLE:
        f, mass, err, name, frags = PRECURSOR_TABLE[mz]
        print(f"[M-H]- {mz} | {f} ({mass}, {err} ppm) | {name}")
        for frag, status in frags:
            print(f"    特征碎片 {frag}: {status}")
    elif mz in ANTHOCYANIN_TABLE:
        f, name = ANTHOCYANIN_TABLE[mz]
        print(f"[M-H]- {mz} | 花色苷(flavylium式 {f}, [M-2H]-) | {name}")
    else:
        print(f"[M-H]- {mz}: 表中无记录（见表 S2/S3/S4 原文；可用 calc_exact_mass 反推苷元）")


def lookup_aglycone(frag: str) -> None:
    hits = [k for k, v in PRECURSOR_TABLE.items() if any(
        f.startswith(frag) for f, _ in v[4])]
    if hits:
        print(f"碎片 {frag} 出现在前体: " + ", ".join(hits))
        for k in hits:
            print(f"  {k} -> {PRECURSOR_TABLE[k][3]}")
    else:
        print(f"碎片 {frag}: 表中无直接记录")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "--aglycone" and len(sys.argv) > 2:
        lookup_aglycone(sys.argv[2])
    else:
        lookup_precursor(sys.argv[1])
