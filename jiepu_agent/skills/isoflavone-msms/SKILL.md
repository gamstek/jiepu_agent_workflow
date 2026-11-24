---
name: isoflavone-msms
description: "异黄酮类 ESI 离子阱多级质谱（ESI-MSn）低分辨解谱规则库（大豆苷/黄豆苷/染料木素苷及苷元的 MSn 裂解树 + 负离子甲酸加合双通道 + 名义质量丢失表）。蒸馏自方高等《淡豆豉异黄酮苷及其苷元的电喷雾离子阱质谱分析》第二军医大学学报 2013, 34(10): 1108-1115（Thermo LCQ Fleet 离子阱，±ESI，CID 35V）。触发场景：淡豆豉/大豆/葛根/豆科药材的异黄酮 MS 解谱；离子阱/低分辨质谱数据（名义质量）的黄酮类注释；ESi-MSn 多级裂解途径推断；大豆苷 417、黄豆苷 447、染料木素苷 433 及其苷元 255/285/271 的特征碎片判别；负离子模式下 [M+HCOO]− 甲酸加合离子峰的识别与双通道裂解。与既有 skill 边界：本 skill 是库中唯一针对低分辨离子阱（名义质量）数据的数据集；高分辨精确质量黄酮规则见 flavonoid-msms（苷元 HRAM 诊断离子）、flavonoid-glycoside-msms（正离子 RDA/亚类判定）、flavonoid-pmf-msms（多甲氧基）、flavonoid-ms3-annotation（MS3 剥糖，高分辨）、flavonoid-comprehensive-annotation（FlavonQ 工作流，含 puerarin/daidzein 单个 HRAM 数据点）、flavonoid-qsrr-rt（保留时间判别）；通用碎裂理论见 msms-decode。本 skill 提供的是 3 对大豆异黄酮的完整 MSn 裂解树（名义质量）与离子阱专属陷阱，与其他 skill 互补不重叠。"
---

# Isoflavone ESI-MSn 低分辨解谱规则库（淡豆豉异黄酮）

**Source**: 方高, 张鹏, 叶晓岚, 朱霞, 赵鑫*, 范国荣*. 淡豆豉异黄酮苷及其苷元的电喷雾
离子阱质谱分析. 第二军医大学学报, 2013, 34(10): 1108-1115（安徽中医药大学/第二军医大学；
CNKI 收录）
**Generated**: 2026-08-19（resource2skill 蒸馏）

## 核心思想

用 **LCQ Fleet 离子阱（低分辨）** ±ESI-MSn 对 3 对大豆异黄酮（苷 + 苷元，NMR 确证标品
>98%）做了完整的 MSn 裂解树分析。核心发现：① 正离子 O-葡萄糖苷 MS2 均丢 −Glu（−162）
得到苷元 [M+H]+；② **负离子模式一级谱以 [M+HCOO]− 甲酸加合离子出现**，MS2 双通道
（−HCOOH → [M−H]− 与 −Glu−HCOOH → 苷元 [M−H]−）；③ 苷元 MS1/MS2 = 糖苷 MS2/MS3
（等价性，可用于结构验证）；④ 离子阱陷阱：苷元 MS3 无响应。

## 使用方式（第 0 步：确认适用条件）

1. **确认分辨率**：本 skill 所有 m/z 为**名义质量**（离子阱低分辨）。高分辨数据 →
   用 flavonoid-msms / flavonoid-comprehensive-annotation 的精确质量规则，不要套本表。
2. **确认是异黄酮场景**：大豆苷/黄豆苷/染料木素苷及其苷元，或同骨架化合物
   （daidzein/glycitein/genistein 类似物如鹰嘴豆芽素 A、芒柄花素——甲氧基变体规则
   可外推，外推处标 [derived]）。其他黄酮类 → 转对应 skill。
3. 数据要求：需有 MSn 多级谱（MS2/MS3）。只有一级谱 → 只能做 [M+H]+/[M+HCOO]− 识别，
   不能做碎片裁决。
4. 流程：先 `rules/fragmentation.md`（裂解树对照）→ `rules/rules.md`（系统规律）→
   `rules/pitfalls.md`（低分辨陷阱）→ 数值用 `references/nominal_loss_lookup.py`
   或 calc_* 工具核对。

## 硬性规则（摘要，细则在各 rules/ 文件）

- **FR-1 正离子 O-糖苷统一路径**：MS1 [M+H]+ → MS2 丢 −Glu（−162）→ 苷元 [M+H]+
  （417→255、447→285、433→271）
- **FR-2 负离子甲酸加合双通道**：MS1 [M+HCOO]− → MS2 双通道 −HCOOH（→[M−H]−）与
  −Glu−HCOOH（→苷元 [M−H]−）（461→415/253、491→445/283、477→431/269）
- **LR-1 苷元等价性**：苷元 MS1/MS2 谱 = 糖苷 MS2/MS3 谱（基本一致）；苷元 MS3 无响应
  ——离子阱数据可用苷元谱直接替代糖苷 MS3 验证
- **LR-2 甲氧基指纹**：黄豆苷（6-OCH₃）正离子 −CH₃（285→270）、负离子 −CH₃（283→268）
- **PT-1 名义质量同值陷阱**：253→225 为 −CO（daidzein），269→225 为 −CO₂（genistein）
  ——低分辨下同一产物 m/z 可来自不同中性丢失，裁决须结合前体 m/z 与文献谱
- **PT-2 离子阱局限**：苷元 MS3 无响应、部分低丰度离子不出——缺峰 ≠ 不存在

## 文件地图

- `rules/acquisition.md` —— AC 组：LCQ Fleet 离子阱参数 + 样品制备 + MSn 方法
- `rules/fragmentation.md` —— FR 组：3 对化合物完整 MSn 裂解树（正/负离子，含特征离子表）
- `rules/rules.md` —— LR 组：系统裂解规律（丢失表 + 等价性 + 甲氧基指纹 + 外推）
- `rules/pitfalls.md` —— PT 组：低分辨陷阱与离子阱专属坑
- `references/nominal_loss_lookup.py` —— 可执行件：名义质量丢失计算器
- `references/provenance.md` —— 溯源表（规则 → 页码 → 状态）
