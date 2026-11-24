#!/usr/bin/env python3
"""licorice-ddtk-profiling 可执行件：甘草成分 m/z → 类别判别筛查。

输入实测 [M+H]+ 或 [M−H]−，输出最可能的甘草成分类别与诊断碎片建议。
规则蒸馏自 Jiang ZZ et al., JPBA 115 (2015) 130-137 + Table S1（232 化合物）。

用法：
    python3 licorice_screening.py 631.1337          # 自动尝试正负离子
    python3 licorice_screening.py 631.1337 --neg    # 指定负离子
    python3 licorice_screening.py --selftest        # 论文已知化合物自检
"""

import math
import sys

# 糖/修饰基质量（Da, 中性丢失）
LOSSES = {
    "Glc": 162.0528, "Api": 132.0423, "GluA": 176.0321, "Rha": 146.0579,
    "H2SO3": 81.9722, "VP": 120.0575, "HOD": 120.0423, "OD": 102.0317,
    "IB": 56.0626, "IP": 68.0626, "MBE": 70.0783, "CO2": 43.9898, "CO": 27.9949,
}
# 骨架
SKELETONS = {
    "liquiritigenin/isoliquiritigenin 苷元": 255.0667,   # [M−H]⁻
    "liquiritigenin/isoliquiritigenin 苷元 [M+H]+": 257.0814,
    "5-羟基甘草苷元": 271.0616,                          # [M−H]⁻ 5-hydroxyl
    "formononetin 型 [M−H]⁻": 267.0662,
}
DIAGNOSTIC = {
    "皂苷 GluA-GluA 糖链": [351.0564, 193.0348],
    "皂苷 GluA-GluA-Rha 糖链": [497.1143, 339.0927, 321.0822, 175.0243],
    "甘草碱（Pip 型）": [144.1015, 84.0809, 98.0964],
    "甘草碱（PAG/pyrrolidine 型）": [144.1015, 70.0648],
    "甘草黄酮骨架": [137.0233, 135.0088, 119.0502],
    "C-苷黄酮环裂解": [120.0423, 102.0317],
}


def mass_diff(a: float, b: float, tol: float = 0.003) -> float | None:
    """两个 m/z 差，匹配 LOSSES 表返回丢失名，否则 None。"""
    d = abs(a - b)
    best = min(LOSSES, key=lambda k: abs(LOSSES[k] - d))
    if abs(LOSSES[best] - d) <= tol:
        return best
    return None


