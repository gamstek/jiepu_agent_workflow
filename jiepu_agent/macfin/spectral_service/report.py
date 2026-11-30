import html
from pathlib import Path


def esc(value):
    return html.escape(str(value if value is not None else ""),quote=True)


def write_analysis_report(directory,results):
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>质谱候选核验报告</title>',
        '<style>body{font:16px/1.65 system-ui;max-width:1150px;margin:35px auto;padding:0 20px;color:#162238}table{border-collapse:collapse;width:100%;margin:15px 0}td,th{border:1px solid #cbd5e1;padding:8px;text-align:left;overflow-wrap:anywhere}code{overflow-wrap:anywhere}section{margin:40px 0}summary{cursor:pointer}.note{color:#52637c}</style>',
        '<h1>MS/MS 候选结构与核验证据</h1><p class="note">参考谱匹配、分子式推断及模拟碎裂均是候选证据。质量或覆盖率通过不代表唯一结构或立体化学确证。</p>']
    for result in results:
        parts.append(f'<section><h2>{esc(result["spectrum_id"])}</h2><p>处理状态：{esc(result["status"])} · 模式：{esc(result["mode"])}</p>')
        query = result["measurement"]
        parts.append(f'<p>查询前体：{query["precursor_mz"]:.8f} · {esc(query["adduct"])}</p>')
        provenance = query.get("mass_input_provenance",{})
        parts.append(f'<p>原始质量：{esc(provenance.get("original_value"))}；声明含义：{esc(provenance.get("declared_convention"))}</p>')
        if provenance.get('note'):
            parts.append(f'<p class="note">{esc(provenance["note"])}</p>')
        folder = result.get("artifact_directory")
        if folder and result['mode']=='agent':
            parts.append(f'<p><a href="{esc(folder)}/agent_trace.json">下载 Agent 调用记录</a> · <a href="{esc(folder)}/analysis.json">下载完整核验证据 JSON</a></p>')
        elif folder:
            parts.append(f'<p><a href="{esc(folder)}/retrieval/report.html" target="_blank" rel="noopener">参考谱候选、镜像图与检索明细</a> · <a href="{esc(folder)}/retrieval/candidates.csv">下载检索候选 CSV</a> · <a href="{esc(folder)}/analysis.json">下载完整核验证据 JSON</a></p>')
        if result["mode"] == "retrieval":
            parts.append('<p>本任务仅检索参考谱，候选与谱图比较请打开上方检索明细。</p>')
        model = result.get("model") or {}
        if model.get("summary"):
            parts.append(f'<h3>综合判断</h3><p>{esc(model["summary"])}</p>')
        if model.get("error"):
            parts.append(f'<p>模型分析未完成：{esc(model["error"])}</p>')
        parts.append(f'<p>最终选择：{esc(result.get("selected_candidate_id") or "未选择；保留候选或弃权")}</p>')
        parts.append('<h3>工具执行</h3><table><tr><th>步骤</th><th>执行状态</th><th>说明</th></tr>')
        retrieval = result["retrieval"]
        for source in retrieval.get("source_results",[]):
            parts.append(f'<tr><td>{esc(source["source"])}</td><td>{esc(source["status"])}</td><td>{esc("；".join(source["issues"]))}</td></tr>')
        for name,tool in result["tools"].items():
            data = tool.get("data",{})
            detail = tool.get("error") or data.get("top_formula_candidate") or data.get("status") or ""
            label=esc(name)
            if result['mode']=='agent' and folder and (Path(directory)/folder/(name+'.call.json')).is_file():
                label=f'<a href="{esc(folder)}/{esc(name)}.call.json">{esc(name)}</a>'
            parts.append(f'<tr><td>{label}</td><td>{esc(tool["status"])}</td><td>{esc(detail)}</td></tr>')
        parts.append('</table>')
        if result['mode']=='agent':
            agent=result.get('agent',{})
            parts.append(f'<h3>自主 Agent 执行</h3><p>决策轮数：{esc(agent.get("steps"))}；工具调用：{esc(agent.get("tool_calls"))}；累计 token：{esc(agent.get("used_tokens"))}；结束原因：{esc(agent.get("stop_reason"))}</p>')
            if folder:
                parts.append('<p>本次已读取的原版技能说明：'+ ' · '.join(f'<a href="{esc(folder)}/skills_used/{esc(name)}.md">{esc(name)}</a>' for name in agent.get('skills_read',{}))+'</p>')
            parts.append('<table><tr><th>轮次 / 动作</th><th>调用理由摘要</th><th>结果</th></tr>')
            # Trace is an artifact, never executable model text.
            trace_path=Path(directory)/(folder or '')/'agent_trace.json'
            import json
            trace=json.loads(trace_path.read_text(encoding='utf-8')) if trace_path.is_file() else {}
            for event in trace.get('events',[]):
                action=event.get('action',{});observation=event.get('observation',{})
                status='已载入技能说明' if event.get('status')=='skill_loaded' else event.get('status')
                detail=observation.get('error') or observation.get('result_ref') or observation.get('instruction') or observation.get('skill')
                parts.append(f'<tr><td>{esc(event.get("step"))} · {esc(action.get("action"))}<br>{esc(action.get("skill"))}</td><td>{esc(action.get("reason"))}<details><summary>参数</summary><code>{esc(json.dumps(action,ensure_ascii=False))}</code></details></td><td>{esc(status)}<br>{esc(detail)}</td></tr>')
            parts.append('</table>')
        parts.append('<h3>核验候选</h3><table><tr><th>候选</th><th>结构</th><th>前体误差 ppm</th><th>MetFrag 分数</th><th>MAGMa 峰数/强度覆盖</th></tr>')
        for candidate in result["candidates"]:
            coverage = (candidate.get("magma") or {}).get("coverage") or {}
            count = coverage.get("matched_peak_count")
            intensity = coverage.get("intensity_coverage")
            text = "未计算" if count is None else f'{count}/{coverage["total_peak_count"]}；{100*intensity:.1f}%'
            parts.append(f'<tr><td>{esc(candidate["candidate_id"])}<br>{esc(candidate["name"])}</td><td><code>{esc(candidate["smiles"])}</code></td><td>{candidate["validation"]["precursor_error_ppm"]:.3f}</td><td>{esc((candidate.get("metfrag") or {}).get("fragmenter_score"))}</td><td>{text}</td></tr>')
        parts.append('</table>')
        for candidate in result["candidates"]:
            if result['mode']=='agent':
                parts.append('<p>'+esc(candidate['candidate_id'])+' 来源：'+esc(', '.join(candidate.get('origins',[])))+'；'+ ' · '.join(f'<a href="{esc(e.get("source_url"))}" rel="noreferrer">{esc(e.get("source"))} {esc(e.get("record_id"))}</a>' for e in candidate.get('library_evidence',[]) if str(e.get('source_url') or '').startswith('https://'))+'</p>')
                parts.append('<p class="note">MAGMa 覆盖率所用峰表版本：'+esc((candidate.get('magma') or {}).get('spectrum_ref','未计算'))+'；预处理参数和原始峰表均保留在证据 JSON 中。</p>')
            magma = candidate.get("magma") or {}
            parts.append(f'<details><summary>{esc(candidate["candidate_id"])} 碎片证据</summary><table><tr><th>观测 m/z</th><th>碎片式</th><th>子结构 SMILES</th><th>断键代价</th></tr>')
            for peak in magma.get("explained_peaks",[]):
                parts.append(f'<tr><td>{esc(peak.get("mz"))}</td><td>{esc(peak.get("fragment_formula"))}</td><td><code>{esc(peak.get("fragment_smiles"))}</code></td><td>{esc(peak.get("bond_break_score"))}</td></tr>')
            parts.append('</table></details>')
        limitations = result["limitations"] + model.get("limitations",[])
        parts.append('<h3>限制与缺失</h3><ul>' + ''.join(f'<li>{esc(s)}</li>' for s in limitations) + '</ul></section>')
    parts.append('<footer class="note">计算工具：SIRIUS 6.2.2 / ExtractTrees 0.1.0、MetFrag 2.6.11、MAGMa 1.3（bfad0cc）；是否执行以上表和原始记录为准。SIRIUS：Dührkop et al., Nature Methods 2019, 16, 299–302；Böcker &amp; Dührkop, J. Cheminf. 2016, 8, 5。<a href="https://github.com/sirius-ms/sirius/blob/v6.2.2/LICENSE.txt" rel="noreferrer">SIRIUS 许可条款</a>。</footer></html>')
    (Path(directory)/'report.html').write_text('\n'.join(parts),encoding='utf-8')
