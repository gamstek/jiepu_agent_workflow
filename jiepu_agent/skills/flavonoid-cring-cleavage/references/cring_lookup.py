#!/usr/bin/env python3
"""黄酮/异黄酮苷元 C 环碎片查询与结构类型判别器（flavonoid-cring-cleavage skill）。

数据来源: 徐英等《电喷雾-离子阱-飞行时间质谱联用研究黄酮和异黄酮苷元C环上的裂解规律》
(高等学校化学学报 2009, 30(1): 46-50)，岛津 IT-TOF 负离子模式，CID 50%。
[M-H]- 与碎片理论值为原文表 1-4 数值；丰度为相对丰度 %。

用法:
    python3 cring_lookup.py 芹菜素          # 查化合物的 C 环碎片数据（中/英文名均可）
    python3 cring_lookup.py --frag 151.005  # 按实测碎片 m/z 反查候选（容差 30 ppm）
    python3 cring_lookup.py --judge 269.0450 151.0031   # 结构类型判别（苷元 m/z + C 环碎片 m/z）

注意: 实测值匹配容差取 ≥30 ppm（PT-1，表 2 芹菜素实测偏差 31.5 ppm）；
低分辨数据只能查名义质量区间，元素组成归属须高分辨（PT-3）。
"""
import sys

# 黄酮苷元（SE-1）：A1,3- 恒为 151.0031 (C7H3O4-)，B 环取代只变丰度
FLAVONES = {
    "apigenin":   {"name_cn": "芹菜素",   "mz_aglycone": 269.0450, "subst": "5,7,4'-triOH (R3'=H, R4'=OH)",      "abund": 50.87},
    "luteolin":   {"name_cn": "木犀草素", "mz_aglycone": 285.0399, "subst": "5,7,3',4'-tetraOH (R3'=OH)",        "abund": 32.26},
    "chrysin":    {"name_cn": "白杨素",   "mz_aglycone": 253.0501, "subst": "5,7-diOH (B 环无取代)",             "abund": 14.57},
    "acacetin":   {"name_cn": "金合欢素", "mz_aglycone": 283.0606, "subst": "5,7-diOH, 4'-OCH3",                 "abund": 5.41},
}
A13_THEO = 151.0031
A13_FORMULA = "C7H3O4-"

# 异黄酮苷元（SE-2）：B0,3- 的 m/z 与元素组成随 B 环取代变化
ISOFLAVONES = {
    "genistein":         {"name_cn": "染料木素",           "mz_aglycone": 269.0450, "frag": 133.0290, "formula": "C8H5O2-", "abund": 48.38},
    "biochanin a":       {"name_cn": "鹰嘴豆芽素A",        "mz_aglycone": 283.0606, "frag": 132.0211, "formula": "C8H4O2-", "abund": 46.30},
    "formononetin":      {"name_cn": "芒柄花素",           "mz_aglycone": 267.0657, "frag": 132.0211, "formula": "C8H4O2-", "abund": 26.24},
    "7-methoxy-4'-hydroxyisoflavone": {"name_cn": "7-甲氧基-4'-羟基异黄酮", "mz_aglycone": 267.0657, "frag": 132.0211, "formula": "C8H4O2-", "abund": 14.38},
    "prunetin":          {"name_cn": "樱黄素",             "mz_aglycone": 283.0606, "frag": 132.0211, "formula": "C8H4O2-", "abund": 8.70},
    "calycosin":         {"name_cn": "毛蕊异黄酮",         "mz_aglycone": 283.0606, "frag": 148.0160, "formula": "C8H4O3-", "abund": 3.05},
}

# 元素组成 -> 理论 m/z（PT-1 容差上下文用）
FRAG_THEO = {"C7H3O4-": 151.0031, "C8H5O2-": 133.0290, "C8H4O2-": 132.0211, "C8H4O3-": 148.0160}

# 表 2/表 4 实测值（observed m/z, 丰度%）
OBSERVED = {
    "apigenin": (151.0079, 50.87), "luteolin": (151.0057, 32.26), "chrysin": (151.0029, 14.57), "acacetin": (151.0039, 5.41),
    "genistein": (133.0269, 48.38), "biochanin a": (132.0229, 46.30), "formononetin": (132.0215, 26.24),
    "7-methoxy-4'-hydroxyisoflavone": (132.0212, 14.38), "prunetin": (132.0211, 8.70), "calycosin": (148.0164, 3.05),
}

CN_INDEX = {v["name_cn"]: k for k, v in {**FLAVONES, **ISOFLAVONES}.items()}


def _find_key(name: str) -> str | None:
    key = name.strip().lower()
    if key in FLAVONES or key in ISOFLAVONES:
        return key
    return CN_INDEX.get(name.strip())


