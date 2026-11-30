"""Portable HTML/CSV report; all external annotations are escaped as untrusted data."""
import csv
import html
import json
from pathlib import Path


def esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def spectrum_svg(query, hit):
    reference = hit.get("reference_peaks") or []
    if not reference:
        return "<p>该服务未提供可绘制的参考谱；查看原始记录。</p>"
    maximum = max(p[0] for p in query + reference)
    qbase = max(p[1] for p in query)
    rbase = max(p[1] for p in reference)
    parts = ['<svg viewBox="0 0 900 270" role="img" aria-label="查询谱与参考谱镜像图">',
             '<line x1="35" y1="135" x2="875" y2="135" stroke="#475569"/>']
    for peaks, base, direction, color in ((query, qbase, -1, "#2563eb"), (reference, rbase, 1, "#d97706")):
        for mz, intensity in peaks:
            x, y = 35 + 840 * mz / maximum, 135 + direction * 105 * intensity / base
            parts.append(f'<line x1="{x:.2f}" y1="135" x2="{x:.2f}" y2="{y:.2f}" stroke="{color}"><title>m/z {mz:g}; intensity {intensity:g}</title></line>')
    parts += ['<text x="35" y="20">上：查询碎片谱；下：参考碎片谱（各自归一化）</text>',
              f'<text x="820" y="265">{maximum:.2f} m/z</text>', '</svg>']
    return "".join(parts)


def write_report(directory, results):
    directory = Path(directory)
    parts = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>在线谱库检索</title>',
             '<style>body{font:16px/1.6 system-ui;margin:32px auto;max-width:1100px;padding:0 20px;color:#172033}table{border-collapse:collapse;width:100%}th,td{border:1px solid #cbd5e1;padding:8px;text-align:left;overflow-wrap:anywhere}svg{width:100%;background:#f8fafc}code{overflow-wrap:anywhere}section{margin:36px 0}.muted{color:#64748b}summary{cursor:pointer}a{color:#1d4ed8}</style>',
             '<h1>在线谱库检索报告</h1><p>按来源分别排序；相似度不是结构正确率。候选结构仍需化学核验。未完整检索与未命中分别记录。</p>']
    fields = ("spectrum_id", "run_status", "incomplete", "source", "rank", "name", "smiles", "inchikey", "score",
              "matched_peak_count", "query_intensity_coverage", "precursor_error_ppm", "record_id", "source_url", "algorithm")
    csv_rows = []
    for result in results:
        parts.append(f'<section><h2>{esc(result["spectrum_id"])}</h2><p>状态：{esc(result["status"])}；检索不完整：{esc(result["incomplete"])}；耗时 {result["elapsed_seconds"]} 秒</p>')
        if result.get("error"):
            parts.append(f'<p>{esc(result["error"])}</p>')
        query_file = directory / result["artifact_directory"] / "query.json"
        query = json.loads(query_file.read_text(encoding="utf-8"))["measurement"]["peaks"]
        for source in result["source_results"]:
            candidates = source["candidates"]
            parts.append(f'<h3>{esc(source["source"])} · {esc(source["status"])}</h3><p>{esc("; ".join(source["issues"]))}</p>')
            parts.append('<table><tr><th>排名</th><th>候选名称 / 结构</th><th>相似度</th><th>匹配峰</th><th>强度覆盖</th><th>前体误差 ppm</th><th>记录</th></tr>')
            if not candidates:
                parts.append('<tr><td colspan="7">没有符合当前条件且带结构标识的直接匹配候选</td></tr>')
                csv_rows.append(dict(spectrum_id=result["spectrum_id"], run_status=result["status"], incomplete=result["incomplete"], source=source["source"]))
            hits = {h["record_id"]: h for h in source["hits"]}
            for c in candidates:
                coverage = c["query_intensity_coverage"]
                display_coverage = "未提供" if coverage is None else f"{100*coverage:.1f}%"
                parts.append(f'<tr><td>{c["rank"]}</td><td>{esc(c["name"])}<br><code>{esc(c["smiles"] or c["inchikey"] or c["inchi"])}</code></td><td>{c["score"]:.4f}</td><td>{c["matched_peak_count"]}</td><td>{display_coverage}</td><td>{c["precursor_error_ppm"]:.3f}</td><td><a href="{esc(c["source_url"])}" rel="noreferrer">{esc(c["record_id"])}</a></td></tr>')
                csv_rows.append(dict(spectrum_id=result["spectrum_id"], run_status=result["status"], incomplete=result["incomplete"], **{k: c.get(k) for k in fields if k in c}))
            parts.append('</table>')
            for candidate in candidates[:3]:
                hit = hits[candidate["record_id"]]
                parts.append(f'<details><summary>Top {candidate["rank"]} 谱图与未解释峰</summary>')
                parts.append(spectrum_svg(query, hit))
                unexplained = hit.get("unexplained_query_peak_indices")
                parts.append('<p>未匹配查询峰 m/z：' + (esc(", ".join(f"{query[i][0]:g}" for i in unexplained)) if unexplained is not None else "服务未提供") + '</p></details>')
            hints = [h for h in source["hits"] if not h["direct_match_eligible"]]
            parts.append(f'<p class="muted">另有 {len(hints)} 条预测谱、混合物或元数据不完整等提示，详见来源 JSON。</p>')
        parts.append('</section>')
    parts.append('</html>')
    (directory / "report.html").write_text("\n".join(parts), encoding="utf-8")
    with (directory / "candidates.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        # Prevent spreadsheet formula execution from remote annotations.
        writer.writerows({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                          for k, v in row.items()} for row in csv_rows)
