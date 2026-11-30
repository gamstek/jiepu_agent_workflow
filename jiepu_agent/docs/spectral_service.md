# 独立 MS/MS 候选核验服务

部署目录 `/opt/jiepu-mass-spec`，systemd 单元 `jiepu-spectral.service`，监听服务器 `127.0.0.1:8018`。原项目和 8000/8006 服务保留。

## 访问

在本机 PowerShell 保持以下连接运行，然后打开 <http://127.0.0.1:8010>：

```powershell
ssh -i "C:\Users\王堉泉\Desktop\jiepu.pem" -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes -N -L 8010:127.0.0.1:8018 root@101.201.199.156
```

服务器端口通过 SSH 转发访问，未开放公网 HTTP 端口。服务提供 `/health`、`/ready` 和 `/docs`，任务通过 `POST /api/jobs` 创建，`GET /api/jobs/{id}` 查询，`POST /api/jobs/{id}/cancel` 取消。结果下载路径为 `/api/jobs/{id}/artifacts/report.html` 以及同目录的 `analysis_results.json`。

## 分析路径

在网页输入区直接粘贴 `batch_测试二_input` 的原始 `>compound / >parentmass / >ionization / >ms2peaks` 文本。服务自动识别文字内容的格式。`>ms2peaks` 作为明确的 MS2 标记，`>ionization` 提供加合物。复制文本中的 Markdown 行末反斜杠及 `\>` 转义可自动清理。

兼容格式未声明质量约定时，将 `parentmass` 原值作为前体离子 m/z 进行初始查询，并在 `mass_input_provenance` 标明这是默认解释、仍需核验，不记录成用户已确认的测量含义。原值不自动加减质子，也不使用标签修正；已有 `>mass_convention neutral_mass` 或 CSV 相应列仍按显式声明转换。普通结构化 JSON/API 输入继续要求明确元数据。CSV 的旧提示词和结构标签只作输入容器，均不传给模型。

网页提交的任务使用 **自主 Agent** 模式（API `options.mode=agent`）。API 的 `full` 固定流程和 `retrieval` 检索模式可用于对照。Agent 使用现有模型 API 的 JSON 输出作为经过校验的工具调用动作协议，不依赖模型提供商的原生 function-calling 功能。

当前 DeepSeek 接口偶尔把单步工具调用的 DSML 标记返回在 content 中，运行时只接受完整的单动作封套并按同一 Action 契约校验，不接受正文中夹带的调用、多动作或未知命令。每次读取技能后向模型提供原文全文；执行后保留 Core Rules、参数模板和技能版本，减少重复上下文；需要全文时模型可重新读取。调用模板采用本次任务上限，不能照抄 Quick Start 示例突破数量、超时和质量容差。

Agent 先查看十项质谱技能的目录，再按需读取原版 `SKILL.md` 全文。模型自主选择预处理、加合物质量计算、MoNA/GNPS、SIRIUS、MetFrag、MAGMa、SMILES 校验或覆盖率计算，读取工具真实输出后决定下一步，可检查失败、补充候选、结束或弃权。执行前必须读取相应技能，程序只执行许可清单中的原版包装脚本。模型不获得任意命令、文件路径、安装参数或测量值的修改权限。

网页默认每张谱最多 30 轮、15 分钟、累计 500000 token，可在检索与核验条件中调整。决策会多次调用已有模型 API，累计 token 按供应商返回 usage 计量，缺失或无效响应使用保守估算。超时、预算耗尽或模型错误保留部分结果。取消请求会在当前模型请求或工具操作停止后生效。

原始前体、加合物、极性和级别由宿主绑定。质量容差、候选数量和断键预算不能超出用户设定；预处理强度阈值采用用户指定值。新 SMILES 可作为明确标注的 Agent 假设登记，须通过结构和前体质量校验；最终选择还必须获得真实 MetFrag/MAGMa 碎片支持。工具分数不成为正确概率。

网页的当前任务卡片显示样品名称、状态和完整报告链接。页底历史列表使用 `>compound` 的名称和提交时间区分任务。报告包含完整调用表、技能快照、来源链接和候选证据。审计文件包括每谱 `agent_trace.json`、`skills_used/`、`agent-decision-NNN.request.json` / `.response.json` 和各工具 `.call.json`。不请求或展示模型思维链，不把 API 密钥写入记录。

