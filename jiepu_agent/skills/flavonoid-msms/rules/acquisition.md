# 采集与方法参数（论文复现规格）

**来源**：§3 Materials and Methods（p17）

## 规则 AC-1：样品与前处理

- 30 种黄酮（6 亚类）均购自 Sigma Aldrich，纯度 ≥90%
- 储备液：水/甲醇 1:1，1 mg/mL
- 进样液：稀释至 0.1 mg/mL（甲醇/水 1:1）

## 规则 AC-2：仪器与采集

| 参数 | 值 |
|------|-----|
| 质谱仪 | Orbitrap Elite（Thermo Fisher Scientific） |
| 离子源 | 加热 ESI 源（正/负离子模式） |
| 进样 | RS3000 UHPLC（Dionex）自动进样器，流速 10 µL/min |
| 扫描模式 | 先全扫描 50-500 m/z，data-dependent 自动选前体 |
| 隔离窗口 | 前体离子 2 m/z |
| 碎裂模式 | CID-MS/MS（无 CID 气腔的 Orbitrap Elite 用 N2 碰撞气） |
| 碰撞能量 | 0-50 eV 渐变，每 12 s 增加 1 eV |
| 单样品时长 | 10 min |
| 采集时间 | 0.25 min/扫描 |
| 分辨率 | FTMS 240,000 |
| 微扫描 | 2（最大离子累积 200 ms） |

## 规则 AC-3：论文报道的代表性碰撞能量（EBG 图例）

| 化合物 | PI m/z | 报道能量 | 模式 |
|--------|--------|---------|------|
| Rhamnetin | 317 | 32 eV | 正离子 |
| Isorhamnetin | 317 | 31 eV | 正离子 |
| Kaempferol | 287 | 31 eV | 正离子 |
| Fisetin | 287 | 32 eV | 正离子 |
| Chrysin | 255 | 35 eV | 正离子 |
| Daidzein | 255 | 30 eV | 正离子 |

> 注：论文谱图为多能量采集的展示点，非最佳能量推荐；EBG 绘制需要完整 0-50 eV 扫描。