def lookup(name: str) -> None:
    """按名称（中/英文）查化合物的 C 环碎片数据。"""
    key = _find_key(name)
    if key is None:
        print(f"未找到 '{name}'；可用化合物: " + "、".join(CN_INDEX) + " / " +
              "、".join(list(FLAVONES) + list(ISOFLAVONES)))
        return
    obs_mz, obs_abund = OBSERVED[key]
    if key in FLAVONES:
        f = FLAVONES[key]
        print(f"[黄酮] {f['name_cn']} ({key})  取代: {f['subst']}")
        print(f"  [M-H]- = {f['mz_aglycone']}（理论值）")
        print(f"  C 环碎片 A1,3- = {A13_THEO} ({A13_FORMULA})，实测 {obs_mz}，相对丰度 {obs_abund}%")
        print(f"  黄酮 RDA 易度排序: 4'-OH > 3',4'-diOH > 无取代 > 4'-OCH3（SE-3）")
    else:
        f = ISOFLAVONES[key]
        print(f"[异黄酮] {f['name_cn']} ({key})")
        print(f"  [M-H]- = {f['mz_aglycone']}（理论值）")
        print(f"  C 环碎片 B0,3- = {f['frag']} ({f['formula']})，实测 {obs_mz}，相对丰度 {obs_abund}%")
        if key in ("prunetin", "7-methoxy-4'-hydroxyisoflavone"):
            print(f"  注: 该化合物 B0,3- 原文记为 {f['formula']}，与染料木素 C8H5O2- 不同，原文未解释（PT-4）")


def by_fragment(mz: float, tol_ppm: float = 30.0) -> None:
    """按实测碎片 m/z 反查候选化合物（黄酮型 A1,3- 或异黄酮型 B0,3-）。"""
    hits = []
    for key, (obs, abund) in OBSERVED.items():
        err = abs(obs - mz) / obs * 1e6
        if err <= tol_ppm:
            kind = "黄酮 A1,3-" if key in FLAVONES else "异黄酮 B0,3-"
            hits.append((err, key, kind, obs, abund))
    if not hits:
        print(f"m/z {mz}（容差 {tol_ppm} ppm）无候选；理论碎片: 黄酮 A1,3- = {A13_THEO}；"
              f"异黄酮 B0,3- = " + ", ".join(f"{v['frag']} ({k}, {v['name_cn']})" for k, v in ISOFLAVONES.items()))
        return
    print(f"m/z {mz}（容差 {tol_ppm} ppm）候选:")
    for err, key, kind, obs, abund in sorted(hits):
        cn = (FLAVONES if key in FLAVONES else ISOFLAVONES)[key]["name_cn"]
        print(f"  {err:6.1f} ppm  {cn} ({key})  {kind}  实测 {obs}  丰度 {abund}%")


def judge(mz_aglycone: float, frag_mz: float) -> None:
    """结构类型判别: 给定苷元 [M-H]- 与 C 环碎片 m/z，判黄酮 vs 异黄酮。"""
    print(f"苷元 [M-H]- = {mz_aglycone}, C 环碎片 = {frag_mz}")
    if abs(frag_mz - A13_THEO) / A13_THEO * 1e6 <= 100:
        print(f"  => 碎片 ≈ {A13_THEO} ({A13_FORMULA}): 黄酮型 C 环碎片（A1,3-, RDA 途径, NM-2）")
        near = [k for k, f in FLAVONES.items() if abs(f["mz_aglycone"] - mz_aglycone) < 0.005]
        if near:
            for k in near:
                print(f"     候选苷元: {FLAVONES[k]['name_cn']}（[M-H]- {FLAVONES[k]['mz_aglycone']}, 预期丰度 {FLAVONES[k]['abund']}%）")
    hits = [(k, v) for k, v in ISOFLAVONES.items() if abs(v["frag"] - frag_mz) / v["frag"] * 1e6 <= 100]
    if hits:
        print(f"  => 碎片 ≈ {frag_mz}: 异黄酮型 C 环碎片（B0,3-, 0,3 断裂, NM-3）")
        for k, v in hits:
            match = "✓" if abs(v["mz_aglycone"] - mz_aglycone) < 0.005 else "  (苷元 m/z 不符)"
            print(f"     {v['formula']} {v['frag']} 候选: {v['name_cn']}（{v['abund']}%）, [M-H]- {v['mz_aglycone']} {match}")
    if not hits and abs(frag_mz - A13_THEO) / A13_THEO * 1e6 > 100:
        print("  => 无匹配 C 环碎片；检查是否已剥糖到苷元级（PT-5）或碰撞能窗口（PT-2）")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    if sys.argv[1] == "--frag" and len(sys.argv) > 2:
        by_fragment(float(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 30.0)
    elif sys.argv[1] == "--judge" and len(sys.argv) > 3:
        judge(float(sys.argv[2]), float(sys.argv[3]))
    else:
        lookup(sys.argv[1])