def classify(mz: float, mode: str) -> dict:
    """对一个实测 m/z 给出类别判别。mode: 'neg' 或 'pos'。"""
    out = {"mz": mz, "mode": mode, "hits": [], "notes": []}
    h = out["hits"]

    # 1) 骨架匹配（苷元级）
    for name, val in SKELETONS.items():
        if abs(mz - val) <= 0.003 and ("[M−H]" in name or mode == "neg" or mode == "pos"):
            h.append(f"骨架: 可能是 {name}")

    # 2) 亚硫酸盐加合物：母离子 −(糖链+H2SO3) 落回苷元 → 亚硫酸酯糖苷
    if abs(mz - LOSSES["H2SO3"] - 255.0667) <= 0.005:
        h.append("亚硫酸盐加合物: isoliquiritigenin sulfite（苷元直接挂 SO3，表内化合物 59，"
                 "m/z 337.0370，−H2SO3 81.97 为诊断丢失）")
    for chain in ("Glc", "Api", "GluA", "Rha", "Glc+Api"):
        chain_mass = LOSSES[chain] if chain in LOSSES else LOSSES["Glc"] + LOSSES["Api"]
        d = chain_mass + LOSSES["H2SO3"]
        for skel_name, skel in (("liquiritigenin 型", 255.0667), ("5-OH 型", 271.0616),
                                ("formononetin 型", 267.0662)):
            if abs(mz - d - skel) <= 0.005:
                h.append(f"亚硫酸盐加合物: {skel_name} + {chain} + SO3（−H2SO3 81.97 为诊断丢失）")

    # 3) 甘草碱：−PipAG(287.14)/−PAG(273.12) 落回苷元
    if abs(mz - 287.1392 - 255.0667) <= 0.005 or abs(mz - 287.1392 - 257.0814) <= 0.005:
        h.append("甘草碱（Pip 型糖苷）: 去 [2-(2-piperidyl)acetyl]glucoside（287.14）落回甘草苷元；"
                 "查 144.1015/84.0809 确认")
    if abs(mz - 273.1235 - 255.0667) <= 0.005:
        h.append("甘草碱（PAG 型糖苷）: 去 [2-(2-pyrrolidinyl)acetyl]glucoside 落回苷元；查 70.0648")

    # 4) 皂苷：母离子 − 糖链组合落回皂苷元区（本文皂苷 [M−H]⁻ ≥ 820，元区 455-515）
    if mz >= 700:
        for chain_name, chain_mass in (
            ("GluA-GluA", 352.0642), ("GluA-GluA-Glc", 514.1170),
            ("GluA-GluA-Rha", 498.1221), ("Glc-GluA-Glc-Rha", 616.1893),
            ("GluA-Glc", 338.0849), ("GluA", 176.0321),
        ):
            sapo = mz - chain_mass
            if 455 <= sapo <= 515:
                h.append(f"皂苷: −{chain_name}（{chain_mass:.2f}）→ 皂苷元区 {sapo:.2f}；"
                         f"查负离子 351.0564/193.0348（GluA-GluA 型）或 497.1143 系（Rha 型）")

    # 5) 糖苷：−糖回苷元
    for sugar in ("Glc", "Api", "GluA", "Rha"):
        for skel_name, skel in (("甘草苷元", 255.0667), ("5-OH 甘草苷元", 271.0616),
                                ("formononetin", 267.0662)):
            if abs(mz - LOSSES[sugar] - skel) <= 0.005:
                h.append(f"糖苷: {skel_name} + {sugar}（−{sugar} {LOSSES[sugar]:.2f} 回苷元）")
    # 两糖
    for s1 in ("Glc", "Api"):
        for s2 in ("Glc", "Api"):
            if abs(mz - LOSSES[s1] - LOSSES[s2] - 255.0667) <= 0.005:
                h.append(f"二糖苷: 甘草苷元 + {s1} + {s2}")

    # 6) C-苷黄酮：母离子 − n×HOD/OD 落回 apigenin C-苷母核碎片 353.0659
    for n in (1, 2, 3):
        if abs(mz - n * LOSSES["HOD"] - 353.0659) <= 0.006 or \
           abs(mz - n * LOSSES["HOD"] - LOSSES["OD"] - 353.0659) <= 0.006:
            h.append(f"C-苷黄酮: {mz:.4f} − {n}×HOD（−120.04）→ 母核碎片 353.0659；"
                     f"正离子查连续 −18/−120 系列")

    # 7) 诊断碎片命中（供 MS2 验证）
    for name, ions in DIAGNOSTIC.items():
        matched = [f"{i:.4f}" for i in ions if abs(mz - i) <= 0.003]
        if matched:
            h.append(f"MS2 诊断碎片: {name} → {', '.join(matched)}")

    if not h:
        out["notes"].append("未命中已知类别——查 Table S1（SI-01 第 2-35 页）或按流程回 MS 维排查")
    return out


SELFTEST = [  # (m/z, mode, 应含关键词)
    (337.0370, "neg", "isoliquiritigenin sulfite"),
    (499.0917, "neg", "亚硫酸盐"),
    (631.1337, "neg", "亚硫酸盐"),
    (544.2185, "pos", "甘草碱"),
    (544.2185, "neg", "甘草碱"),
    (823.4099, "neg", "皂苷"),
    (839.4063, "neg", "皂苷"),
    (1115.5254, "neg", "皂苷"),
    (593.1552, "neg", "C-苷"),
    (257.0814, "pos", "骨架"),
    (417.1182, "neg", "糖苷"),
]


def selftest():
    ok = True
    for mz, mode, kw in SELFTEST:
        r = classify(mz, mode)
        hit_txt = " | ".join(r["hits"])
        passed = kw in hit_txt
        ok &= passed
        print(f"[{'PASS' if passed else 'FAIL'}] {mz:.4f} {mode}: {kw} → {hit_txt[:100]}")
    print(f"\n自检 {'全部通过 ✅' if ok else '有失败 ❌'}")
    return ok


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        sys.exit(0 if selftest() else 1)
    if not args:
        print(__doc__)
        return
    mz = float(args[0])
    mode = "neg" if "--neg" in args else ("pos" if "--pos" in args else None)
    modes = [mode] if mode else ["pos", "neg"]
    for m in modes:
        r = classify(mz, m)
        print(f"== m/z {mz:.4f} [{m}] ==")
        for h in r["hits"]:
            print(f"  • {h}")
        for n in r["notes"]:
            print(f"  ! {n}")


if __name__ == "__main__":
    main()
