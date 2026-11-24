# 质谱解谱 Agent · 项目完整总结(2026-09 现状)

> 本文档为 8006 开发版(`agent/` 副本)的全部实现、演进与成果总结。
> 原始项目(8000)在提交 `d438d16` 上**冻结**,本版全部开发均在其**复制品** `agent/jiepu_agent/` 中进行,两者完全隔离。

---

## 1. 项目定位

**单谱(MGF/mzML/txt)→ 天然产物小分子(≤400 Da、以黄酮类为主)自主解谱 Agent**,按 6 阶段工作流运行:

```
谱图输入 → 谱图预处理 → 结构生成 → 结构验证 → 结构查看 → 报告输出
```

- 外观:遵循 `前端设计.pdf`(PPT 色板:主蓝 #0169CC、命中绿 #2E9A5D/#EEFBF2、结构红 #B22222、正文 #16120D、次要 #8A94A2);
- 流程:遵循 `解谱Agent任务规划.docx`(6 阶段 + 小模型/大模型两腿 + 白盒/黑盒验证 + 报告);
- 目标样例:`示例谱图_quercetin.mgf`(槲皮素,C15H10O7,[M+H]+ 303.05)。

---

## 2. 运行拓扑(当前生效)

| 服务 | 端口 | 作用 | 说明 |
|---|---|---|---|
| **8000** | 8000 | 原始 Multi-Agent 控制台(只读) | 冻结 `d438d16`,`static/` diff=0,永不改动 |
| **8006** | 8006 | 解谱 Agent Web(PPT 六步版) | `agent/` 副本,`WEB_STATIC_DIR=.../static_dev` |
| **FRIGID** | 18080 | 小模型:谱图→结构 top5(配置:512 采样/full/全谱峰) | OpenAI 兼容 `POST /v1/chat/completions` |
| **ICEBERG** | 18081 | ① SMILES→预测 MS/MS 谱 ② **MAGMa** 碎片枚举 | stdlib HTTP 服务(ICEBERG venv 跑) |
| **DeepSeek** | API | 大模型 main_agent(ReAct 工具循环)+ 分子式预测裁决 | `DEEPSEEK_API_KEY`(8000 进程环境继承) |

服务环境变量:`DEEPSEEK_API_KEY`、`WEB_STATIC_DIR`、`FRIGID_BASE`、`ICEBERG_BASE`。

---

## 3. 六步流程 · 实现细节

### ① 谱图输入
- **DeepSeek 式输入盒**:可**拖入**(整框 hover 蓝边)、**📎 选择文件**(唯一弹窗来源)、**直接写文字**(谱图来源/碰撞能/UV/MS 等补充信息);
- **附件卡**:`▤ 文件名 · 类型 大小 · 待解析/已解析 N 峰`,点击查看(原始文本预览弹窗)、✕ 删除、支持多个(最新一条解析);
- 白名单:仅 `.mgf/.mzml/.txt`(客户端+后端双重拦截,红色提示);
- 分子式输入卡(可留空;缺失 MS1 且预测失败会提示补分子式)。

### ② 谱图预处理
- **检查横条**:`MS1 是否存在 ✓ | MS2 峰数量(建议>5) 15个强峰/15峰 | 预测分子式 | [MS1+MS2 联合预测分子式] | 检查通过`;
- **大型交互谱图**(1600×430 宽幅):悬停气泡(m/z·强度·相对基峰·排名)、点击钉住(绿色 3px+大字 pin)、MS1/MS2 切换、坐标 20px 大字、横贯全宽;
- **分子式预测 = 工具辅助裁决(DeepSeek 式)**:
  1. 母离子判定:MS1 各峰 × [M+H]+/[M]+·/[M+Na]+ **按 MS2 中性丢失谱打分**(18.01 H₂O/46.01 CO+H₂O/28.03 CO/44.03 CO₂…)→ 选出 303.049([M+H]+),不再盲目取基峰(302.04 是 [M]+·);
  2. `enumerate_formulas(中性质量=302.043, CHNO, ppm8, DBE0-20)` → 候选表;
  3. 过滤:DBE 必须整数;**MS2 峰可解释性**(`annotate_fragments` 子式枚举,强度加权);同位素 M+1 匹配;
  4. 排序:峰可解释性 → ppm → 同位素;
  5. **LLM 只做终点裁决**(一次调用,从 ≤15 候选挑 1 + 置信 + 理由)
  - 实测:`C15H10O7 · 枚举+裁决 92-95`,响应带 `method/shortlist/pool_size`,可复算。

### ③ 结构生成(两条腿并行)
- **并行启动**:FRIGID 与 main_agent 同时跑(省串行 55s);
- **小模型 FRIGID**(`_frigid_top5`):512 采样、`mode=full`、全谱峰、去重按 tanimoto 精选 top5;实测 `sampled=512 · raw=108 · unique=108 · 13.5→54.8s`;每个候选 **公式=RDKit(SMILES)重算**、`smiles_valid`、`formula_match` 过滤(不符者进"已过滤"组灰显);
- **大模型 main_agent**(复用原版引擎,`WebBatchClient → build_query → 会话`):**防反问重试**(≤3 次新会话)+ **数据完整性声明**("单碰撞能/无离子模式/无来源=已全给,禁止反请补充")+ 效率约束(≤30 步);
- **合并算法** `mergeCands`:大小模型合并 → 去重 → **⚡重合标记** → **证据公式校验**(候选公式 vs 谱图证据公式:✓绿 / ⚠琥珀"谱图证据指向 xx")→ 按可信度排序;
- **公式统一与修复链**(三层):
  1. **清洁**(去 `</batch_result>`/引号/反引号);
  2. **词典**(`smiles_dict.py`:21 个常见黄酮名→规范 SMILES,全经 RDKit 验证);
  3. **模板生成**(`template_builder.py`:flavone/flavonol/isoflavone/flavanone/dihydroflavonol × 4'-OH/3'4'-OH/3'4'5'-OH 共 16 条,全部过 RDKit+公式校验);
  4. 全部候选展示 `MW 302.04 · [M+H]+ 303.05` 对照;
- **分组展示**:🤖 大模型(AI)推理结果(1 个,可解释)/ 🧪 小模型(FRIGID)端到端候选(通过 N · 过滤 M)/ 🚫 被过滤(灰卡);
- **会话专页**:`agent-console.html?sid=`(流式推理:User/Action/Observation/回答 + Token/Step 计数 + **子 Agent 任务面板**,仅本会话、不列全部历史)。

### ④ 结构验证
- 按 **可信度 / 分子量** 排序;候选卡可点击进入查看;卡上保留来源徽章、重合、公式校验。

### ⑤ 结构查看
- **三栏**:结构图(RDKit 大图)+「📈 预测谱 vs 实测谱(全屏对比)」| 候选信息+MW+SMILES+自评、峰可解释、光谱熵相似度 | 六维雷达;
- **六维雷达**:`大模型自评`(**派生值**:55+字段20+结构25−冲突10;标注"(派生)";缺失画**灰色空心点**不虚报)、`谱图质量`、`分子式准确度`、`峰可解释性`、`预测谱图吻合`(=**ICEBERG 光谱熵相似度 ×100**,自动填充)、`化学知识证据`;放大弹窗含逐维文字说明;
- **全屏对比页(上下两谱)**:上=实测谱(蓝)、下=ICEBERG 预测谱(红,同坐标、宽幅、20px 大字、无常驻标签、悬停气泡);**光谱熵相似度 = 0.4065**(`ms_entropy.calculate_entropy_similarity`,母离子区 ≥[M+H]+−2 已剔除,`precursor_mz=303.049`);点击任一图峰→另一图同 m/z 高亮(±0.02Da);
- **峰-子式标注谱图**(全宽):峰顶绿色子式标签,**固定行带排版**(按强度档 6 行,同行 >108px 冲突自动上移)+ 连接线;悬停看 m/z+公式;
- **碎片卡网格**(全量):每卡 `m/z + 结构小图(88px) + 子式 + ✓/≈`;点击→**大图浮层 340px**;来源两类:
  - 暴力割键命中 → 独立片段 SMILES 渲染;
  - **MAGMa 命中 → 整体结构红域高亮**(芳香碎片独立 SMILES 不可靠,改用权威原子集合);
  - 状态词:✓ 可解释(结构已切出/已定位·红域)/ ≈ 可解释(子式命中,结构未切出,琥珀)/ 未切出(灰)。

### ⑥ 报告输出
- 解谱思路(大模型 rationale)、核心峰归属(卡网格)、文献/知识证据(命中列表;挂引用待接入)、Top5 评分结构、雷达图;一键复制。

---

## 4. 识别引擎(后台)

### 4.1 谱图解析与检查(`macfin/spectrum/`)
- `parser.py`:MGF(含/不含 BEGIN IONS)、mzML(lxml)、裸"m/z 强度"文本(≥3 行兜底);
- `checks.py`:`run_checks`(MS1 存在、强峰 ≥4% 基峰、峰数)、`validate_formula_elements`、`_parse_formula_counts`;
- `fragmentation.py`:`annotate_fragments`(子式枚举+ppm 容差匹配,每峰 ≤3 候选);
- `scoring.py`:`compute_sixdim`(六维、overall=均值);
- `candidates.py`:`_rdkit_data`(解析/公式/质量)、`_score_pred_candidate`(大模型候选组装)、`_knowledge_score`;
- `fragmap.py`:暴力割键定位(剪枝键池、k≤5、预算 12s、**首个最小割即返回**;精确/近似 ±2 重原子;含 `fragment_smiles`/高亮 SVG);
- `smiles_dict.py`/`template_builder.py`(见上);
- `llm.py`(OpenAI 客户端)+ `molview.py`(RDKit→SVG)。

### 4.2 `macfin/web/solve_api.py` 端点
`POST /api/spectrum/upload`、`GET /api/spectrum/{id}`、`POST /api/spectrum/{id}/predict-formula`(工具辅助)、`/analyze`(轻量)、`/job`(大模型任务)、`GET /api/spectrum/job/{job_id}`、`/small-top5`(FRIGID)、`POST /api/spectrum/{id}/predict-spectrum`(ICEBERG+熵)、`GET /api/spectrum/{id}/annotations`、`GET /api/mol/svg`、`/api/mol/molecule`、`/api/mol/structure`、`/api/mol/fragment-map`(MAGMa 优先→暴力兜底)。

### 4.3 工具增强
- `annotate_peaks`(注册进 `MSMS_CALC_TOOLS`,8 个计算工具):一次调用标注全谱子式(替代逐峰 calc_exact_mass);实测槲皮素 15 峰全解释 0.2-3ppm。

---

## 4.5 大模型引擎 = 8000 原版内容(复用明细)

**重要**:8006 的"大模型解谱"没有重写——它就是 **8000 原版引擎的原文复用**(复制品 + 全量代码,`git diff d438d16 -- jiepu_agent` = 0 已验证)。以下内容全部来自 8000 原版,在 8006 副本中原样运行:

### (1) 引擎组成(原版文件,未改动)
| 文件/目录 | 职责 |
|---|---|
| `main_agent.py` | 主智能体:多轮 ReAct 循环(系统提示 + AGENT.md + 工具板 + 记忆/技能),`max_steps=40`、复读防护 |
| `main_multi_agent.py` / `main_agent_web` | 多智能体编排(子智能体并行/接力/冲突会议仲裁) |
| `sub_agent.py` | 子智能体基类(工具集继承 + 独立提示词) |
| `tool_agent.py` | 工具循环执行器:`register_tool_functions`(从签名+docstring 生成 function-calling schema)、`_register_skill`(SKILL.md→工具)、文件/终端/记忆/检索基建 |
| `batch_msms.py` | `WebBatchClient`(8006 job 用它建会话/发消息/等完成/取最终答案)+ `build_query` + `parse_batch_result` |
| `AGENT.md` | 宪法(见下) |
| `config/` | 各智能体默认配置(子智能体名单、技能目录等) |
| `skills/` | **蒸馏规则库**(黄酮类:多甲氧基异构体判据、C-糖苷、PMF、原花青素、皂苷;碎裂打分表/裁决器脚本) |
| `memory/` | **记忆库**:`EXPERIENCE/` 经验卡(如 `PMF-flavone母核判别-ZGC0735`、`TCMNPID0031357-母核-flavonol-quercetin`、`ZGC0101-204060-SMILES-nobiletin`…)、策略卡;`retrieval`/子智能体按需索检 |
| `macfin/tools/msms_calc.py` | 计算工具(**8006 侧仅追加** `annotate_peaks`,名单 7→8;其余原样) |

### (2) AGENT.md 宪法要点(模型被约束的规则)
1. **四步协议**:定分子式 → 定母核 → 定取代基(数量/位置)→ 分子式核对,不通过则**强制换大类重来**;
2. **禁联网/禁外部谱库**(PubChem/HMDB/Metlin),只用本地精确质量、峰表、化学规则;所有数值计算**必须调用工具,严禁心算**;
3. **母核裁决链**(通用判别,不查表二选一):先用分子式筛表枚举同 m/z 骨架候选(flavone/isoflavone=222、flavonol=238、flavanone/chalcone=224、dihydrochalcone=226,每甲氧基 +30;如 `C15H10O5 = apigenin/genistein/galangin`、`C16H12O5 = genkwanin/biochanin A`)→ 用脱水峰 vs RDA 通道定 C 环饱和 → 核对专属离子(如 flavonol 的 m/z 165/153、0,2A⁺);
4. **经验继承纪律**:禁止以"质量相同/谱图相似"跨化合物继承结构结论;记忆卡只继承**方法论**(判据/排除逻辑/失败教训),不允许把别的化合物的取代基位置/SMILES 直接套用;
5. **多碰撞能(20/40/60)综合**、按置信度排序的**中文化学式候选列表**、结论冲突时**子智能体开会仲裁**;
6. 子智能体分工:`spectrum_agent`(母离子/加合物/同位素/分子式枚举/氮律-DBE)、`fragment_agent`(中性丢失/互补离子/特征碎片/碎裂途径)、`retrieval_agent`(NIST/MoNA/记忆库交叉验证)。

### (3) 输出格式(解析自最终回答)
```
batch_result: {"molecular_formula": "C15H10O7",
               "mother_core": "flavonol (quercetin, 3,5,7,3',4'-pentahydroxyflavone)",
               "substituent_count": "5 OH groups",
               "substituent_position": "3,5,7,3',4'",
               "smiles": "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"}
```
- 原流程本质:**一个会话内多轮工具推理解完整谱**(不是"一次 LLM 调用出答案"),最后产出 5 字段;
- 8006 对解析结果的**再加工**:RDKit 重算公式(`formula_source=rdkit/model`)、`smiles_valid`、`model_formula_conflict`、派生自评、修复链(清洁/词典/模板)、证据公式比对、`MW/[M+H]+` 展示——**这些都是 8006 侧外壳,引擎本身未动**。

### (4) 8000 会话资产的复用
- job 走的会话与 8000 console 是**同一套数据源**(`/api/session/{id}` 事件流:user_message/step/tool_result/assistant_message + main_agent_last_usage 计数 + `/api/session/{id}/tasks` 子 Agent 任务);
- 8006 `app.py`(恢复 `daf6330` 版)自带 `/console`、`/solve`、`/api/subagents` 路由;8006 的 `static_dev/console.html` = 原控制台副本 → **`http://127.0.0.1:8006/console` 可直接查看/续聊每个解谱会话**;
- `agent-console.html` 是 8006 新增的**轻量会话专页**(同 API、只显示本会话 + 子 Agent 面板)。

### (5) 记忆/知识证据在结论中的体现
- 大模型候选卡与报告中的「**知识证据命中 N 条**」= 引擎检索记忆库经验卡的命中数(样例实测 0–2 条);
- 六维「化学知识证据」= 同一来源(记忆覆盖),由原版 `retrieval` 逻辑产生,8006 只做展示。

---

## 5. 已验证成果(槲皮素样例全链路)

| 环节 | 结果 |
|---|---|
| 上传/解析 | sid ✓,MS1 存在、15 强峰/15 峰、pass |
| 分子式预测 | `C15H10O7 · 枚举+裁决 92`(短名单含 C15H10O7 等 8 个,pool=8) |
| FRIGID | sampled=512 / unique=108 / top1 tanimoto 0.682(C15H10O7 ✓),filtered 噪声(甲烷/水等) |
| 大模型 | 防反问后**单次会话出** `C15H10O7 + 槲皮素 SMILES`,100 分;偶尔坏 SMILES → 修复链(词典/模板)→ 相同正解 |
| 证据校验 | 候选公式 vs 证据公式:C15H10O7 → ✓ 一致;错误自报(C13H8O7 等)→ ⚠+结构无效标注 |
| ICEBERG 预测 | 55 峰、母离子剔除、**光谱熵相似度 0.4065**、匹配 14/55(cosine 0.2525 参考) |
| 碎片定位 | 暴力 4-5 键 + **MAGMa**(4857 片段 0.28s):本谱子式 **全部命中**;展示=红域高亮/独立小图 |
| 六维 | 100/100/97/80+(派生自评+ICEBERG 熵),缺失=灰点 |
| 会话专页 | 流式 Action/Observation + 子 Agent 任务面板,同源 8006 |

---

## 6. 已知边界(如实)
1. **GLACIER cosine 黑盒**:状态"待接入"(ICEBERG 预测已接,余弦/熵已有,GLACIER 未部署);
2. **MAGMa 级精确 H-shift 匹配**、4+ 键组合仍可能"≈ 近似/未切出"(已降至极少);
3. **文献挂引用 / report 子智能体**:未实现(知识命中列表已有,引用格式待接入);
4. **多能量融合、碰撞能量/仪器信息解析、raw/文件夹/JCAMP 输入**:占位待接入(样例为单能量 CE35);
5. **大模型 SMILES 偶发非法**(芳香闭环写错):修复链兜底,但"参数记忆"无法 100% 清除(公共谱图数据);
6. **8006 副本的 memory 是复制快照**:与 8000 后续经验不自动同步(分离代价);
7. 前端诸多"效果图"经 RDKit/ImageMagick 离线渲染,线上以浏览器为准。

---

## 7. 工程治理
- **提交纪律**:仅用户明示"提交/commit"才 `git commit`(提交范围含 memory/、result/ 全断面);平时只保存在工作区;
- **8000 冻结**:`git diff d438d16 -- jiepu_agent` = 0;`static/` 字节一致;
- **8006 独立**:`agent/jiepu_agent/`(`.gitignore` 已加 `/agent/`),`WEB_STATIC_DIR` 指向其 `static_dev/`(index.html+ppt.css+ppt.js 全重写版 + 预览图 + agent-console 会话页);
- **质量保障**:每次改动过 node 语法检查 + **jsdom 真实 DOM 全链路回归**(上传→解析→渲染→跳转;曾据此抓到 `top8 is not defined` 等 stub 漏检的运行时错误)+ 端点 curl 验证;页面内建**错误红条**与**版本+点击数角标**(`前端已加载 v…✓ · 点击 N`)。

## 8. 关键文件索引(agent 副本)
```
agent/jiepu_agent/
├─ iceberg_srv.py                     # 18081:ICEBERG 预测 + MAGMa 碎片枚举(缓存)
├─ macfin/web/app.py                  # 挂 solve_router + /console /solve /api/subagents + WEB_STATIC_DIR
├─ macfin/web/solve_api.py            # 全部 API(预测/FRIGID/job/预测谱/碎片定位/修复链)
├─ macfin/web/static_dev/             # 前端(重写版)+ agent-console.html/js + 预览图
├─ macfin/spectrum/                   # parser/checks/fragmentation/scoring/candidates/molview/llm
│    ├─ fragmap.py                    # 剪枝暴力割键(MAGMa 兜底层)
│    ├─ smiles_dict.py                # 词典修复(21)
│    └─ template_builder.py           # 模板生成(16)
├─ macfin/tools/msms_calc.py          # +annotate_peaks(8 工具)
└─ models/ICEBERG                     # 本地 :18081 权重/脚本(只读复用)
```
