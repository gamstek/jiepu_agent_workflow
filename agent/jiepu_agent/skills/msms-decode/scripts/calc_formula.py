"""
精确质量 → 候选分子式枚举 + 三大规则过滤

用法:
    python calc_formula.py <neutral_mass> [--ppm 5] [--elements CHNOPS] [--max-atoms 60]
    python calc_formula.py 179.0708 --ppm 5
    python calc_formula.py 322.0227 --elements CHNOPS --max-atoms 30
"""

import argparse
import itertools
import math
from element_data import MASSES, MONOVALENT, TRIVALENT


def calc_dbe(counts: dict) -> float:
    """RDBE = C + Si + 1 - (H + 卤素)/2 + (N + P)/2"""
    c = counts.get("C", 0) + counts.get("Si", 0)
    h_term = sum(counts.get(e, 0) for e in MONOVALENT)
    n_term = sum(counts.get(e, 0) for e in TRIVALENT)
    return c + 1 - h_term / 2 + n_term / 2


def calc_exact_mass(counts: dict) -> float:
    """计算分子精确质量"""
    return sum(count * MASSES[elem] for elem, count in counts.items())


def calc_ppm(measured: float, theoretical: float) -> float:
    return abs(measured - theoretical) / theoretical * 1e6


def hydrogen_rule_ok(counts: dict) -> bool:
    """氢规则: H + 卤素 <= 2*C + (N+P) + 2 (由 RDBE=0 推导)"""
    c_val = counts.get("C", 0)
    n_val = counts.get("N", 0) + counts.get("P", 0)
    h_val = sum(counts.get(e, 0) for e in MONOVALENT)
    return h_val <= 2 * c_val + n_val + 2


def enumerate_formulas(
    neutral_mass: float,
    elements: list[str],
    ppm_tol: float = 5.0,
    max_atoms: int = 60,
    min_dbe: float = -2.0,
    max_dbe: float = 50.0,
) -> list[dict]:
    """
    枚举候选分子式。

    Args:
        neutral_mass: 中性分子精确质量
        elements: 考虑的元素列表, 如 ["C","H","N","O","S"]
        ppm_tol: 质量容差 ppm
        max_atoms: 单个元素最大原子数
        min_dbe/max_dbe: DBE 允许范围

    Returns:
        [{formula, exact_mass, ppm, dbe, n_atoms}, ...], 按 ppm 排序
    """
    mass_tol = neutral_mass * ppm_tol / 1e6
    results = []

    # 估算各元素上限: 质量 / 元素质量
    limits = {}
    for elem in elements:
        limits[elem] = min(max_atoms, int(neutral_mass / MASSES[elem]) + 2)

    # 对 CHNOPS 常见组合做约束:
    # H 上限 = 2*C + N + P + 2 (氢规则)
    if "H" in elements and "C" in elements:
        limits["H"] = min(limits["H"], 2 * limits["C"] + limits.get("N", 0) + limits.get("P", 0) + 2)

    # 构建枚举顺序: 先枚举重原子 (C→S→P→N→O), H 最后
    heavy = [e for e in elements if e != "H"]
    if "H" not in elements:
        heavy = elements  # 不应该发生

    # 用乘积笛卡尔枚举。对候选数多的组合 (>10^6) 做剪枝。
    # 实际:  对 C,N,O,S,P 控制在合理范围迭代
    ranges = {e: range(limits[e] + 1) for e in elements}

    # 对 H 最后枚举，直接算差
    def enumerate_recursive(idx=0, counts=None):
        if counts is None:
            counts = {}

        if idx == len(heavy):
            # 所有重原子已定，计算剩余质量给 H
            current_mass = sum(counts.get(e, 0) * MASSES[e] for e in counts)
            remaining = neutral_mass - current_mass

            if "H" in elements:
                # H 的数量 = remaining / MASSES["H"] 取整
                h_est = round(remaining / MASSES["H"])
                if abs(h_est * MASSES["H"] - remaining) <= mass_tol and 0 <= h_est <= limits["H"]:
                    counts["H"] = h_est
                    exact = calc_exact_mass(counts)
                    ppm_err = calc_ppm(neutral_mass, exact)
                    dbe = calc_dbe(counts)
                    if ppm_err <= ppm_tol and min_dbe <= dbe <= max_dbe and hydrogen_rule_ok(counts):
                        parts = []
                        for e in elements:
                            c = counts.get(e, 0)
                            if c > 1:
                                parts.append(f"{e}{c}")
                            elif c == 1:
                                parts.append(e)
                        formula = "".join(parts)
                        results.append({
                            "formula": formula,
                            "counts": dict(counts),
                            "exact_mass": round(exact, 6),
                            "ppm": round(ppm_err, 2),
                            "dbe": round(dbe, 1),
                            "n_atoms": sum(counts.values()),
                            "mass_error_mDa": round((neutral_mass - exact) * 1000, 2),
                        })
                    del counts["H"]
            return

        elem = heavy[idx]
        # 剪枝: 已枚举的质量不能超过 neutral_mass + mass_tol
        current_mass_base = sum(counts.get(e, 0) * MASSES[e] for e in counts)
        max_mass = neutral_mass + mass_tol

        for cnt in ranges[elem]:
            if cnt == 0:
                enumerate_recursive(idx + 1, counts)
                continue
            added = cnt * MASSES[elem]
            if current_mass_base + added > max_mass:
                break
            counts[elem] = cnt
            enumerate_recursive(idx + 1, counts)
            del counts[elem]

    enumerate_recursive()
    results.sort(key=lambda r: r["ppm"])
    return results


def main():
    parser = argparse.ArgumentParser(description="精确质量→分子式枚举")
    parser.add_argument("mass", type=float, help="中性分子精确质量 Da")
    parser.add_argument("--ppm", type=float, default=5, help="质量容差 ppm (default: 5)")
    parser.add_argument("--elements", default="CHNOPS", help="考虑的元素 (default: CHNOPS)")
    parser.add_argument("--max-atoms", type=int, default=60, help="单元素最大原子数")
    parser.add_argument("--min-dbe", type=float, default=-2, help="最小DBE")
    parser.add_argument("--max-dbe", type=float, default=50, help="最大DBE")
    parser.add_argument("--top", type=int, default=30, help="输出前N个候选")
    args = parser.parse_args()

    elements = list(args.elements)
    print(f"Neutral mass: {args.mass} Da | tol: {args.ppm} ppm | elements: {args.elements}")
    print()

    results = enumerate_formulas(
        args.mass,
        elements=elements,
        ppm_tol=args.ppm,
        max_atoms=args.max_atoms,
        min_dbe=args.min_dbe,
        max_dbe=args.max_dbe,
    )

    print(f"Found {len(results)} candidates. Showing top {args.top}:")
    print(f"{'Rank':<5} {'Formula':<25} {'Mass':<12} {'ppm':<8} {'DBE':<6} {'mDa':<8}")
    print("-" * 65)
    for i, r in enumerate(results[:args.top], 1):
        print(f"{i:<5} {r['formula']:<25} {r['exact_mass']:<12.6f} {r['ppm']:<8.2f} {r['dbe']:<6.1f} {r['mass_error_mDa']:<8.2f}")


if __name__ == "__main__":
    main()
