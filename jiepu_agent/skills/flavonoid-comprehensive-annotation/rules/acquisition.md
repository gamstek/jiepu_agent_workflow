# AC 组规则：UHPLC-PDA-HRAM-MS 方法参数（复现级）

**来源**：SI §Materials and reagents + §UHPLC-PDA-MS instrument（p2-3）
**适用条件**：需要复现 FlavonQ-2.0v 工作流的色谱/质谱条件；或评估自家数据与该数据集的
可比性（FlavonQ 结果解读、与验证数据对照时先核对方法差异）。

## 规则 AC-1：色谱条件（原文逐项，p2）

- 仪器：LTQ Orbitrap XL + Accela 1250 二元泵 + PAL HTC Accela 自动进样器 + PDA 检测器
- 色谱柱：Hypersil Gold AQ RP-C18，**200 mm × 2.1 mm i.d.，1.9 µm**，配
  UltraShield 预柱过滤器；流速 **0.3 mL/min**
- 流动相：A = **0.1% 甲酸水（v/v）**，B = **0.1% 甲酸乙腈（v/v）**
- 梯度（线性）：4% B（0 min）→ **20% B @ 40 min** → **35% B @ 60 min** →
  **100% B @ 61 min**，保持 100% B 至 **65 min**
- 检测：UV-Vis 190–600 nm（PDA 全扫描，供紫外分类）

## 规则 AC-2：质谱条件（负离子模式，p3）

- 离子源：负 ESI；sheath gas 70、aux gas 15、sweep gas 15（arbitrary units）
- 喷雾电压 4.8 kV；毛细管温度 300 °C；毛细管电压 15 V；tube lens 70 V
- 质量范围 m/z 100–1,500；分辨率 30,000（FTMS）
- AGC：FTMS 2×10⁵、FT-MS/MS 1×10⁵；隔离宽度 1.5 amu；最大离子注入时间 500 ms

## 规则 AC-3：数据依赖 MSn 采集设计（p3）

- 选择最强离子做数据依赖扫描，给出其 **MS2、MS3、MS4** 产物离子
- 归一化碰撞能（NCE）**35%**
- 含义：本工作流的"三态裁决"依赖 MSn 数据——MS3/MS4 缺失会退化为 "(No MSn)" 状态
  （见 NQ-1），采集时优先保证目标峰的 MSn 覆盖

## 规则 AC-4 [derived]：方法适配纪律

- 换柱/仪器/流动相/梯度 → 保留时间顺序与峰归属参考性下降（与 flavonoid-qsrr-rt 的
  校准纪律一致）；但本 skill 的 NQ 组特征碎片离子为质谱维度，跨方法稳定
- 蓝莓验证数据（CS 组）的 RT 值仅在上述梯度下有意义；同 m/z 多峰排序判据（FW-3）
  需在本条件下复现

## 规则 AC-5：样本前处理与数据格式（主论文 p7389，原文）

- **样本前处理**：粉末 250 mg + 5.00 mL 甲醇/水（60:40, v/v），室温超声 60 min，
  IEC 离心 5000g × 15 min，上清过 0.45 μm PVDF 针式滤膜，**2 μL** 进样
- **DAD 数据**：RAW → Xcalibur 插件 MSGet 转文本 → MATLAB 读入
- **MS 数据**：RAW → 开源 ProteoWizard 转 mzXML → MATLAB 读入（"mzxmlread"）
- 开发环境：MATLAB R2012b + Compiler Runtime（FlavonQ 最终以独立程序分发，用户
  无需装 MATLAB）；PDR/PCA/SIMCA/FOAM 例程来自 Ohio University Harrington 组
- 应用：复现本数据集需同前处理（s/n 检出阈 10 与 CS-7 统计口径绑定）；DAD+MS
  双通道数据从采集起就要保持峰对齐（同一色谱峰的两模态数据）
