"""
元素精确质量数据库（IUPAC 单一同位素质量 / AME2020）

用于分子式枚举和精确质量计算。只含最常见有机元素，
扩展时从 AME 表添加即可。
"""

# (元素符号, 标称价态, 精确质量 Da)
ELEMENTS = [
    # 有机五元素 (CHNOPS)
    ("C", 4, 12.000000000),   # ¹²C, 定义基准
    ("H", 1, 1.007825032),    # ¹H
    ("N", 3, 14.003074005),   # ¹⁴N
    ("O", 2, 15.994914620),   # ¹⁶O
    ("P", 3, 30.973761998),   # ³¹P (也可是5价, 此处取3价用于RDBE)
    ("S", 2, 31.972071174),   # ³²S

    # 卤素
    ("F",  1, 18.998403163),  # ¹⁹F
    ("Cl", 1, 34.968852682),  # ³⁵Cl
    ("Br", 1, 78.918337601),  # ⁷⁹Br
    ("I",  1, 126.904472680), # ¹²⁷I

    # 常见金属加合
    ("Na", 1, 22.989769282),  # ²³Na
    ("K",  1, 38.963706487),  # ³⁹K

    # 其他常见
    ("Si", 4, 27.976926535),  # ²⁸Si (柱流失/衍生化)
    ("Se", 2, 79.916521800),  # ⁸⁰Se
]

# 原子价态 (用于 RDBE 和氢规则)
VALENCE = {sym: val for sym, val, _ in ELEMENTS}

# 精确质量字典
MASSES = {sym: mass for sym, _, mass in ELEMENTS}

# 一价原子 (H + 卤素, 用于 RDBE 公式中的 H†)
MONOVALENT = {"H", "F", "Cl", "Br", "I"}

# 三价原子 (N + P, 用于 RDBE 公式中的 N‡)
TRIVALENT = {"N", "P"}

# 电子质量 Da (用于 [M+H]+ → M 的换算)
ELECTRON_MASS = 0.000548580

# 常见加合离子的质量位移
ADDUCTS_POS = {
    "[M+H]+":       1.007825032 - ELECTRON_MASS,
    "[M+NH4]+":    18.034374132 - ELECTRON_MASS,
    "[M+Na]+":     22.989769282 - ELECTRON_MASS,
    "[M+K]+":      38.963706487 - ELECTRON_MASS,
    "[M+CH3OH+H]+":33.034039790 - ELECTRON_MASS,
    "[M+CH3CN+H]+":42.034374130 - ELECTRON_MASS,
}

ADDUCTS_NEG = {
    "[M-H]-":      -(1.007825032 - ELECTRON_MASS),
    "[M+HCOO]-":   44.997654690 - ELECTRON_MASS,
    "[M+CH3COO]-": 59.013304540 - ELECTRON_MASS,
    "[M+Cl]-":     34.968852682 + ELECTRON_MASS,
}
