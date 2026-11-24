---
name: flavonoid-ms3-annotation
description: 黄酮 MS3 半靶向注释（FlavonoidSearch 系统）——从黄酮 MS2/MS3 谱注释结构候选时必读。输入 [M+H]+ 母离子与候选苷元分子式，输出：IHD 启发式碎裂模式预判（低 IHD 重 C 环裂解、高 IHD 重小中性丢失）、MSMS-aglycone 剥糖注释（O-糖苷 → OH 替换，MS2(苷元) ≈ MS3(O-苷) 等价性）、表 S6 期望碎片验证（56 中性丢失 + A/B 环碎片精确质量）、S8 取代基增量匹配（[XOH]−H2O，含 novel 取代基经验规律）、Jaccard 打分与阈值判定。触发词：黄酮/类黄酮 MS3、MSMS-aglycone、IHD 启发式、MSMS-category、FlavonoidSearch、MS3 剥糖注释、黄酮苷元注释打分、S6 预测规则。边界：本 skill 只处理正离子 [M+H]+ 半靶向注释工作流；苷元级 MS2 结构解析（含负离子）用 flavonoid-msms，糖苷碎片归属用 flavonoid-glycoside-msms，异戊烯皂苷负离子体系用 prenyl-saponin-msms，甘草专属成分筛查用 licorice-ddtk-profiling。
---

# 黄酮 MS3 半靶向注释（FlavonoidSearch 系统）

**来源**：Akimoto N, Ara T, et al. *FlavonoidSearch: A system for comprehensive
flavonoid annotation by mass spectrometry*. Sci. Rep. 7 (2017) 1243（CC BY 4.0）。
蒸馏日期 2026-08-18，全量溯源见 [references/provenance.md](references/provenance.md)。

## 这个 skill 解决什么问题

在不知谱图对应什么化合物的情况下，从 ESI(+) MS2/MS3 谱半靶向注释植物提取物中的
黄酮类信号：**剥糖 → 定苷元 → 按类别预测期望碎片 → 与实测谱比对打分 → 排候选**。
论文用它在欧芹（36 峰）与 16 种蔬果中发现了 16 个新黄酮（含 5 个新取代基），
并给出与 CFM-ID/MetFrag/FingerID 对比的注释性能基准。

## 核心工作流（三步）

1. **算 IHD**：由 [M+H]+ 骨架分子式 CaHbOc+ 算 IHD = (2a+2−b)/2（[rules/ihd-heuristics.md](rules/ihd-heuristics.md)）
2. **剥糖定苷元**：MS2 找 O-糖苷的糖丢失序列 → MSMS-aglycone（苷元+低解离度取代基）
   → MS3 谱 ≈ 苷元标准品 MS2 谱（[rules/msms-aglycone.md](rules/msms-aglycone.md)）
3. **预测+打分**：查 S6 期望碎片（[rules/fragment-prediction.md](rules/fragment-prediction.md)）、
   S8 取代基增量匹配（[rules/o-substituents.md](rules/o-substituents.md)）、
   Jaccard > 0.3 注释 / > 0 判别苷元（[rules/scoring.md](rules/scoring.md)）

## 硬性规则（先读，冲突以此为准）

| 编号 | 规则 | 详文 |
|------|------|------|
| IH-1 | 注释前先由 [M+H]+ 分子式算 IHD，不许跳过类别预判直接猜碎片 | [ihd-heuristics.md](rules/ihd-heuristics.md) |
| IH-2 | IHD 分级绑定候选类别集：11.5 Coumestan；10.5 Flavone/Flavonol/Anthocyanidin/Isoflavone；9.5 Chalcone/2'-OH Chalcone/Flavanone/Dihydroflavonol/Isoflavanone/Pterocarpan；8.5 Flavan-3-ol/Isoflavan/Dihydrochalcone | 同上 |
| IH-3 | 低 IHD 优先 C 环裂解碎片，高 IHD 优先小中性丢失 + A/B 环取代基丢失；C 环裂解与小丢失不受 A/B 环甲氧基影响 | 同上 |
| MA-1 | MSMS-aglycone 变换：O-糖苷的糖换成 OH；OH/OMe/C-型取代基保留。MS3(O-苷) ≈ MS2(苷元) | [msms-aglycone.md](rules/msms-aglycone.md) |
| MA-2 | 无 MS3 能力时用 pseudo-MS3（源内碎裂 + CID/HCD）降级，并明示置信度下降 | 同上 |
| FP-1 | 期望碎片必须按 S6 四步查表：定类别 → 取 A/B 环取代基行 → 读 +/++ 标记 → 按公式算精确质量 | [fragment-prediction.md](rules/fragment-prediction.md) |
| FP-2 | A/B 环碎片公式一律按**无取代基**母核计算（S6 脚注 d）；q/p 标记的碎片质量须再加 prenyl/pyrano 取代基增量 | 同上 |
| OS-1 | 已知取代基增量 = [XOH]−H2O（如 Hex 162.0528）；**novel 取代基按全 [XOH] 增量观测**（欧芹 C10H16O5 等 5 例，[derived] 经验规律，须在结果中标注） | [o-substituents.md](rules/o-substituents.md) |
| OS-2 | 增量匹配无 S8 命中 → 未知取代基，走完整 419 项表 + SciFinder 新颖性核查 | 同上 |
| SC-1 | Jaccard > 0.3 才注释；> 0 即判别黄酮苷元（特异性 0.96–0.99） | [scoring.md](rules/scoring.md) |
| SC-2 | 质量容差：FT 0.01 Da，IT 0.2 Da；可执行件默认 0.01 | 同上 |
| FP-3 | "++" = essential fragment（每次测量必现），优先用于候选排序；"+" = 弱碎片只作佐证 | [fragment-prediction.md](rules/fragment-prediction.md) |

