# MSMS-aglycone 规则（MA 组）—— 剥糖定苷元

> 来源：主文 §"Workflow of MS/MS data annotation"（MSMS-aglycone 定义与等价性）、
> §"Development of MSMS-aglycone"（Table 2）、SI Methods（MS3 采集方法）。
> 本组规则是本 skill 的**第 2 步**：从 MS2 谱剥掉 O-糖苷，得到 MSMS-aglycone，
> 再用 MS3 谱确认苷元。

## MA-1 变换规则（Table 2 + SI Methods）

MSMS-aglycone 指：**母离子经 MS2 去除 O-糖苷后，剩余"苷元 + 低解离度取代基"的组合**。
变换规则：

1. **O-糖苷 → 换成 OH**（糖是最高解离度取代基，MS2 中先掉；若 O-糖苷位于
   取代基与苷元之间，则整个取代基一并掉落）
2. **OH 保留**（不去除）
3. **OMe 保留**
4. **C-型取代基保留**（C-糖苷、C-prenyl、C-pyrano 与苷元以 C-C 键相连，MS2 不掉）

推论：O-糖苷的 MS2 谱 = [MSMS-aglycone 碎片] + [糖基碎片]，即一个谱同时给出
糖序列证据（碎片端）与苷元骨架证据（苷元端）。

## MA-2 MS2(苷元) ≈ MS3(O-苷) 等价性（本 skill 注释理论核心）

SI Methods 原文要点：**O-糖苷的 MS3 谱与其苷元的 MS2 谱本质上相同**
（"Essentially the same fragmentation was observed in MS2 of an MSMS-aglycone
and MS3 of its O-glycoside"）。

因此：
- 把 MSMS-aglycone 当"虚拟母离子"注释：其 m/z 命中已知苷元标准品 MS2 谱库
  （本文 101 标准品库）→ 苷元确认
- 无标准品时：MS3 谱与 S6 预测规则算出的期望碎片比对（见 fragment-prediction.md），
  匹配 Jaccard > 0.3 注释（见 scoring.md）
- **MS3 谱的高质量碎片信息可直接用于 2'-OH 查尔酮→黄烷酮类判别**等需要
  低丰度碎片裁决的场景（MS2 中这些碎片常被糖基信号淹没）

## MA-3 半靶向 MS3 采集方法（LTQ-FT 皮肤，SI Methods）

| 参数 | 值 |
|------|-----|
| 仪器 | LTQ-FT Ultra（FT-ICR）/ LTQ-Orbitrap（文中并列） |
| 全扫 | FT，分辨率 100,000（检出）与 12,500（一般测量） |
| MS2 | IT，top-5 前体（动态排除选最丰） |
| MS3 | IT，top-2 前体 |
| 动态排除 | repeat 3 次 / 30 s；exclusion 500 化合物、10 ppm 窗口、20 s 时长 |
| 色谱 | Agilent 1100/1200，TSK-gel ODS-100Z/V 柱，0.1% 甲酸水/乙腈，3→95% B 57 min |

**皮肤说明**：这些是论文 LTQ-FT 体系的值；三杆/飞行时间仪器上的动态排除
窗口与 MSn 层数按仪器能力适配（MA-2 等价性不依赖具体仪器）。

## MA-4 无 MS3 能力的降级方案（pseudo-MS3）

- **源内碎裂（in-source CID，高锥孔/高 CE）**：把 MS2 糖丢失提前到电离阶段，
  直接看到苷元碎片 → 一级谱即含 MSMS-aglycone 信息
- 再加一级 CID/HCD 获得"伪 MS3"谱
- **代价声明**：无 MSn 隔离时低丰度碎片（尤其 2'-OH 查尔酮的 C 环裂解离子）
  会漏检，Jaccard 偏低 → 注释置信度降级，结果中明示用了 pseudo-MS3
- 论文对 IT 仪器仍推荐真 MS3：MS3 谱的碎片信息显著多于仅 MS2（half-targeted 采集
  的收益点）

## 与欧芹案例的对应

欧芹 36 峰全部按此流程注释：MS2 中剥 Hex/Pen 等糖 → 得 5 个已知苷元家族
（apigenin 271.0601 / kaempferol 287.0550 / luteolin 287.0556 / diosmetin 301.0712 /
isorhamnetin 317.0661）与 2 个未知苷元（C16H13O7+ 317.066、C17H15O6+ 315.050）——
未知苷元的"疑似 isorhamnetin 异构体"结论即来自 MS3 谱与标准品比对（见 cases.md）。
