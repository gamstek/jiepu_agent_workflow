"""
分子式 → 理论同位素峰型模拟

用法:
    python calc_isotope.py --formula C9H10O4
    python calc_isotope.py --formula C8H20O5P2S2
"""

import argparse
import math
from collections import defaultdict
from element_data import MASSES


# 同位素丰度数据 (相对最丰同位素 = 1.0)
ISOTOPES = {
    "C":  [(12.000000, 1.0),   (13.003355, 0.0108)],
    "H":  [(1.007825,  1.0),   (2.014102,  0.000115)],
    "N":  [(14.003074, 1.0),   (15.000109, 0.00365)],
    "O":  [(15.994915, 1.0),   (16.999132, 0.00038),  (17.999160, 0.00205)],
    "P":  [(30.973762, 1.0)],
    "S":  [(31.972071, 1.0),   (32.971459, 0.0080),   (33.967867, 0.0450)],
    "F":  [(18.998403, 1.0)],
    "Cl": [(34.968853, 1.0),   (36.965903, 0.3196)],
    "Br": [(78.918338, 1.0),   (80.916291, 0.9800)],
    "I":  [(126.904473, 1.0)],
    "Na": [(22.989769, 1.0)],
    "K":  [(38.963706, 1.0),   (39.963998, 0.0722),   (40.961826, 0.0693)],
    "Si": [(27.976927, 1.0),   (28.976495, 0.0512),   (29.973770, 0.0336)],
}


def parse_formula(formula_str: str) -> dict:
    """解析 C9H10O4 → {'C':9, 'H':10, 'O':4}"""
    counts = {}
    i = 0
    s = formula_str.strip()
    while i < len(s):
        # read element symbol (upper + optional lower)
        j = i + 1
        while j < len(s) and s[j].islower():
            j += 1
        elem = s[i:j]
        # read number
        k = j
        while k < len(s) and s[k].isdigit():
            k += 1
        num = int(s[j:k]) if k > j else 1
        counts[elem] = counts.get(elem, 0) + num
        i = k
    return counts


def calc_monoisotopic_mass(counts: dict) -> float:
    """单一同位素质量"""
    return sum(counts[e] * ISOTOPES[e][0][0] for e in counts)


def calc_isotope_pattern(counts: dict) -> list[tuple[float, float]]:
    """
    计算同位素峰型 (M, M+1, M+2, ...)
    Returns: [(mass_shift, relative_abundance), ...]
    """
    # 用多项式展开: 对每种元素，其同位素分布为多项式
    # (a₀·m₀ + a₁·m₁ + a₂·m₂ + ...)ⁿ
    # 展开后合并等质量项

    # 简化: 只算 M, M+1, M+2 (实际多原子展开很复杂)
    # M+1 主要由 ¹³C 贡献
    # M+2 由 ³⁴S, ³⁷Cl, ⁸¹Br 及 ¹³C₂ 贡献

    m0 = calc_monoisotopic_mass(counts)

    # M+1: 各元素贡献加和
    p1 = 0.0
    mass1 = 0.0
    for elem, cnt in counts.items():
        if elem == "C" and cnt > 0:
            p1 += cnt * ISOTOPES["C"][1][1]  # ¹³C 1.08% × C数
            mass1 += ISOTOPES["C"][1][0] - ISOTOPES["C"][0][0]
        elif elem == "N" and cnt > 0:
            p1 += cnt * ISOTOPES["N"][1][1]
        elif elem == "H" and cnt > 0:
            p1 += cnt * ISOTOPES["H"][1][1]  # ²H 贡献很小

    # M+2: ³⁴S(4.5%), ³⁷Cl(32%), ⁸¹Br(98%), ¹³C₂组合
    p2 = 0.0
    for elem, cnt in counts.items():
        if elem == "S" and cnt > 0:
            p2 += cnt * ISOTOPES["S"][2][1]  # ³⁴S ~4.5%
        elif elem == "Cl" and cnt > 0:
            p2 += cnt * ISOTOPES["Cl"][1][1]  # ³⁷Cl ~32%
        elif elem == "Br" and cnt > 0:
            p2 += cnt * ISOTOPES["Br"][1][1]  # ⁸¹Br ~98%

    # ¹³C₂ 组合贡献: C(n,2) * (0.0108)²
    c_cnt = counts.get("C", 0)
    if c_cnt >= 2:
        p2 += (c_cnt * (c_cnt - 1) / 2) * (ISOTOPES["C"][1][1] ** 2)

    pattern = [(0.0, 1.0)]  # M peak
    if p1 > 0.001:
        pattern.append((1.0, round(p1, 4)))
    if p2 > 0.001:
        pattern.append((2.0, round(p2, 4)))

    return pattern


def main():
    parser = argparse.ArgumentParser(description="分子式→同位素峰型模拟")
    parser.add_argument("--formula", required=True, help="分子式, 如 C9H10O4")
    args = parser.parse_args()

    counts = parse_formula(args.formula)
    m0 = calc_monoisotopic_mass(counts)

    print(f"Formula: {args.formula}")
    print(f"Monoisotopic mass: {m0:.6f} Da")
    print()

    pattern = calc_isotope_pattern(counts)
    print("Isotope pattern (relative to M = 1.0):")
    for shift, abund in pattern:
        label = f"M+{int(shift)}" if shift > 0 else "M"
        print(f"  {label}: {abund:.4f} ({abund*100:.1f}%)")

    # 从 M+1 估算碳数: C ≈ M+1(%) / 1.08
    if len(pattern) > 1:
        estimated_c = round(pattern[1][1] / 0.0108)
        print(f"\nEstimated C count from M+1: ~{estimated_c}")

    # Cl/Br 特征检测
    if any("Cl" in args.formula or "Br" in args.formula for _ in [1]):
        if pattern[-1][1] > 0.2:
            if abs(pattern[-1][1] - 1.0) < 0.1:
                print("Pattern: M : M+2 ≈ 1:1 → characteristic of 1×Br")
            elif abs(pattern[-1][1] - 0.32) < 0.1:
                print("Pattern: M : M+2 ≈ 3:1 → characteristic of 1×Cl")


if __name__ == "__main__":
    main()