Agent 模式直接运行原版谱库包装脚本，因此与固定模式的检索实现、缓存和输出格式分别记录，不能把两种模式的分数或完整性条件混为同一实验。Agent 的原始谱库 JSON 可在工具记录中下载；固定模式保留原有参考谱镜像报告。

以下是 `full` 固定流程：

1. 解析 JSON、CSV、MGF 或峰表文本；只保留测量字段，结构标签不进入计算。按上述输入约定读取 MS2、加合物与质量含义，并记录来源。
2. 中性质量仅在明确声明时按加合物转换为前体离子 m/z，同时保存原值。程序不会为迎合候选修改观测质量。
3. 查询 MoNA；用户勾选并授权上传预处理峰表时，同时查询 GNPS。分别保留候选、相似度、原始响应与检索完整性。
4. SIRIUS 推断分子式并计算碎裂树；中性丢失工具提供质量差证据。
5. 解析参考谱候选 SMILES，使用 RDKit 核对结构连通性、电荷与前体质量。MetFrag 对候选计算碎裂分数；没有可用谱库候选时，按 SIRIUS 首选分子式（或质量窗口）限量查询 PubChem，再计算 MetFrag。
6. MAGMa 对预算内候选计算断键子结构及匹配碎片。报告峰数和强度覆盖，不把覆盖率称为正确概率。
7. 已配置模型比较计算证据，仅能选择质量核对通过的候选 ID，也可以弃权。关闭模型时输出程序候选顺序，不将程序第一名冒充模型鉴定结果。

检索模式只执行第 1–3 步。完整核验首版支持 `[M+H]+` 和 `[M-H]-`，每批最多 25 张谱图，串行处理。默认每个工具 300 秒、Java 堆 1 GB、最多核验 5 个 MAGMa 候选；复杂谱可能超时并返回部分结果。

`batch_测试二_input` 的质量含义混合；自动接收全部记录不等于自动修正了其质量问题。界面不再要求手动统一选择质量约定；未标注记录的初始解释及不确定性会留在报告中。对 `session-v32-288` 仅转换中性质量仍有约 19.93 ppm 残差，不能使用标签反填精确质量。

## 工具和环境

| 组件 | 固定版本 / 来源 | 位置 |
| --- | --- | --- |
| 服务 Python | 现有 agent Python 3.12 的独立 venv，复用其只读依赖 | `venv/` |
| Google 包装脚本 | 原始 skill 随附许可和说明 | `app/vendor/google_mass_spectrometry/` |
| SIRIUS | 6.2.2 官方 Linux x64 包，含 Java 21 | `tools/sirius/` |
| ExtractTrees | 0.1.0，SHA256 固定于上游包装脚本 | `tools/ExtractTrees.jar` |
| MetFrag | 2.6.11 官方 release JAR | `tools/MetFragCommandLine-2.6.11.jar` |
| MAGMa | 1.3，commit `bfad0ccf165e4af0b9f69e4a0f9235c0b28576d3` | `tools/magma/` |
| 包装脚本依赖 | uv 按脚本 PEP 723 声明解析，含 RDKit 2026.9.1 | `cache/uv/` |

MoNA、GNPS、PubChem 当前代码使用公开接口，不要求自行申请密钥。模型综合使用服务器既有模型配置，调用产生的费用取决于该模型提供方；这不等同于免费复现。当前流程调用 SIRIUS 本地分子式与树计算，没有接入需要账户的 CSI:FingerID 云端结构检索。

