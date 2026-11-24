/* 质谱解谱 Agent 前端(重写版) — 接口全部与 8006 后端一一对应
   结构:工具函数 → 状态 → 视图(1输入/2预处理/3生成/4验证/5查看/6报告) → 浮层(附件/会话/雷达/全屏对比) */
(function () {
  "use strict";

  /* ================= 工具 ================= */
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));
  const extOf = (n) => (/\.([^.]+)$/.exec(String(n || "").toLowerCase()) || [])[1] || "";
  const sizeStr = (n) => n < 1048576 ? (n / 1024).toFixed(2).replace(/\.?0+$/, "") + " KB" : (n / 1048576).toFixed(1) + " MB";
  const normSmiles = (s) => String(s || "").replace(/\s+/g, "").toLowerCase();
  const DIMS = ["大模型自评", "谱图质量", "分子式准确度", "峰可解释性", "预测谱图吻合", "化学知识证据"];
  const ALLOWED = ["mgf", "mzml", "txt"];

  /* ================= 状态 ================= */
  const state = {
    sid: null, ms1: [], ms2: [], checks: null, nPeaks: 0,
    formula: "", small: [], smallFiltered: [], all: [], result: null,
    selected: null, jobDone: false, selPeak: null, evidenceFormula: null,
  };
  const specSims = {};   // smiles -> {cosine,...}
  const attachments = [];

  /* ================= 步骤导航 ================= */
  function go(n) {
    for (let i = 1; i <= 6; i++) {
      const v = $("view-" + i);
      if (v) v.classList.toggle("hidden", i !== n);
      const s = document.querySelector('.step[data-step="' + i + '"]');
      if (s) { s.classList.toggle("active", i === n); s.classList.toggle("done", i < n); }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  document.querySelectorAll("#steps .step").forEach((s) => { s.onclick = () => go(Number(s.dataset.step)); });

  /* ================= 1 谱图输入:附件 ================= */
  const DOC_ICON = '<svg width="34" height="40" viewBox="0 0 34 40"><rect x="1" y="1" width="32" height="38" rx="6" fill="#2f80ed"/><path d="M9 10h16v3H9zM9 17h16v3H9zM9 24h10v3H9z" fill="#fff"/></svg>';
  const setStatus = (t, bad) => { const s = $("file-status"); s.textContent = t; s.style.color = bad ? "#b22222" : ""; };
  const readText = (f) => new Promise((res) => { const r = new FileReader(); r.onload = () => res(String(r.result || "")); r.readAsText(f); });

  async function acceptFile(f) {
    if (!ALLOWED.includes(extOf(f.name))) { setStatus("仅支持谱图文件(mgf / mzML)或文本文件(txt),当前:" + f.name + " 已拦截", true); return; }
    setStatus("");
    const text = await readText(f);
    attachments.push({ file: f, name: f.name, size: f.size || (text || "").length, text, parsed: null });
    renderAttach();
  }
  function renderAttach() {
    const wrap = $("file-list");
    wrap.innerHTML = attachments.map((a, i) => {
      const meta = (extOf(a.name) || "FILE").toUpperCase() + " " + sizeStr(a.size) + (a.parsed ? " · 已解析 " + a.parsed.n + " 峰" : " · 待解析");
      return `<div class="attach-item" data-view="${i}" title="${esc(a.name)}">
        <span class="doc-ic">${DOC_ICON}</span>
        <span class="dt"><span class="nm">${esc(a.name)}</span><span class="meta ${a.parsed ? "ok" : ""}">${meta}</span></span>
        <button class="del" data-del="${i}" title="移除">✕</button>
      </div>`;
    }).join("");
    wrap.querySelectorAll(".attach-item").forEach((el) => {
      el.onclick = (e) => { if (!e.target.closest(".del")) openFileModal(attachments[Number(el.dataset.view)]); };
    });
    wrap.querySelectorAll(".del").forEach((b) => { b.onclick = () => { attachments.splice(Number(b.dataset.del), 1); renderAttach(); }; });
  }
  function openFileModal(a) {
    if (!a) return;
    $("file-modal-title").textContent = a.name;
    $("file-modal-meta").textContent = sizeStr(a.size) + (a.parsed ? " · 已解析(MS1 " + a.parsed.ms1 + " · MS2 " + a.parsed.n + " 峰)" : " · 未解析(原始文本预览)");
    $("file-modal-body").textContent = a.text || "(空)";
    $("file-modal").classList.remove("hidden");
  }
  $("close-file-modal").onclick = () => $("file-modal").classList.add("hidden");
  $("file-modal").onclick = (e) => { if (e.target === $("file-modal")) $("file-modal").classList.add("hidden"); };

  const fi = $("file-input");
  $("pick-file").onclick = () => fi.click();
  $("compose").ondragover = (e) => { e.preventDefault(); $("compose").classList.add("dragover"); };
  $("compose").ondragleave = () => $("compose").classList.remove("dragover");
  $("compose").ondrop = (e) => {
    e.preventDefault();
    $("compose").classList.remove("dragover");
    if (e.dataTransfer.files[0]) acceptFile(e.dataTransfer.files[0]);
  };
  fi.onchange = () => { if (fi.files[0]) acceptFile(fi.files[0]); };
  $("formula-input").oninput = (e) => { state.formula = e.target.value.trim(); };

  /* ================= 2 谱图预处理 ================= */
  let msTab = "1";

  function spectrumSVG(peaks, selMz, opts) {
    const O = opts || {};
    if (!peaks || !peaks.length) return '<p class="field-help">谱图数据未载入</p>';
    const W = 1600, H = 430, L = 84, R = 50, T = 44, B = 66;   // 宽幅画布:横贯屏幕,文字按比例不形变
    const maxI = Math.max(...peaks.map((p) => p.intensity)) || 1;
    const maxMz = Math.max(...peaks.map((p) => p.mz)) || 100;
    const x = (v) => L + (v / maxMz) * (W - L - R);
    const y = (i) => H - B - (i / maxI) * (H - T - B);
    const stemCol = O.stemColor || "#0169cc";
    let svg = `<svg viewBox="0 0 ${W} ${H}" class="spec-svg"><rect width="${W}" height="${H}" fill="#fbfcfe"/>`;
    for (let g = 0; g <= 4; g++) {
      const gy = T + g / 4 * (H - T - B);
      svg += `<line x1="${L}" y1="${gy}" x2="${W - R}" y2="${gy}" stroke="#eef1f5"/>`;
      svg += `<text x="${L - 10}" y="${gy + 6}" fill="#8a94a2" font-size="20" text-anchor="end">${100 - g * 25}%</text>`;
    }
    for (let t = 0; t <= 10; t++) {
      const tx = L + (t / 10) * (W - L - R);
      svg += `<text x="${tx}" y="${H - B + 24}" fill="#8a94a2" font-size="20" text-anchor="middle">${(maxMz * t / 10).toFixed(1)}</text>`;
    }
    const sorted = peaks.slice().sort((a, b) => b.intensity - a.intensity);
    const labelsMode = O.labels || "top";
    const fmap = O.formulas || null;
    const top8 = new Set(sorted.slice(0, 8).map((p) => p.intensity));
    // 子式标签:固定行带(按强度档),同行冲突上移
    const bandYs = [36, 86, 136, 186, 236, 286];
    const bandBusy = [];
    const bandMap = {};
    if (fmap) {
      const lab = sorted.filter((p) => fmap[Number(p.mz).toFixed(3)] !== undefined || fmap[Number(p.mz).toFixed(2)] !== undefined);
      for (const p of lab) {
        const pct = p.intensity / maxI * 100;
        let tier = pct >= 70 ? 0 : pct >= 45 ? 1 : pct >= 25 ? 2 : 3;
        const pxb = x(p.mz);
        let placed = false;
        for (let t = tier; t < bandYs.length; t++) {
          if (!bandBusy[t] || bandBusy[t].every((ox) => Math.abs(ox - pxb) > 108)) {
            (bandBusy[t] = bandBusy[t] || []).push(pxb);
            bandMap[Number(p.mz).toFixed(2)] = bandYs[t];
            placed = true;
            break;
          }
        }
        if (!placed) { (bandBusy[bandYs.length - 1] = bandBusy[bandYs.length - 1] || []).push(pxb); bandMap[Number(p.mz).toFixed(2)] = bandYs[bandYs.length - 1]; }
      }
    }
    peaks.forEach((p) => {
      const px = x(p.mz), py = y(p.intensity);
      const sel = selMz != null && Math.abs(p.mz - selMz) < 0.01;
      const pct = (p.intensity / maxI * 100).toFixed(1);
      const rank = sorted.findIndex((q) => Math.abs(q.mz - p.mz) < 0.01) + 1;
      svg += `<g class="peak ${sel ? "sel" : ""}" data-mz="${p.mz}" data-i="${p.intensity}" data-pct="${pct}" data-rank="${rank}">`;
      svg += `<line class="stem" x1="${px}" y1="${H - B}" x2="${px}" y2="${py}" stroke="${sel ? "#2e9a5d" : stemCol}" stroke-width="${sel ? 4 : 2.4}"/>`;
      svg += `<circle class="pt" cx="${px}" cy="${py}" r="${sel ? 8 : 4.5}" fill="${sel ? "#2e9a5d" : stemCol}"/>`;
      if (fmap) {
        const fval = fmap[Number(p.mz).toFixed(3)] || fmap[Number(p.mz).toFixed(2)];
        if (fval !== undefined) {
          const lw = 132;
          const ly = bandMap[Number(p.mz).toFixed(2)] != null ? bandMap[Number(p.mz).toFixed(2)] : py - 44;
          svg += `<line x1="${px}" y1="${ly + 31}" x2="${px}" y2="${Math.max(py, ly + 31) }" stroke="rgba(46,154,93,.55)" stroke-width="1.2"/>`;
          svg += `<rect class="lb" x="${px - lw / 2}" y="${ly}" width="${lw}" height="31" rx="7" fill="rgba(46,154,93,.92)"/>`;
          svg += `<text class="lbt" x="${px}" y="${ly + 22}" fill="#fff" font-size="19" font-weight="700" text-anchor="middle">${fval}</text>`;
        }
      } else if (top8.has(p.intensity)) {
        const lw = 118;
        svg += `<rect class="lb" x="${px - lw / 2}" y="${py - 36}" width="${lw}" height="27" rx="7" fill="${sel ? "rgba(46,154,93,.92)" : "rgba(217,119,6,.9)"}"/>`;
        svg += `<text class="lbt" x="${px}" y="${py - 16}" fill="#fff" font-size="18" text-anchor="middle">${p.mz.toFixed(2)}</text>`;
      }
      if (sel) {
        const pinY = py > 80 ? py - 4 : py + 24;
        svg += `<text class="pin" x="${px + 10}" y="${pinY}" fill="#2e9a5d" font-size="20" font-weight="700">${p.mz.toFixed(3)} · ${pct}% · #${rank}</text>`;
        if (O.guide) {
          svg += `<line class="spec-guide" x1="${px}" y1="${T}" x2="${px}" y2="${H - B}"/>`;
          svg += `<rect x="${px - 52}" y="${T - 6}" width="104" height="22" rx="6" fill="rgba(242,193,78,.95)"/>`;
          svg += `<text class="spec-label" x="${px}" y="${T + 9}" text-anchor="middle">= m/z ${p.mz.toFixed(3)}</text>`;
        }
      }
      svg += `</g>`;
    });
    if (O.series && O.series.length) {
      const smax = Math.max(...O.series.map((x) => x.intensity)) || 1;
      for (const sp of O.series) {
        const px = x(sp.mz);
        const py = H - B - (sp.intensity / smax) * (H - T - B);
        svg += `<line x1="${px}" y1="${H - B}" x2="${px}" y2="${py}" stroke="${sp.color || "#b91c1c"}" stroke-width="1.8" opacity="0.9"/>`;
      }
      svg += `<rect x="${L}" y="4" width="250" height="32" rx="7" fill="rgba(185,28,28,.13)"/>`;
      svg += `<text x="${L + 10}" y="26" fill="#b91c1c" font-size="20" font-weight="700">─ ${O.seriesLabel || "预测谱(红)"}</text>`;
    }
    svg += `<text x="${L}" y="${H - B + 38}" fill="#9aa3af" font-size="17">MS${msTab} · 基峰 ${maxI.toLocaleString()}${O.title ? " · " + O.title : ""}</text>`;
    svg += `<text x="${W - R}" y="${H - B + 38}" fill="#8a94a2" font-size="22" text-anchor="end" font-weight="700">m/z</text></svg>`;
    return svg;
  }

  function bindHover() {
    const tip = $("spec-tooltip"), plot = $("spectrum-plot");
    document.querySelectorAll("#spectrum-plot .peak").forEach((g) => {
      g.onmouseenter = (e) => {
        tip.innerHTML = `<b>m/z ${Number(g.dataset.mz).toFixed(3)}</b><br/>强度 ${Number(g.dataset.i).toLocaleString()}<br/>相对基峰 ${g.dataset.pct}% · 排名 #${g.dataset.rank}`;
        tip.classList.remove("hidden");
        const r = plot.getBoundingClientRect();
        tip.style.left = Math.max(4, Math.min(e.clientX - r.left + 12, r.width - 190)) + "px";
        tip.style.top = Math.max(4, e.clientY - r.top + 12) + "px";
      };
      g.onmouseleave = () => tip.classList.add("hidden");
      g.onclick = () => { state.selPeak = Number(g.dataset.mz); renderPlot(); };
    });
  }
  function renderPlot() {
    const peaks = msTab === "1" ? state.ms1 : state.ms2;
    if (state.selPeak == null && peaks.length) state.selPeak = peaks.reduce((a, b) => (b.intensity > a.intensity ? b : a)).mz;
    $("spectrum-plot").innerHTML = spectrumSVG(peaks, state.selPeak);
    bindHover();
  }
  function renderChecks() {
    const c = state.checks || {};
    $("chk-ms1").textContent = c.ms1_present ? "存在 ✓" : "缺失(提示风险)";
    $("chk-peaks").textContent = `${c.strong_peak_count ?? "—"} 个强峰 / ${state.nPeaks} 峰${state.nPeaks > 5 ? "" : "(峰数较少,预测错误风险)"}`;
    $("s2-state").textContent = c.pass_checks ? "检查通过" : "未通过";
    const w = $("s2-warn");
    const msg = (c.diagnostics || []).join(" ");
    w.textContent = msg; w.classList.toggle("hidden", !msg);
  }
  $("ms-tabs").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    msTab = b.dataset.ms; state.selPeak = null;
    document.querySelectorAll("#ms-tabs button").forEach((x) => x.classList.toggle("active", x === b));
    renderPlot();
  };
  $("to-step2").onclick = async () => {
    const src = attachments.length ? attachments[attachments.length - 1].file : null;
    if (!src) { setStatus("请先选择/拖入谱图文件(mgf / mzML / txt)", true); fi.click(); return; }
    $("to-step2").disabled = true;
    try {
      const fd = new FormData();
      fd.append("file", src, src.name);
      const r = await fetch("/api/spectrum/upload", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) { setStatus(j.detail || "解析失败", true); return; }
      state.sid = j.spectrum_id; state.checks = j.checks; state.nPeaks = j.n_peaks || 0;
      const la = attachments[attachments.length - 1];
      if (la) { la.parsed = { n: j.n_peaks, ms1: j.ms1_count || 0 }; renderAttach(); }
      const d = await (await fetch(`/api/spectrum/${state.sid}`)).json();
      state.ms1 = d.ms1 || []; state.ms2 = d.ms2 || [];
      renderChecks(); renderPlot(); go(2);
    } finally { $("to-step2").disabled = false; }
  };
  $("predict-btn").onclick = async () => {
    const btn = $("predict-btn");
    btn.disabled = true;
    $("chk-formula").textContent = "预测中…";
    try {
      const r = await fetch(`/api/spectrum/${state.sid}/predict-formula`, { method: "POST" });
      const j = await r.json();
      if (!r.ok) { $("chk-formula").textContent = "预测失败:" + (j.detail || ""); return; }
      state.formula = j.formula; $("formula-input").value = j.formula;
      state.evidenceFormula = j.formula;
      $("chk-formula").textContent = `${j.formula} · ${j.method === "enumeration+llm" ? "枚举+裁决" : "LLM"} ${j.confidence ?? "—"}`;
    } finally { btn.disabled = false; }
  };
  $("back-step1").onclick = () => go(1);

  /* ================= 3 结构生成 ================= */
  function addStep(box, t, cls) {
    const el = document.createElement("div");
    el.className = "step-row " + (cls || "");
    el.innerHTML = `<span class="dot"></span><span>${esc(t)}</span>`;
    box.appendChild(el);
    return el;
  }
  function candCard(c, pending, dimmed, formulaMismatch) {
    if (dimmed) {
      return `<div class="cand dim">
        <span class="rank">#${c.rank} 可信度 ${c.score ?? "—"}%</span>
        <div class="struct">${c.smiles && c.smiles_valid !== false ? `<img src="/api/mol/svg?smiles=${encodeURIComponent(c.smiles)}" style="max-width:100%;max-height:90px;opacity:.5" alt=""/>` : "结构渲染区"}</div>
        <div class="cf">${esc(c.formula || "—")}</div>
        <div class="smiles">${esc((c.smiles || "").slice(0, 34))}</div>
        <span class="badge" style="background:#fef2f2;color:#b22222;border-color:#f3b6b6">分子式不符(已过滤)</span>
      </div>`;
    }
    const srcBadge = c.source === "small"
      ? `<span class="badge" style="background:#eaf3ff;color:#0169cc;border-color:#cfe3ff">小模型·FRIGID</span>`
      : `<span class="badge" style="background:#eefbf2;color:#2e9a5d;border-color:#bde6cc">大模型·main_agent</span>`;
    const ovBadge = c.overlap ? `<span class="badge" style="background:#fff1c6;color:#8a5a10;border-color:#f2d9ac">⚡ 大小模型重合</span>` : "";
    const mmBadge = c.formula_match === false ? `<span class="badge" style="background:#fef2f2;color:#b22222;border-color:#f3b6b6">分子式不符(条件公式)</span>` : "";
    const repairedBadge = c.smiles_repaired
      ? `<span class="badge" style="background:#eef3fb;color:#0169cc;border-color:#cfe3ff">🔧 SMILES 已${c.smiles_repaired === "dictionary" ? "按命名修复(" + esc(c.smiles_repaired_name || "词典") + ")" : "清洗"}</span>` : "";
    const invalidBadge = (c.smiles_raw && c.smiles_valid === false && !c.smiles_repaired)
      ? `<span class="badge" style="background:#fef2f2;color:#b22222;border-color:#f3b6b6">⚠ 结构无效(RDKit 无法解析)</span>` : "";
    const conflictBadge = c.model_formula_conflict
      ? `<span class="badge" style="background:#fff1c6;color:#8a5a10;border-color:#f2d9ac">⚠ 自报分子式与结构重算不一致(以重算为准)</span>` : "";
    const evBadge = c.evidence === "ok"
      ? `<span class="badge" style="background:#e6faed;color:#15803d;border-color:#bde6cc">✓ 与谱图证据公式一致</span>`
      : c.evidence === "mismatch"
        ? `<span class="badge" style="background:#fff1c6;color:#8a5a10;border-color:#f2d9ac">⚠ 谱图证据指向 ${esc(state.evidenceFormula || "?")}</span>` : "";
    return `<div class="cand ${pending ? "pending" : ""}" data-key="${esc(c.smiles || c.formula || "")}">
      <span class="rank">#${c.rank} 可信度 ${c.score ?? "—"}%</span>
      <div class="struct">${c.smiles ? `<img src="/api/mol/svg?smiles=${encodeURIComponent(c.smiles)}" style="max-width:100%;max-height:120px" alt=""/>` : '<span class="field-help">结构无效/未渲染</span>'}</div>
      <div class="cf">${esc(c.formula || "—")}${c.mw ? `<span class="field-help" style="margin-left:8px">MW ${Number(c.mw).toFixed(2)} · [M+H]+ ${(Number(c.mw) + 1.00728).toFixed(2)}</span>` : ""}</div>
      <div class="smiles">${esc((c.smiles || "SMILES —").slice(0, 40))}</div>
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin:5px 0">${srcBadge}${ovBadge}${mmBadge}${invalidBadge}${conflictBadge}${formulaMismatch ? '<span class="badge" style="background:#fff1c6;color:#8a5a10;border-color:#f2d9ac">⚠ 与小模型公式不一致,请以验证为准</span>' : ""}${repairedBadge}${evBadge}</div>
      <button class="view" type="button" ${pending ? "disabled style=\"opacity:.6\"" : ""}>${pending ? "推理中…" : "查看详情"}</button>
    </div>`;
  }
  function mergeCands() {
    const big = ((state.result || {}).candidates || []).map((c) => Object.assign({}, c, { source: "big" }));
    state.smallFiltered = (state.small || []).filter((c) => c.formula_match === false).map((c) => Object.assign({}, c, { source: "small", filtered: true }));
    const small = (state.small || []).filter((c) => c.formula_match !== false).map((c) => Object.assign({}, c, { source: "small" }));
    const all = big.concat(small);
    const keys = new Map();
    all.forEach((c) => { const k = normSmiles(c.smiles) || c.formula || ""; keys.set(k, (keys.get(k) || 0) + 1); });
    const overlap = new Set();
    keys.forEach((v, k) => { if (v > 1) overlap.add(k); });
    const ref = (state.evidenceFormula || "").replace(/\s+/g, "");
    all.forEach((c) => {
      c.overlap = overlap.has(normSmiles(c.smiles) || c.formula || "");
      c.evidence = ref && c.formula ? (c.formula.replace(/\s+/g, "") === ref ? "ok" : "mismatch") : null;
    });
    all.sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
    all.forEach((c, i) => { c.rank = i + 1; });
    state.all = all;
  }
  function renderGenCands() {
    const cs = state.all.length ? state.all : ((state.result || {}).candidates || []);
    const done = state.jobDone;
    const big = cs.filter((c) => c.source === "big");
    const small = cs.filter((c) => c.source === "small");
    const filtered = state.smallFiltered || [];
    const cardHtml = (list) => list.map((c) => candCard(c, !done)).join("");
    const smallSet = new Set(small.map((c) => c.formula));
    let html = "";
    if (big.length) html += `<div class="grp-head">🤖 大模型(AI)推理结果<em>可解释 · 带推理链 · 当前 1 个</em></div>` + big.map((c) => candCard(c, !done, false, smallSet.size && c.formula && !smallSet.has(c.formula))).join("");
    if (small.length) html += `<div class="grp-head">🧪 小模型(FRIGID)端到端候选<em>通过 ${small.length} 个 · 过滤 ${filtered.length} 个(分子式不符)</em></div>` + cardHtml(small);
    if (filtered.length) html += `<div class="grp-head" style="color:#9aa3af">🚫 被过滤(分子式不符,不参与排序)<em>${filtered.length} 个</em></div>` + filtered.map((c) => candCard(c, true, true)).join("");
    $("gen-cands").innerHTML = html || '<p class="field-help">未生成候选</p>';
    if (done) {
      $("gen-cands").querySelectorAll(".cand").forEach((el) => {
        el.onclick = () => {
          const k = el.dataset.key;
          state.selected = cs.find((c) => (c.smiles || c.formula || "") === k) || cs[0];
          renderV5(); go(5);
        };
      });
      $("gen-note").textContent = "已分组列出;重合候选带 ⚡;点击任意候选可直接查看。";
    }
  }
  $("to-step3").onclick = async () => {
    go(3);
    const box = $("gen-progress"); box.innerHTML = "";
    $("gen-cands").innerHTML = "";
    state.small = []; state.all = []; state.jobDone = false;
    if (!state.formula) {
      try {
        const pr = await (await fetch(`/api/spectrum/${state.sid}/predict-formula`, { method: "POST" })).json();
        if (pr && pr.formula) {
          state.formula = pr.formula; state.evidenceFormula = pr.formula;
          $("formula-input").value = pr.formula;
          $("chk-formula").textContent = `${pr.formula} · 自动预测 ${pr.confidence ?? "—"}`;
          addStep(box, "自动预测分子式: " + pr.formula, "done");
        }
      } catch (e) { /* 忽略 */ }
    }
    const form = state.formula || null;
    addStep(box, "小模型(FRIGID·512采样)与大模型(main_agent)并行启动…", "running");
    const smallP = fetch(`/api/spectrum/${state.sid}/small-top5`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ formula: form }),
    }).then(async (r) => {
      const j = await r.json();
      if (r.ok && j.candidates && j.candidates.length) {
        state.small = j.candidates;
        addStep(box, `FRIGID 生成 ${j.count} 个候选(采 ${j.sampled ?? "?"} · unique ${j.num_unique ?? j.unique ?? "?"})`, "done");
      } else addStep(box, "小模型无候选:" + (j.detail || ""), "warn");
    }).catch((e) => addStep(box, "小模型服务不可用,仅大模型" + e.message, "warn"));
    const jobP = fetch(`/api/spectrum/${state.sid}/job`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ formula: form }),
    }).then(async (r) => {
      const j = await r.json();
      if (!r.ok || !j.job_id) { addStep(box, "大模型任务创建失败:" + (j.blocked_reason || j.detail || ""), "err"); return null; }
      addStep(box, "大模型推理(main_agent 多智能体:并行 ←→ 小模型)…", "running");
      return j;
    });
    const [smallRes, jobRes] = await Promise.all([smallP, jobP]);
    const j = jobRes;
    if (!j || !j.job_id) return;
    let seen = 0;
    for (;;) {
      await new Promise((r2) => setTimeout(r2, 2500));
      const jr = await (await fetch(`/api/spectrum/job/${j.job_id}`)).json();
      const prog = jr.progress || [];
      for (let i = seen; i < prog.length; i++) { const el = addStep(box, prog[i], ""); if (i === prog.length - 1) el.classList.add("running"); }
      seen = prog.length;
      if (jr.session_id && !$("sess-link-root")) {
        const link = addStep(box, "🔗 打开本会话专页(流式推理 + 子 Agent 任务)", "link");
        link.id = "sess-link-root";
        link.onclick = () => window.open("/static/agent-console.html?sid=" + jr.session_id, "_blank");
      }
      if (jr.status === "done") {
        state.result = jr.result; state.jobDone = true;
        try {
          const pr = await (await fetch(`/api/spectrum/${state.sid}/predict-formula`, { method: "POST" })).json();
          if (pr && pr.formula) state.evidenceFormula = pr.formula;
        } catch (e) { /* ignore */ }
        mergeCands(); renderGenCands();
        addStep(box, "生成完成", "done");
        break;
      }
      if (jr.status === "error") {
        addStep(box, "大模型任务失败:" + (jr.error || ""), "err");
        $("gen-note").textContent = "仅小模型候选可用(可稍后重试大模型)";
        mergeCands(); renderGenCands();
        break;
      }
    }
  };
  $("back-step2").onclick = () => go(2);

  /* ================= 4 结构验证 ================= */
  function sortedCands() {
    const cs = (state.all.length ? state.all : ((state.result || {}).candidates || [])).slice();
    const by = $("sort-select") ? $("sort-select").value : "score";
    cs.sort((a, b) => by === "mw" ? (a.mw || 1e9) - (b.mw || 1e9) : (b.score ?? -1) - (a.score ?? -1));
    return cs;
  }
  function renderV4() {
    const cs = sortedCands();
    const wrap = $("v4-cands");
    wrap.innerHTML = cs.map((c) => candCard(c, false)).join("") || '<p class="field-help">无候选(请先完成结构生成)</p>';
    wrap.querySelectorAll(".cand").forEach((el) => {
      el.onclick = () => {
        const k = el.dataset.key;
        state.selected = cs.find((c) => (c.smiles || c.formula || "") === k) || cs[0];
        renderV5(); go(5);
      };
    });
  }
  $("sort-select").onchange = () => renderV4();
  $("to-step4").onclick = () => { renderV4(); go(4); };
  $("back-step3").onclick = () => go(3);


  function openFragModal(smiles, fm, mz) {
    if (!smiles) return;
    $("frag-modal-title").textContent = "碎片结构 · " + fm + " · m/z " + mz;
    $("frag-modal-meta").textContent = "该碎片由候选分子割键得到(近似示意图)";
    $("frag-modal-body").innerHTML = `<img src="/api/mol/svg?smiles=${encodeURIComponent(smiles)}" style="max-height:340px;max-width:90vw" alt=""/>`;
    $("frag-modal").classList.remove("hidden");
  }
  document.addEventListener("click", (e) => {
    const img = e.target.closest(".frag-img");
    if (img && img.dataset.fragSmiles) openFragModal(img.dataset.fragSmiles, img.dataset.fm, Number(img.dataset.mz));
  });
  $("close-frag-modal").onclick = () => $("frag-modal").classList.add("hidden");
  $("frag-modal").onclick = (e) => { if (e.target === $("frag-modal")) $("frag-modal").classList.add("hidden"); };

  /* ================= 5 结构查看 ================= */
  const fragImgCache = {};
  function annotationsTable(c) {
    // 卡片网格:大结构图 + m/z + 子式,空间充分利用;点击放大
    const list = c.peak_annotations || [];
    const cards = list.map((p) => {
      const cands = (p.candidates || []).slice(0, 2).map((k) => k.formula).join(" / ") || "未解释";
      const ok = (p.candidates || []).length ? "✓ 可解释" : "—";
      return `<div class="frg-card">
        <div class="frg-mz">m/z ${p.mz}</div>
        <div class="frg-imgwrap"><img class="frag-img" data-mz="${p.mz}" alt=""/></div>
        <div class="frg-f">${esc(cands)}${(p.candidates || []).length > 2 ? ` +${(p.candidates || []).length - 2}` : ""}</div>
        <div class="frg-ok" data-mz-ok="${p.mz}">${ok ? "(结构切分计算中…)" : "—"}</div>
      </div>`;
    }).join("");
    return `<div class="frg-grid">${cards || '<p class="field-help">待标注</p>'}</div>`;
  }
  function fillFragImages(c) {
    if (!c || !c.smiles) return;
    document.querySelectorAll(".frag-img").forEach((img) => {
      const mz = Number(img.dataset.mz);
      const ann = (c.peak_annotations || []).find((p) => Math.abs(p.mz - mz) < 0.01);
      const f = ann && (ann.candidates || [])[0] ? ann.candidates[0].formula : null;
      if (!f) return;
      if (fragImgCache[f]) { if (fragImgCache[f] !== "-") { img.src = "/api/mol/svg?smiles=" + encodeURIComponent(fragImgCache[f]); img.title = f; } return; }
      fetch(`/api/mol/fragment-map?smiles=${encodeURIComponent(c.smiles)}&fragment_formula=${encodeURIComponent(f)}`)
        .then((r) => r.json()).then((j) => {
          const sm = j && j.fragment_smiles;
          const card = img.closest(".frg-card");
          const okEl = card ? card.querySelector(".frg-ok") : null;
          if (sm) {
            fragImgCache[f] = sm;
            img.src = "/api/mol/svg?smiles=" + encodeURIComponent(sm);
            img.dataset.fragSmiles = sm; img.dataset.fm = f;
            img.title = f + " 片段 · 点击放大";
            if (okEl) { okEl.textContent = "✓ 可解释(结构已切出)"; okEl.style.color = "#15803d"; }
          }
          else if (j && j.fragment_svg) {
            // MAGMa 命中:整体结构红域高亮
            fragImgCache[f] = "|svg|";
            const wrap = document.createElement("div");
            wrap.className = "frag-svg";
            wrap.innerHTML = j.fragment_svg;
            wrap.dataset.fragSmiles = ""; wrap.dataset.fm = f; wrap.dataset.mz = mz;
            img.replaceWith(wrap);
            if (okEl) { okEl.textContent = "✓ 可解释(结构已定位·红色区域)"; okEl.style.color = "#15803d"; }
          }
          else {
            fragImgCache[f] = "-";
            img.outerHTML = `<span class="frag-miss" data-mz="${mz}" style="display:inline-block;margin:24px 8px">结构未切出</span>`;
            if (okEl) { okEl.textContent = "≈ 可解释(子式命中,结构未切出)"; okEl.style.color = "#8a5a10"; }
          }
        }).catch(() => { fragImgCache[f] = "-"; });
    });
  }
  function radarSVG(dims, overall) {
    const cx = 150, cy = 150, R = 100, N = 6;
    const pt = (i, r) => [cx + r * Math.cos((-90 + i * 60) * Math.PI / 180), cy + r * Math.sin((-90 + i * 60) * Math.PI / 180)];
    const norm = (v) => (v == null ? 0 : Math.min(100, Math.max(0, v)) / 100);
    let s = `<svg viewBox="0 0 300 300"><circle cx="150" cy="150" r="${R}" fill="#f7f9fc"/>`;
    for (const f of [0.33, 0.66, 1]) { const pts = []; for (let i = 0; i < N; i++) pts.push(pt(i, R * f).join(",")); s += `<polygon points="${pts.join(" ")}" fill="none" stroke="#e5eaf2"/>`; }
    for (let i = 0; i < N; i++) s += `<line x1="150" y1="150" x2="${pt(i, R)[0]}" y2="${pt(i, R)[1]}" stroke="#dbe3ee"/>`;
    const poly = []; for (let i = 0; i < N; i++) poly.push(pt(i, R * norm(dims[i])).join(","));
    s += `<polygon points="${poly.join(" ")}" fill="rgba(46,154,93,.22)" stroke="#2e9a5d" stroke-width="2"/>`;
    for (let i = 0; i < N; i++) {
      const r2 = R * norm(dims[i]);
      if (dims[i] == null) s += `<circle cx="${pt(i, 0)[0]}" cy="${pt(i, 0)[1]}" r="4" fill="#fff" stroke="#9aa3af" stroke-width="2"/>`;
      else s += `<circle cx="${pt(i, r2)[0]}" cy="${pt(i, r2)[1]}" r="3" fill="#2e9a5d"/>`;
    }
    for (let i = 0; i < N; i++) s += `<text x="${pt(i, R + 24)[0]}" y="${pt(i, R + 24)[1]}" fill="#334155" font-size="10.5" text-anchor="middle">${DIMS[i]}</text>`;
    s += `<text x="150" y="146" fill="#2e9a5d" font-size="20" font-weight="700" text-anchor="middle">${overall ?? "—"}%</text><text x="150" y="163" fill="#8a94a2" font-size="9" text-anchor="middle">综合置信度</text></svg>`;
    return s;
  }
  const DIM_EXPLAIN = {
    "大模型自评": "main_agent 解谱完成后对自己结论的自评置信度(0-100);可能为空(未提供)",
    "谱图质量": "预处理检查推导(MS1 存在 + MS2 强峰≥4 数量/占比)",
    "分子式准确度": "候选分子式与参考/预测公式的元素占比相似度",
    "峰可解释性": "强峰中能被碎片子式解释的比例(强度加权)",
    "预测谱图吻合": "ICEBERG 预测谱 vs 实测 cosine 相似度(有值时真实,否则暂缺)",
    "化学知识证据": "候选在记忆库/知识库中的命中覆盖",
  };
  function openRadarModal(dims, overall) {
    $("radar-big").innerHTML = `<div style="width:min(560px,90vw)">${radarSVG(dims, overall)}</div>`;
    $("radar-dims").innerHTML = DIMS.map((n, i) => {
      const v = dims[i];
      return `<div class="rdm"><b>${n}</b><span class="${v == null ? "null" : ""}">${v == null ? "暂缺(—)" : v + " / 100"}</span><em>${DIM_EXPLAIN[n] || ""}</em></div>`;
    }).join("");
    $("radar-modal").classList.remove("hidden");
  }
  $("close-radar-modal").onclick = () => $("radar-modal").classList.add("hidden");
  $("radar-modal").onclick = (e) => { if (e.target === $("radar-modal")) $("radar-modal").classList.add("hidden"); };

  function fetchPredSim(c) {
    if (!c || !c.smiles || !state.sid) return;
    if (c.smiles in specSims) return;
    fetch(`/api/spectrum/${state.sid}/predict-spectrum`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ smiles: c.smiles, ces: [35] }),
    }).then((r) => r.json()).then((j) => {
      if (j && j.ok) {
        const sim = j.entropy_similarity != null ? j.entropy_similarity : j.cosine;
        specSims[c.smiles] = { sim, cosine: j.cosine, matched: j.matched_peaks, n: j.n_peaks };
        const sd = (c.sixdim = c.sixdim || {});
        sd["预测谱图吻合"] = Math.round((sim || 0) * 100);
        c.sim = specSims[c.smiles];
        const slot = $("radar-slot");
        if (slot) slot.innerHTML = radarSVG(DIMS.map((n) => (c.sixdim || {})[n]), c.score);
        const note = $("radar-note");
        if (note) note.textContent = `六维雷达 · 光谱熵相似度=${sim}(${j.matched_peaks}/${j.n_peaks}峰,ICEBERG)`;
      }
    }).catch(() => {});
  }
  function renderV5() {
    try {
      const c = state.selected || {};
      // 派生自评兜底:旧候选(无字段)现算
      if (c.self_confidence == null && c.source === "big") {
        c.self_confidence_derived = true;
        c.self_confidence = Math.max(0, 55 + (c.smiles_valid === false ? 0 : 25) + (c.formula_source === "rdkit" ? 20 : 0) - (c.model_formula_conflict ? 10 : 0));
        if (!c.sixdim) c.sixdim = {};
        if (c.sixdim["大模型自评"] == null) c.sixdim["大模型自评"] = c.self_confidence;
      }
      $("v5-badge").textContent = "候选结构 " + (c.rank ?? 1);
      const dims = DIMS.map((n) => (c.sixdim || {})[n]);
      $("v5-body").innerHTML = `
        <div class="final">
          <div>
            <div class="big" style="min-height:235px">${c.smiles && c.smiles_valid !== false ? `<img src="/api/mol/svg?smiles=${encodeURIComponent(c.smiles)}" style="max-width:100%;max-height:235px" alt=""/>` : "结构渲染区"}</div>
            <button class="btn primary small" id="open-spec-page-btn" type="button" style="margin-top:8px;width:100%">📈 预测谱 vs 实测谱(全屏对比)</button>
            <div class="note-line">全屏对比:上=实测谱,下=ICEBERG 预测谱,点击联动高亮</div>
          </div>
          <div class="final-mid">
            <div><b>候选结构 ${c.rank}</b><span class="badge">👑 ${c.score ?? "—"}%</span></div>
            <div class="cf">${esc(c.formula || "—")}</div>
            <div class="smiles-row"><span>${esc((c.smiles || "SMILES —").slice(0, 48))}</span></div>
            <div class="note-line">可信度:大模型自评${c.self_confidence_derived ? "(派生)" : ""} ${c.self_confidence ?? "—"} · 峰可解释 ${Math.round((c.peak_explained_ratio || 0) * 100)}%${c.sim ? ` · 光谱熵相似度=${c.sim.sim}` : ""}</div>
          </div>
          <div class="radar">
            <div id="radar-slot">${radarSVG(dims, c.score)}</div>
            <button class="btn small primary" id="open-radar-btn" type="button" style="margin-top:6px">⤢ 放大查看</button>
            <p class="note-line" id="radar-note">六维雷达(知识证据命中 ${(c.knowledge_hits || []).length} 条)</p>
          </div>
        </div>
        <div class="card" style="margin-top:14px">
          <div class="card-head"><h2>峰-子式标注谱图(全宽)</h2><span class="field-help">峰顶绿字=碎片子式;悬停查看 m/z+公式</span></div>
          <div id="v5-ant-spec" style="background:#fbfcfe;border:1px solid var(--line-2);border-radius:10px;padding:6px"></div>
        </div>
        <div class="card" style="margin-top:14px">
          <div class="card-head"><h2>峰-子式对照(全量)</h2><span class="field-help">含结构小图(从候选分子切分)</span></div>
          ${annotationsTable(c)}
        </div>`;
      $("open-radar-btn").onclick = () => openRadarModal(dims, c.score);
      $("open-spec-page-btn").onclick = () => openSpecPage(c);
      fetchPredSim(c);
      const antEl = $("v5-ant-spec");
      if (antEl) {
        const fmap = {};
        (c.peak_annotations || []).forEach((p) => {
          const f = (p.candidates || [])[0];
          if (f && f.formula) { fmap[Number(p.mz).toFixed(3)] = f.formula; fmap[Number(p.mz).toFixed(2)] = f.formula; }
        });
        specPage._lastLx = null;
        antEl.innerHTML = spectrumSVG(state.ms2 || [], null, { formulas: fmap });
        attachSpecTooltip("v5-ant-spec");
      }
      fillFragImages(c);
    } catch (e) {
      $("v5-body").innerHTML = `<div class="banner-warn">查看详情出错:${esc(e.message)}<br/><code>${esc(String(e.stack || "").split("\n")[1] || "")}</code></div>`;
    }
  }
  $("back-step4").onclick = () => go(4);

  /* ================= 全屏:预测谱 vs 实测谱(上下两谱) ================= */
  const specPage = { pred: null };
  async function openSpecPage(c) {
    const cand = c || state.selected;
    if (!cand || !cand.smiles || !state.sid) return;
    $("sp-title").textContent = "候选结构 " + (cand.rank ?? 1) + " · " + (cand.formula || "");
    $("spec-page").classList.remove("hidden");
    const peaks = state.ms2 && state.ms2.length ? state.ms2 : null;
    const obsEl = $("sp-spec-obs");
    drawCompare(peaks);
    const predEl = $("sp-spec-pred");
    predEl.innerHTML = '<p class="field-help">ICEBERG 预测中(首次约 20s,之后缓存)…</p>';
    if (specPage.pred) {
      drawPred(specPage.pred, predEl);
    } else {
      try {
        const r = await (await fetch(`/api/spectrum/${state.sid}/predict-spectrum`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ smiles: cand.smiles, ces: [35] }),
        })).json();
        if (r && r.ok) { specPage.pred = r; drawCompare(peaks); }
        else throw new Error(r.detail || "预测失败");
      } catch (e) {
        predEl.innerHTML = `<p class="field-help">预测失败:${esc(e.message)}</p>`;
      }
    }
    bindPeakLink();
  }
  function drawCompare(peaks) {
    const obsEl = $("sp-spec-obs"), predEl = $("sp-spec-pred"), mixEl = $("sp-spec-mixed");
    if (obsEl) obsEl.innerHTML = peaks ? spectrumSVG(peaks, null, { title: "实测", labels: "none" }) : '<p class="field-help">无谱图数据</p>';
    if (predEl && specPage.pred) drawPred(specPage.pred, predEl);
    if (mixEl) {
      const pmz = specPage.pred ? (specPage.pred.precursor_mz || 0) : 0;
      const pp = specPage.pred ? specPage.pred.peaks.filter((x) => pmz <= 0 || x[0] < pmz - 2) : [];
      mixEl.innerHTML = spectrumMixedSVG(peaks || [], pp, {});
    }
    attachSpecTooltip("sp-spec-obs");
    attachSpecTooltip("sp-spec-pred");
    attachSpecTooltip("sp-spec-mixed");
  }
  function drawPred(pred, predEl) {
    // 展示与评分一致:剔除母离子区(≥ [M+H]+ − 2)
    const pmz = pred.precursor_mz || 0;
    const pp = pred.peaks.filter((x) => pmz <= 0 || x[0] < pmz - 2).map((x) => ({ mz: x[0], intensity: x[1] }));
    predEl.innerHTML = spectrumSVG(pp, null, { title: "ICEBERG · 母离子已剔除", labels: "none", stemColor: "#b91c1c" });
    const sim = pred.entropy_similarity != null ? pred.entropy_similarity : pred.cosine;
    $("sp-pred-meta").textContent = `MS2·CE35 [M+H]+ vs 实测 MS2 · 光谱熵相似度 = ${sim} · 匹配峰 ${pred.matched_peaks}/${pred.n_peaks}${pred.entropy_similarity != null ? `(cosine ${pred.cosine})` : ""} · 母离子(${pmz})已剔除`;
  }

  function spectrumMixedSVG(obs, pred, opts) {
    const O = opts || {};
    if (!obs || !obs.length) return '<p class="field-help">无谱图数据</p>';
    const W = 1600, H = 430, L = 84, R = 50, T = 44, B = 66;
    const normE = (e) => Array.isArray(e) ? { mz: Number(e[0]), intensity: Number(e[1]) } : { mz: Number(e.mz), intensity: Number(e.intensity) };
    obs = (obs || []).map(normE).filter((e) => e.mz > 10);
    pred = (pred || []).map(normE).filter((e) => e.mz > 10);
    const maxI = Math.max(...obs.map((p) => p.intensity)) || 1;
    const pmax = Math.max(...(pred || []).map((p) => p.intensity)) || 1;
    const maxMz = Math.max(...obs.map((p) => p.mz), ...(pred || []).map((p) => p.mz)) || 100;
    const x = (v) => L + (v / maxMz) * (W - L - R);
    const y = (i, m) => H - B - (i / m) * (H - T - B);
    let svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="none" class="spec-svg"><rect width="${W}" height="${H}" fill="#fbfcfe"/>`;
    for (let g = 0; g <= 4; g++) {
      const gy = T + g / 4 * (H - T - B);
      svg += `<line x1="${L}" y1="${gy}" x2="${W - R}" y2="${gy}" stroke="#eef1f5"/>`;
      svg += `<text x="${L - 10}" y="${gy + 6}" fill="#8a94a2" font-size="20" text-anchor="end">${100 - g * 25}%</text>`;
    }
    for (let t = 0; t <= 10; t++) {
      const tx = L + (t / 10) * (W - L - R);
      svg += `<text x="${tx}" y="${H - B + 24}" fill="#8a94a2" font-size="20" text-anchor="middle">${(maxMz * t / 10).toFixed(1)}</text>`;
    }
    const series = [
      { list: obs, m: maxI, color: "#0169cc", label: "实测(蓝)" },
      { list: pred || [], m: pmax, color: "#b91c1c", label: "ICEBERG 预测(红)" },
    ];
    for (const ser of series) {
      for (const p of ser.list) {
        const px = x(p.mz), py = y(p.intensity, ser.m);
        svg += `<g class="peak" data-mz="${p.mz}" data-i="${p.intensity}" data-pct="${(p.intensity / ser.m * 100).toFixed(1)}" data-src="${ser.label}">`;
        svg += `<line class="stem" x1="${px}" y1="${H - B}" x2="${px}" y2="${py}" stroke="${ser.color}" stroke-width="2.4"/>`;
        svg += `<circle class="pt" cx="${px}" cy="${py}" r="4.2" fill="${ser.color}"/>`;
        svg += `</g>`;
      }
    }
    let lx = L;
    for (const ser of series) {
      svg += `<line x1="${lx}" y1="14" x2="${lx + 36}" y2="14" stroke="${ser.color}" stroke-width="4"/>`;
      svg += `<text x="${lx + 44}" y="22" fill="${ser.color}" font-size="20" font-weight="700">${ser.label}</text>`;
      lx += 260;
    }
    svg += `<text x="${L}" y="${H - B + 62}" fill="#5b6b7c" font-size="18">同坐标叠加 · 归一化强度 · 母离子已剔除</text>`;
    svg += `<text x="${W - R}" y="${H - B + 38}" fill="#8a94a2" font-size="22" text-anchor="end" font-weight="700">m/z</text></svg>`;
    return svg;
  }
  function attachSpecTooltip(containerId) {
    const cont = document.getElementById(containerId);
    if (!cont) return;
    cont.classList.add("sp-spec-wrap");
    let tip = cont.querySelector(".spec-tooltip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "spec-tooltip";
      tip.style.display = "none";
      cont.appendChild(tip);
    }
    const show = (e) => {
      const g = e.target.closest(".peak");
      if (!g) return;
      tip.innerHTML = `<b>m/z ${Number(g.dataset.mz).toFixed(3)}</b><br/>强度 ${Number(g.dataset.i).toLocaleString()}<br/>相对基峰 ${g.dataset.pct}%${g.dataset.src ? " · " + g.dataset.src : ""}`;
      tip.style.display = "block";
      const r = cont.getBoundingClientRect();
      tip.style.left = Math.max(4, Math.min(e.clientX - r.left + 12, r.width - 200)) + "px";
      tip.style.top = Math.max(4, e.clientY - r.top + 12) + "px";
    };
    cont.querySelectorAll(".peak").forEach((g) => {
      g.onmouseenter = show;
      g.onmouseleave = () => { tip.style.display = "none"; };
    });
  }
  function bindPeakLink() {
    const link = (fromSel, toSel) => {
      document.querySelectorAll(fromSel + " .peak").forEach((g) => {
        const mz = Number(g.dataset.mz);
        g.onclick = () => {
          document.querySelectorAll(toSel + " .peak").forEach((p2) => {
            if (Math.abs(Number(p2.dataset.mz) - mz) < 0.02) p2.classList.add("hov");
            else p2.classList.remove("hov");
          });
        };
      });
    };
    link("#sp-spec-obs", "#sp-spec-pred");
    link("#sp-spec-obs", "#sp-spec-mixed");
    link("#sp-spec-pred", "#sp-spec-obs");
    link("#sp-spec-pred", "#sp-spec-mixed");
    link("#sp-spec-mixed", "#sp-spec-obs");
    link("#sp-spec-mixed", "#sp-spec-pred");
  }
  $("close-spec-page").onclick = () => $("spec-page").classList.add("hidden");

  /* ================= 6 报告 ================= */
  function renderReport() {
    const c = state.selected || {};
    const cs = ((state.result || {}).candidates || []);
    const top5 = cs.map((x) => `<tr><td>#${x.rank}</td><td>${esc(x.formula || "—")}</td><td>${x.score ?? "—"}%</td><td>${esc((x.smiles || "—").slice(0, 30))}</td></tr>`).join("");
    const dims = DIMS.map((n) => (c.sixdim || {})[n]);
    $("report-body").innerHTML = `
      <div class="sec"><h4 style="margin-top:0">解谱思路</h4>${esc(c.rationale || "由大模型依据子式与化学知识推理得出。")}</div>
      <div class="sec"><h4 style="margin-top:0">核心峰归属(峰 → 碎片子式 + 结构小图)</h4>${annotationsTable(c)}</div>
      <div class="sec"><h4 style="margin-top:0">文献 / 知识证据</h4>${(c.knowledge_hits || []).map((k) => "<div>" + esc(k) + "</div>").join("") || "暂无命中(文献挂引用待接入)"}</div>
      <div class="sec"><h4 style="margin-top:0">Top 5 评分结构</h4><table><tr><th>排名</th><th>分子式</th><th>可信度</th><th>SMILES</th></tr>${top5}</table></div>
      <div class="sec"><h4 style="margin-top:0">评分雷达图(选定结构)</h4>${radarSVG(dims, c.score)}</div>`;
  }
  $("to-step6").onclick = () => { renderReport(); fillFragImages(state.selected); go(6); };
  $("copy-report").onclick = () => {
    const t = $("report-body").innerText || $("report-body").textContent;
    navigator.clipboard && navigator.clipboard.writeText(t);
  };
  $("back-step5").onclick = () => go(5);
})();


/* 启动自检标记 */
(function () {
  try {
    var b = document.createElement("div");
    b.id = "boot-ok-mark";
    b.textContent = "前端已加载 v1788749056 ✓";
    b.style.cssText = "position:fixed;right:8px;bottom:6px;z-index:999;background:#e6faed;color:#15803d;font:11px/1.5 sans-serif;padding:3px 8px;border-radius:6px;opacity:.85;pointer-events:none";
    document.body && document.body.appendChild(b);
  } catch (e) { /* ignore */ }
})();


/* 点击计数器:右下角角标实时统计点击,验证是否新版 */
(function () {
  var n = 0;
  var mk = document.getElementById("boot-ok-mark");
  function upd() { if (mk) mk.textContent = "前端已加载 v1788762795 ✓ · 点击 " + n; }
  upd();
  document.addEventListener("click", function () { n++; upd(); }, true);
})();