## 规则文件导航

| 文件 | 内容 |
|------|------|
| [rules/ihd-heuristics.md](rules/ihd-heuristics.md) | IHD 计算、四级分级表、4 条碎裂启发式、表 S4 强度趋势 |
| [rules/msms-aglycone.md](rules/msms-aglycone.md) | MSMS-aglycone 变换规则、MS2≈MS3 等价性、半靶向采集方法 |
| [rules/msms-category.md](rules/msms-category.md) | MSMS-category 分类体系（101 标准品 16 类）、2'-OH 查尔酮跨类陷阱 |
| [rules/fragment-prediction.md](rules/fragment-prediction.md) | S6 四步预测流程、56 中性丢失表、A/B 环碎片公式、+ /++ 语义 |
| [rules/o-substituents.md](rules/o-substituents.md) | S8 取代基增量规律、novel 例外、未知取代基推导流程 |
| [rules/scoring.md](rules/scoring.md) | Jaccard 打分、阈值、容差、性能基准与已知失败模式 |
| [rules/cases.md](rules/cases.md) | 欧芹 36 峰注释全流程案例 + 峰计算示例 |
| [references/flavonoid_ms3.py](references/flavonoid_ms3.py) | 可执行件：ihd/predict/match_loss/ms3_annotate + 14 项自检 |
| [references/provenance.md](references/provenance.md) | 规则→SI 表/页码映射、已知限制 |

## 可执行件用法

```bash
python3 references/flavonoid_ms3.py ihd C15H11O2+        # IHD = 10.5（flavone）
python3 references/flavonoid_ms3.py predict Flavonol OH  # 期望碎片模式（++ 优先）
python3 references/flavonoid_ms3.py predict Isoflavanone "OH / OH, OMe"  # 复合取代基键
python3 references/flavonoid_ms3.py match_loss 433.1135 271.0601  # Δ=162.0528 → Hexose
python3 references/flavonoid_ms3.py ms3 735.2127 C15H11O5+ # 剥糖+定苷元+取代基增量
python3 references/flavonoid_ms3.py --selftest          # 论文已知化合物 14 项自检
```

**注意**：`predict` 的取代基参数是 S6 行键，非 OH/OMe 组合类别用复合键
（如 `"OH / OH, OMe"` 表示 A 环 OH、B 环 OH 或 OMe）；不带组合键的类别（
Coumestan/Flavone/Flavonol/Anthocyanidin/Isoflavone/Chalcone/2'-OH Chalcone/
Flavanone/Dihydroflavonol）直接传 `"OH"`。可执行件嵌入的 S6 67 行、56 丢失、
33 个 S8 常用取代基均由 SI 表格程序化提取，未手工转录。

## 与既有 skill 的边界（去重声明）

| 本 skill 不管 | 归谁管 |
|---|---|
| 苷元级 HRAM 结构解析（含 [M−H]− 负离子、子离子归属验证） | flavonoid-msms |
| 糖苷键断裂、跨环裂解、糖链序列归属 | flavonoid-glycoside-msms |
| 异戊烯皂苷负离子 −55/−69/−86 体系 | prenyl-saponin-msms |
| 甘草专属成分类别筛查（亚硫酸盐加合物/甘草碱/皂苷链） | licorice-ddtk-profiling |
| 黄酮保留时间 QSRR 预测 | flavonoid-qsrr-rt |

本 skill 专管：**从 MS2/MS3 谱出发、按 IHD→类别→S6 期望碎片→Jaccard 打分
整条半靶向注释流水线**（正离子 [M+H]+），以及 MS3 采集方法设计。
