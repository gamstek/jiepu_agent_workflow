/* Shared pure helpers for the browser importer and its Node regression checks. */
((root) => {
  function combine(files) {
    const extraNames = new Set(["tool_calls.json", "model_calls.json"]);
    const extras = files.filter((f) => extraNames.has(f.name.toLowerCase()));
    const runs = files.filter((f) => !extraNames.has(f.name.toLowerCase()));
    if (!runs.length) throw new Error("请同时选择workflow.json或导出的运行记录，独立调用日志不能生成流程图。");
    if (extras.length && runs.length !== 1) throw new Error("补充独立日志时只能选择一条运行记录，避免混入其他运行。");
    if (new Set(extras.map((f) => f.name.toLowerCase())).size !== extras.length) throw new Error("选择了重复的工具或模型日志。");
    return runs.map(({name, document}) => {
      const copy = JSON.parse(JSON.stringify(document));
      const bundle = copy?.workflow || copy;
      if (!bundle || typeof bundle !== "object" || Array.isArray(bundle) || !bundle.state) throw new Error(`${name}缺少运行状态，请选择workflow.json或会话JSON。`);
      for (const extra of extras) {
        const key = extra.name.toLowerCase().replace(".json", "");
        if (!Array.isArray(extra.document)) throw new Error(`${extra.name}应为调用日志数组。`);
        if (Array.isArray(bundle[key]) && bundle[key].length && JSON.stringify(bundle[key]) !== JSON.stringify(extra.document)) throw new Error(`${extra.name}与运行记录自带日志不同，请单独核对后导入。`);
        bundle[key] = extra.document;
      }
      return {name, document: copy};
    });
  }
  function parse(value) {
    if (value && typeof value === "object") return value;
    if (typeof value !== "string") return null;
    if (value.startsWith("```")) value = value.slice(value.indexOf("\n") + 1).split("```")[0];
    try { return JSON.parse(value); } catch { return null; }
  }
  function analysis(value) {
    if (!value || typeof value !== "object") return null;
    const result = {};
    for (const key of ["analysis", "unresolved", "rejected", "requested_rule_topics", "headline", "sections", "candidate_assessments", "next_evidence_needed"]) {
      if (value[key] !== undefined && (!Array.isArray(value[key]) || value[key].length)) result[key] = value[key];
    }
    const candidates = (Array.isArray(value.candidates) ? value.candidates : []).filter((c) => c?.analysis).map((c) => ({candidate_id:c.candidate_id, analysis:c.analysis}));
    if (candidates.length) result.candidates = candidates;
    if (value.synthesis) result.synthesis = value.synthesis;
    return Object.keys(result).length ? result : null;
  }
  root.WorkflowRecordFiles = {combine, parse, analysis};
})(globalThis);
