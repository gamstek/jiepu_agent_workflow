# 项目记忆 · 工作规则

## 提交纪律(用户硬性要求)
- **只有用户明确说"提交 / commit"时,才执行 `git commit`;**
- 提交范围:一旦用户明确要求提交,则包括 `jiepu_agent/memory/`(记忆库)、`result/`(会话存档)等**所有断面**一起提交;
- 其他任何时候(完成改造、新建/修改文件、修复 bug 等)一律**只保存在工作区,绝不自动 commit / push / 清理历史**;
- 不要主动替用户"整理/删改" git 历史;涉及 git 操作前默认先确认。

## 当前基线(2026-09-04,恢复到用户指定提交后)
- 工作区已恢复到提交 `d438d16`(用户指定);

## 前端改动纪律(用户硬性要求,2026-09-04)
- **所有前端改动只在 8006(dev)上进行,8000 的界面必须保持不动;**
- 8006 使用独立静态目录 `jiepu_agent/macfin/web/static_dev/`(通过环境变量 `WEB_STATIC_DIR` 指定),
  读取 `jiepu_agent/macfin/web/static/`(8000 用的原始界面)只读、不得改动;
- 要把改动"上线"到 8000 时,必须经用户明确指示(同步文件 + 如需重启 8000 也需用户确认)。

## 项目概要(速查)
- jiepu_agent:解谱 AI Agent(MS/MS → 黄酮结构,AGENT.md 宪法,multi-agent + 5 字段裁判 + 记忆系统);
- 前端:原始 Multi-Agent 控制台(static/index.html + app.js + styles.css,位于 jiepu_agent/macfin/web/static);
- 主开发会话记录:见 `.dsh/开发全过程总结.md`。
