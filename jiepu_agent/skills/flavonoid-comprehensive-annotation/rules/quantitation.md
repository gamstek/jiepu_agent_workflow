# QT 组规则：黄酮定量（基于 UV-vis 谱，主论文算法层）

**来源**：主论文正文 p7395（§Quantitation）。FlavonQ-2.0v 的定量环节：
外标校准曲线 + 摩尔响应因子，基于 UV-vis 峰面积。
**适用条件**：黄酮注释后需要半定量/定量；或需要理解 FlavonQ 输出中的定量列语义。
定量只适用 DAD 数据（UV-vis 谱）；纯 MS 数据无法走本组规则。

## 规则 QT-1：每类用代表化合物做外标（原文数值，p7395）

用**一个代表化合物**代表一类做外标校准曲线（配合摩尔响应因子），而不是每化合物一根曲线：

| 黄酮类 | 代表外标 |
|--------|----------|
| HAD / flavone / flavonol 糖苷 | **Rutin**（quercetin 3-O-rutinoside） |
| Flavan-3-ols / 原花青素 | **Catechin** |
| Flavanones（黄烷酮） | **Hesperetin** |
| Anthocyanins（花青素） | **Cyanidin 3-O-glucoside** |
| Isoflavones（异黄酮） | **Genistein** |

- 理想情形：每类各用专属校准曲线（原文："Ideally separate calibration curves should be
  used to quantify the flavonoids of each flavonoid class"）
- 摩尔响应因子用于把代表物的响应折算到同类的其他化合物

## 规则 QT-2：定量基于 UV-vis 峰面积积分（原文，p7395）

- 峰面积积分方法见图 S2 示例色谱图（不同类不同颜色标注；f_θ 无视觉，仅登记）
- 输出：每个候选峰给出识别信息（主要离子 + 分子式）、峰面积、暂定定量值，自动导出
  电子表格供后续分析
- 定量对象是**峰**（候选），与 MS 注释的候选列表绑定；同峰多候选时定量结果共享峰面积

## 派生值清单

- 无 [derived]：本文件全部为主论文原文数值/叙述（status: 原始）