SIRIUS 使用须遵守其 [6.2.2 许可条款](https://github.com/sirius-ms/sirius/blob/v6.2.2/LICENSE.txt)。方法参考 Dührkop et al., *Nature Methods* 2019, 16, 299–302；Böcker & Dührkop, *J. Cheminf.* 2016, 8, 5。当前固定旧版用于保持 Google 包装脚本兼容，升级需重新验证命令和输出格式。包装脚本的许可保留在 vendor 目录，不替代各计算工具自己的许可。

## 运维

```bash
systemctl status jiepu-spectral --no-pager
journalctl -u jiepu-spectral -n 80 --no-pager
curl -s http://127.0.0.1:8018/ready
systemctl restart jiepu-spectral
```

配置在 `/opt/jiepu-mass-spec/service.env`，只允许 root 和专用服务组读取。修改后重启新服务。模型密钥不写入源码、浏览器和分析请求存档。

服务用户为 `jiepu-spectral`。`/home/admin` 仅向该用户添加穿越目录的 ACL，以便运行现有 agent Python；未改动其包环境。systemd 对代码启用只读保护，写入仅允许 `data`、`tools`、`cache` 和临时目录。任务状态保存于 `data/jobs.sqlite`，任务产物按随机 ID 保存，重启时把未完成任务标记为 `interrupted`，不悄悄重跑或覆盖。

Alibaba Cloud Linux 的系统 bzip2 库名为 `libbz2.so.1`，SIRIUS 内置 CLP 求解器依赖 `libbz2.so.1.0`。部署在 `tools/compat/lib/libbz2.so.1.0` 建立指向 `/usr/lib64/libbz2.so.1.0.6` 的兼容链接，仅由工具子进程的 `LD_LIBRARY_PATH` 使用。SIRIUS 启动参数另设置 `-Xms128m -Xmx1024m`，覆盖原启动器的 2 GB 初始堆；Java 工作目录指向 `data/home`。

`/ready` 的文件检查用于检查安装就绪，实际化学功能以工具执行记录为准。每次分析保留 `.call.json`、stdout/stderr 日志、原始工具 JSON、模型请求/响应和 HTML 报告。网络错误、预算耗尽、工具失败分别记录，不能作为无匹配处理。

参考谱命中一个公开示例只能验证链路。正式准确率需要独立的带标签测试集，并区分同记录参考谱、不同实验参考谱及无参考谱情形；标签仅在离线评测阶段使用。参见 [在线检索与评测](network_retrieval.md)。

## 本次服务器验收（2026-11-29）

自主 Agent 网页任务 `cadcf67e310047bd9d20d48ab3e63840` 完成 15 轮决策、5 次真实工具调用，累计 134699 token，约 102 秒。模型选择了 `spectrum-preprocessing`、`adduct-mass`、`mona-spectral-search`、`metfrag`、`magma`，未调用 SIRIUS。MoNA 返回 10 条咖啡因参考记录（同一结构），模型选择咖啡因；MetFrag 解释 4 峰，模型自行选择 MAGMa 断键上限 2，解释 6 峰中的 4 峰、强度覆盖约 98.59%。这与固定流程默认断键上限 3 的结果应分开阅读。先读技能的检查曾拦截调用，模型随后读完说明并恢复执行，记录原样保留。

前两次开发联调分别暴露超限参数、MoNA 临时 DNS 失败、模型输出格式及上下文预算问题。原始任务记录保留为 `a7f38e45f6f64eddb5518a005b9633ed`、`29fd9504c4a2447286155acad23de78b`，未将弃权或预算停止计为结构鉴定成功。最终代码的检索与服务测试合计 63 项通过，网页脚本语法检查通过。以上公开例谱用于部署联调，不代表正式准确率。

完整任务 `6e66c9d9540e4dca8464342b6aae9a60` 使用公开咖啡因谱和相对强度阈值 0.001，MoNA、SIRIUS、MetFrag、MAGMa、中性丢失和已有模型全部成功。SIRIUS 首选分子式为 `C8H10N4O2`；MetFrag 解释 4 个碎片峰；MAGMa 解释 6 个预处理碎片峰中的 5 个，强度覆盖约 99.18%。模型选择质量核对通过的咖啡因候选，同时保留鉴定限制。

独立 GNPS 任务 `4e6eb46cc5374c0cb4a2150461429988` 也返回咖啡因候选（服务端分数 0.94，匹配 2 峰）；该联调显式降低为 `min_matches=2`，不能与默认 3 峰条件混用。120 秒预算内完成 30 条注释，仍有未知加合物记录和未核查记录，因此状态为 `partial`。默认完整验收使用 MoNA，未把 GNPS 的部分检索宣称为完整检索。

SIRIUS 433 个安装文件与官方 SHA256 对应压缩包的文件内容核对一致。MetFrag JAR 的 SHA256 为 `8c55322fbc706c76df109dd886257262029695837bb1fb2211d4b88d945d8cfb`，与 [官方发布清单](https://github.com/ipb-halle/MetFragRelaunched/releases/expanded_assets/v2.6.11) 一致；SIRIUS 压缩包 SHA256 见 [官方发布清单](https://github.com/sirius-ms/sirius/releases/expanded_assets/v6.2.2)。
