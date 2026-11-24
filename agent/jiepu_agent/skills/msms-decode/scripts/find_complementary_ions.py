"""
自动检测互补离子对 + 直接裂解 + 连续小分子丢失链

原理:
  - 互补离子(H重排途径): mz_a + mz_b = [M+H]+1
  - 直接裂解:              mz_a + mz_b = [M+H]-1
  - 连续丢失:              从 precursor 开始递推每次丢失的中性分子

用法:
    python find_complementary_ions.py --precursor 375.0 --fragments "264.0,114.0,83.0,58.0"
"""

import argparse
import match_neutral_loss


def find_pairs(precursor_mz: float, fragments: list[float], tol_da: float = 0.01) -> dict:
    """检测互补离子对和直接裂解对"""
    target_h = precursor_mz + 1  # H重排
    target_d = precursor_mz - 1  # 直接裂解

    complementary = []
    direct_cleavage = []

    for i, a in enumerate(fragments):
        for j, b in enumerate(fragments):
            if j <= i:
                continue
            s = a + b
            err_h = abs(s - target_h)
            err_d = abs(s - target_d)
            if err_h < tol_da:
                complementary.append({"mz_a": a, "mz_b": b, "sum": round(s, 4), "target": target_h, "error": round(err_h, 4)})
            if err_d < tol_da:
                direct_cleavage.append({"mz_a": a, "mz_b": b, "sum": round(s, 4), "target": target_d, "error": round(err_d, 4)})

    # 连续丢失链: 从 precursor 开始, 每次找最近的碎片
    # 检查每个碎片是否可以从 precursor 通过一次丢失到达
    loss_chain = []
    for frag in sorted(fragments, reverse=True):
        if frag >= precursor_mz:
            continue
        delta = precursor_mz - frag
        matches = match_neutral_loss.match_loss(delta, tol_mda=10)
        loss_chain.append({
            "precursor": precursor_mz,
            "fragment": frag,
            "delta": round(delta, 4),
            "matches": matches[:3],  # top 3 matches
        })

    return {
        "complementary_ions": complementary,
        "direct_cleavage": direct_cleavage,
        "neutral_losses_from_precursor": loss_chain,
    }


def main():
    parser = argparse.ArgumentParser(description="互补离子对自动检测")
    parser.add_argument("--precursor", type=float, required=True, help="[M+H]+ m/z")
    parser.add_argument("--fragments", required=True, help="碎片m/z,逗号分隔")
    parser.add_argument("--tolerance", type=float, default=0.01, help="m/z和容差 Da (default: 0.01)")
    args = parser.parse_args()

    fragments = [float(x.strip()) for x in args.fragments.split(",")]
    result = find_pairs(args.precursor, fragments, args.tolerance)

    print(f"[M+H]+ = {args.precursor}")
    print(f"Fragments: {fragments}")
    print()

    if result["complementary_ions"]:
        print("=== 互补离子对 (H重排, m/z和=[M+H]+1) ===")
        for pair in result["complementary_ions"]:
            print(f"  {pair['mz_a']} + {pair['mz_b']} = {pair['sum']} (目标 {pair['target']}, 误差 {pair['error']})")

    if result["direct_cleavage"]:
        print("\n=== 直接裂解对 (m/z和=[M+H]-1) ===")
        for pair in result["direct_cleavage"]:
            print(f"  {pair['mz_a']} + {pair['mz_b']} = {pair['sum']} (目标 {pair['target']}, 误差 {pair['error']})")

    if result["neutral_losses_from_precursor"]:
        print("\n=== 从[M+H]+的中性丢失 ===")
        for loss in result["neutral_losses_from_precursor"]:
            print(f"  {loss['precursor']} → {loss['fragment']} (Δ={loss['delta']:.4f})")
            for m in loss["matches"]:
                print(f"    {m['formula']:<12} {m['source']}")

    if not any([result["complementary_ions"], result["direct_cleavage"]]):
        print("未检测到互补离子对或直接裂解对。")


if __name__ == "__main__":
    main()
