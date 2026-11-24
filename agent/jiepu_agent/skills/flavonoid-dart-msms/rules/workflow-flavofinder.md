# FlavoFinder 判定工作流（亚型 + 异构体全流程）

论文 Figure 5B 的判定树，蒸馏为可执行流程。FlavoFinder 软件（flavofinder.com，免费，SSI 程序）实现同一逻辑：导入 MS/tandem MS 离子表 → 自动判定亚型与异构体 → 即时出报告。

## 1. 判定树（Figure 5B 文字化）

```
① DART-MS1 全扫：
   [M+H]+ m/z > 450 → 黄酮候选排除（黄酮 MW 一般 < 410，论文文献锚点）
   450 截断线是"区分黄酮候选与其他化合物"的第一道筛
② 对分子离子做 CID MS2：
   产物离子分类：RDA 反应 / 交叉环裂解 / B 环丢失 / 中性丢失（H₂O、CO、CHO）
③ 用亚型碎裂规则（subtype-fragmentation.md 第 3 节判定表）比对：
   符合 → 确定苷元亚型；不符合 → 归入其他
④ 产物离子间筛 Δm/z = 15.02：
   有 → 甲氧基取代黄酮，选 [M−CH₃]+ 做 MS3（获得足够碎片）
   无 → 跳过 MS3
⑤ 全部 MS/MS 信号导入异构体诊断离子库（isomer-diagnostics.md）：
   按唯一特征碎片模式（Figure 5A）确定具体异构体
```

## 2. 关键判据汇总

| 判据 | 值 | 用途 |
|------|-----|------|
| 分子量截断 | MW < 410（m/z 450 为 MS1 截断线） | 黄酮候选筛选 |
| 甲氧基筛查 | Δm/z = 15.02（产物离子间差） | 甲氧基取代判定 → 决定是否走 MS3 |
| MS3 母离子 | [M−CH₃]+（MS2 基峰） | 甲氧基黄酮的碎裂信息补充 |
| 诊断离子 | 各异构体唯一（见 isomer-diagnostics.md） | 最终异构体确认 |

## 3. 实验条件速查（DART 参数）

| 参数 | 值 |
|------|-----|
| 离子源 | DART-SVP（Ion Sense）+ Vapur 接口 |
| 质谱 | Tribrid Orbitrap Fusion Lumos（Thermo） |
| 工作气体 | He 99.999%；待机 N₂ 99.999% |
| 进样 | 1 μL DIP-it tip；12 位 holder；0.3 mm/s |
| 模式 | 正离子 [M+H]+ |
| Orbitrap 分辨率 | 60,000 |
| 离子传输管温度 | 350°C |
| 最大注入时间 / AGC | 100 ms / 2×10⁵ |
| CID 能量 | 30-42 eV（手动调） |
| activation Q / 隔离窗 | 0.25 / 1 m/z |
| 重复 | n ≥ 6 |

## 4. 混合物分析流程（实际应用）

```
① 样品：75 mg 粉末 + 1.0 mL 丙酮/水(7:3)，FastPrep-24 4.5 m/s 60 s 机械化学提取
② 8000 rpm 离心 5 min → 上清 → 45°C 旋蒸去丙酮
③ 残水相依次萃取：石油醚 2×2 mL → 乙醚 2×2 mL → 乙酸乙酯 2×2 mL → 正丁醇 2×2 mL
④ 正丁醇相 60°C 蒸干 → 1 mL 甲醇复溶 → 加 1 μL 内标（acetyl rimantadine 0.1 mg/mL）
⑤ DART-MS1 → 按 §1 流程逐母离子 MS2/MS3 → FlavoFinder 报告
⑥ 定量：诊断离子峰面积 / 内标碎片峰面积 → 标准曲线
```

## 5. FlavoFinder 软件

- 网址：http://www.flavofinder.com（免费）
- 功能：两模块（flavonoid subtype / flavonoid isomer）+ 自动数据解析 + 即时报告
- 内置数据库：诊断产物离子 + 决策路径，持续更新扩展
- 验证：木豆叶/rooibos 茶/银杏叶实际样品的 FlavoReports 与人工分析结果一致

## 6. 纪律

- **m/z 450 是截断线不是硬边界**：MW<410 是文献锚点（[18,27,43]），边缘案例（如高度取代黄酮）留判断
- Δ15.02 筛查在**产物离子间**做（MS2 谱内两峰差），不是母离子差
- MS3 决策：仅当 MS2 发现 [M−CH₃]+ 时才做——避免无效实验
- 本工作流的"自动判定"依赖诊断离子库覆盖——库外新异构体需人工用碎裂规则推演（subtype-fragmentation.md）
