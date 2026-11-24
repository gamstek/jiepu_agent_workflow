"""
碎片间质量差 → 匹配中性丢失表

用法:
    python match_neutral_loss.py <frag1_mz> <frag2_mz> [--tolerance 5]
    python match_neutral_loss.py 375.0 264.0
    python match_neutral_loss.py --batch "375.0,264.0;375.0,83.0;264.0,114.0"
"""

import argparse
import json

# 中性丢失表 (精确质量, 元素组成, 来源)
# 来源: Niessen & Correa 表3.3, 正离子模式
NEUTRAL_LOSSES = [
    (15.0235,  "CH3",       "芳香甲氧基醚、季铵、N-甲基苯胺"),
    (15.9949,  "O",         "N-氧化物"),
    (16.0313,  "CH4",       "季铵、芳香二甲氧基醚"),
    (17.0027,  "HO",        "N-氧化物、硝基芳烃"),
    (17.0266,  "NH3",       "伯胺/酰胺、环胺(哌啶/哌嗪)、氨基酸"),
    (18.0106,  "H2O",       "醇、醛、酮、羧酸、N-氧化物"),
    (20.0062,  "HF",        "含氟化合物"),
    (26.0157,  "C2H2",      "芳环"),
    (27.0109,  "HCN",       "芳香腈、N-杂芳环、取代苯胺"),
    (27.9949,  "CO",        "脂肪酰基离子、环酮、酚、芳香醛"),
    (28.0062,  "N2",        "四氮唑"),
    (28.0313,  "C2H4",      "N/O-乙基取代、二乙基磷酸酯/硫代磷酸酯农药"),
    (29.0027,  "CHO",       "甲酰自由基"),
    (29.0266,  "HN=CH2",    "仲胺、哌嗪环"),
    (29.0391,  "C2H5",      "乙基自由基"),
    (29.9980,  "NO",        "硝基芳烃"),
    (30.0106,  "H2C=O",     "芳香甲氧基化合物、苄醇"),
    (31.0184,  "CH3O",      "芳香甲氧基化合物"),
    (31.0422,  "CH3NH2",    "脂肪甲基氨基、哌啶、N-甲基哌嗪"),
    (31.9721,  "S",         "酚噻嗪(自由基丢失)"),
    (32.0262,  "CH3OH",     "甲基醚/酯、二甲基磷酸酯类农药"),
    (33.9877,  "H2S",       "硫醇"),
    (34.9683,  "Cl",        "含氯化合物(自由基丢失)"),
    (35.9767,  "HCl",       "含氯化合物"),
    (42.0106,  "H2C=C=O",   "乙烯酮:乙酸酯、N/O-乙酰基衍生物"),
    (42.0470,  "C3H6",      "丙烯:N/O-丙基取代"),
    (43.0058,  "HN=C=O",    "异氰酸:环酰胺、氨基甲酸酯、黄嘌呤"),
    (43.0171,  "HN3",       "四氮唑"),
    (43.0422,  "H3C-N=CH2", "仲N-甲基胺、哌嗪"),
    (43.9898,  "CO2",       "酸酐、芳香羧酸、氨基甲酸酯"),
    (44.0262,  "CH3CHO",    "N-CH2CH2OH衍生物(乙醛)"),
    (45.0579,  "(CH3)2NH",  "脂肪N,N-二甲氨基、哌啶"),
    (45.9924,  "NO2",       "硝基芳烃"),
    (46.0055,  "HCOOH",     "氨基酸、脂肪羧酸"),
    (46.0419,  "C2H5OH",    "乙基醚/酯"),
    (47.9670,  "SO",        "芳香磺酰离子"),
    (48.0034,  "CH3SH",     "硫醚"),
    (56.0626,  "C4H8/2*C2H4","N/O-丁基、二乙基磷酸酯农药"),
    (59.0484,  "HN=C(NH2)2","胍类"),
    (59.0735,  "C3H7NH2",   "异丙胺类(β-阻滞剂)"),
    (60.0211,  "CH3COOH",   "乙酸酯"),
    (63.9619,  "SO2",       "芳香亚砜/磺酰胺、磺酸酯"),
    (68.0374,  "C3H4N2",    "咪唑类"),
    (69.0327,  "C2H3N3",    "三唑类"),
    (74.0732,  "C4H8+H2O",  "N-叔丁醇类(β-阻滞剂)"),
    (78.0470,  "C6H6",      "苯基(苯二氮䓬类)"),
    (78.9178,  "Br",        "含溴化合物(自由基丢失)"),
    (79.9256,  "HBr",       "含溴化合物"),
    (91.0997,  "C4H9NH2+H2O","叔丁胺+水(β-阻滞剂)"),
    (93.0579,  "C6H7N",     "N-苯胺类(磺胺抗生素)"),
]


def match_loss(delta_mass: float, tol_mda: float = 5.0) -> list[dict]:
    """匹配质量差到中性丢失表"""
    matches = []
    for exact, formula, source in NEUTRAL_LOSSES:
        err_mda = abs(delta_mass - exact) * 1000  # Da → mDa
        if err_mda <= tol_mda:
            matches.append({
                "delta": round(delta_mass, 4),
                "exact": exact,
                "formula": formula,
                "source": source,
                "error_mDa": round(err_mda, 2),
            })
    matches.sort(key=lambda m: m["error_mDa"])
    return matches


def main():
    parser = argparse.ArgumentParser(description="碎片间质量差→中性丢失匹配")
    parser.add_argument("--batch", help='批量模式: "mz1,mz2;mz1,mz3;..."')
    parser.add_argument("mz_pairs", nargs="*", help='mz1 mz2 (计算 mz1-mz2 的质量差)')
    parser.add_argument("--tolerance", type=float, default=5.0, help="容差 mDa (default: 5)")
    args = parser.parse_args()

    pairs = []
    if args.batch:
        for pair_str in args.batch.split(";"):
            parts = pair_str.strip().split(",")
            if len(parts) == 2:
                pairs.append((float(parts[0]), float(parts[1])))
    elif len(args.mz_pairs) >= 2:
        for i in range(0, len(args.mz_pairs) - 1, 2):
            pairs.append((float(args.mz_pairs[i]), float(args.mz_pairs[i + 1])))

    if not pairs:
        print("Usage: python match_neutral_loss.py <mz1> <mz2>")
        print("  or:  python match_neutral_loss.py --batch \"375,264;264,114\"")
        return

    for mz1, mz2 in pairs:
        delta = mz1 - mz2
        print(f"\n{mz1:.4f} - {mz2:.4f} = {delta:.4f} Da")
        matches = match_loss(delta, args.tolerance)
        if matches:
            for m in matches:
                print(f"  [MATCH] {m['formula']:<15} exact={m['exact']:.4f} err={m['error_mDa']:.1f}mDa -> {m['source']}")
        else:
            print(f"  [NONE] no match within {args.tolerance} mDa")


if __name__ == "__main__":
    main()
