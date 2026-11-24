#!/usr/bin/env python3
"""flavonoid-qsrr-rt 可执行件：QSRR 保留时间判别 7 步流程。

蒸馏自 Sun C et al., J. Chromatogr. B 1254 (2025) 124491（Eq.1/Eq.2/RE 判据）。
用途：给定未知峰 tR + 候选化合物 ES/XAH 表 → 输出每候选 Ln(k'J)、RE(Lnk')、
归属裁决。附论文两组案例自检（main 内 assert）。

用法：
    python3 qsrr_retention.py                 # 跑自检（论文 Table 4/5 案例）
    python3 qsrr_retention.py 7.61 <es,xah|name:es,xah ...>
"""

import math
import sys

# ---- 本文体系参数（换条件必须重新校准，见 rules/calibration.md） ----
T0 = 0.93          # 死时间 min（COND-1）
A, B, C = 5.6163, 0.0469, -0.0984    # QSRR 模型系数（QR-1, Eq.1）
CS, CI = 0.958, 0.4459               # 校准方程系数（CA-1, Eq.2）
RE_FAIL = 10.0                        # |RE| 阈值 %（DC-3）


def ln_k_prime(tR: float, t0: float = T0) -> float:
    """实测 tR → Ln(k'E) = Ln((tR−t0)/t0)。"""
    if tR <= t0:
        raise ValueError(f"tR ({tR}) 必须 > t0 ({t0})")
    return math.log((tR - t0) / t0)


def predict_ln_kC(es: float, xah: float) -> float:
    """Eq.1：QSRR 模型预测 Ln(k'C) = A + B·ES + C·XAH。"""
    return A + B * es + C * xah


def apply_correction(ln_kC: float, slope: float = CS, intercept: float = CI) -> float:
    """Eq.2：校准修正 → Ln(k'J)。"""
    return slope * ln_kC + intercept


def re_pct(ln_kJ: float, ln_kE: float) -> float:
    """RE(Lnk') = (Ln(k'J) − Ln(k'E)) / Ln(k'E) × 100%（DC-1）。"""
    return (ln_kJ - ln_kE) / ln_kE * 100.0


def evaluate(tR: float, candidates: dict, t0: float = T0) -> list:
    """对未知峰 tR 逐个候选计算 Ln(k'J)/RE，返回按 |RE| 升序的 (name, es, xah, ln_kJ, re)。

    candidates: {name: (es, xah)} 或 {name: {"ES": ..., "XAH": ...}}
    """
    ln_kE = ln_k_prime(tR, t0)
    rows = []
    for name, desc in candidates.items():
        es, xah = (desc if isinstance(desc, tuple) else (desc["ES"], desc["XAH"]))
        ln_kJ = apply_correction(predict_ln_kC(es, xah))
        rows.append((name, es, xah, ln_kJ, re_pct(ln_kJ, ln_kE)))
    rows.sort(key=lambda r: abs(r[4]))
    return ln_kE, rows


def decide(ln_kE: float, rows: list, threshold: float = RE_FAIL) -> dict:
    """DC-2/DC-3 裁决：|RE| 最小且 <10% → 归属；全 >10% → 判非异构体。"""
    best = rows[0]
    if abs(best[4]) < threshold:
        verdict = {"ok": True, "hit": best[0], "re": best[4],
                   "note": f"|RE|={abs(best[4]):.2f}% < {threshold}% → 归属 {best[0]}"}
    else:
        verdict = {"ok": False, "hit": None, "re": best[4],
                   "note": f"全部候选 |RE| > {threshold}% → 判非异构体（疑糖苷水解物/加合物，回 MS 维排查）"}
    return verdict


def run_case(tR: float, candidates: dict, expected: str | None = None, expect_fail: bool = False):
    """跑一个峰并打印；返回裁决。"""
    ln_kE, rows = evaluate(tR, candidates)
    v = decide(ln_kE, rows)
    print(f"\n=== 峰 tR={tR} min | Ln(k'E)={ln_kE:.4f} ===")
    print(f"{'候选':<28}{'ES':>8}{'XAH':>5}{'Ln(k′J)':>10}{'RE%':>10}")
    for name, es, xah, ln_kJ, re_ in rows:
        star = " *" if v["ok"] and name == v["hit"] else ""
        print(f"{name:<28}{es:>8.2f}{xah:>5.0f}{ln_kJ:>10.3f}{re_:>10.2f}{star}")
    print(f"裁决: {v['note']}")
    if expect_fail:
        assert not v["ok"], f"{tR} 应判失败"
    elif expected is not None:
        assert v["ok"] and v["hit"] == expected, f"{tR} 应归属 {expected}，得 {v.get('hit')}"
    return v


# ---- 论文两组案例（rules/cases.md） ----
T_CANDIDATES = {
    "Hematein": (-19.16, 44), "DiplosalAcetate": (-7.98, 13), "Scoparol": (-10.04, 25),
    "Diosmetin": (-10.31, 25), "Hispidulin": (-9.18, 36), "Kaempferide": (-7.41, 19),
    "Pratensein": (-10.50, 25), "Tectorigenin": (-8.91, 30),
    "Hydroxygenkwanin": (-9.98, 24), "Rhamnocitrin": (-7.47, 24),
}
F_CANDIDATES = {
    "Aurantioobtusin": (-5.96, 24), "Cirsiliol": (-12.19, 30), "LV1700000": (-12.44, 0),
    "3,7-Dimethylquercetin": (-8.86, 30), "Tricin": (-11.63, 25),
    "3,3'-di-O-methylquercetin": (-9.17, 30), "Ombuin": (-9.27, 18),
    "Rhamnazin": (-6.19, 18), "Jaceosidin": (-7.77, 24),
    "Quercetin3,4'-dimethylEther": (-9.54, 25),
}

# 论文自检表：峰 tR → 应归属（None+expect_fail 表失败）
SELF_CHECK = [
    (7.61, T_CANDIDATES, "Hispidulin", False),
    (12.61, T_CANDIDATES, "Tectorigenin", False),
    (22.36, T_CANDIDATES, "Hydroxygenkwanin", False),
    (4.23, F_CANDIDATES, None, True),           # F1: 全失败
    (11.95, F_CANDIDATES, "Cirsiliol", False),
    (17.28, F_CANDIDATES, "Tricin", False),
    (21.54, F_CANDIDATES, "Quercetin3,4'-dimethylEther", False),
]


def main():
    if len(sys.argv) == 1:
        for tR, cands, expected, fail in SELF_CHECK:
            run_case(tR, cands, expected, fail)
        print("\n自检通过：论文 Table 4-1~5-4 全部 7 峰裁决复现 ✅")
        return
    # CLI: python3 qsrr_retention.py 7.61 Hispidulin:-9.18,36 Tectorigenin:-8.91,30 ...
    tR = float(sys.argv[1])
    candidates = {}
    for item in sys.argv[2:]:
        if ":" in item:
            name, pair = item.split(":", 1)
            es, xah = map(float, pair.split(","))
            candidates[name] = (es, xah)
        else:
            raise SystemExit("候选格式: name:es,xah")
    ln_kE, rows = evaluate(tR, candidates)
    v = decide(ln_kE, rows)
    for name, es, xah, ln_kJ, re_ in rows:
        print(f"{name}\tES={es:.2f}\tXAH={xah:.0f}\tLn(k'J)={ln_kJ:.3f}\tRE={re_:.2f}%")
    print(f"裁决: {v['note']}")


if __name__ == "__main__":
    main()
