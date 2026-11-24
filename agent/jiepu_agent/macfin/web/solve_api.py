"""谱图解谱工作流后端 API(前端设计方案的契约实现)。

端点:
- POST   /api/spectrum/upload                     上传 mgf/mzML,解析并暂存
- GET    /api/spectrum/{id}                       取已解析谱线(绘图,降采样)
- POST   /api/spectrum/{id}/predict-formula       无分子式时 LLM 预测分子式
- POST   /api/spectrum/{id}/analyze               跑检查 + 生成候选 + 六维评分
- GET    /api/mol/svg                             用 RDKit 渲染 SMILES→SVG
- GET    /console                                 原 Agent 控制台(见 app.py)
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from typing import List, Optional

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from ..spectrum import (
    ChecksResult,
    annotate_fragments,
    generate_candidates,
    mol_to_svg,
    parse_spectrum_bytes,
    run_checks,
    validate_formula_elements,
)
from ..spectrum import checks as _checks
from ..spectrum.parser import SpectrumDoc
from ..spectrum.llm import chat_json

router = APIRouter()

# 内存谱图库(上限 200,超限淘汰最旧)
_STORE: dict = {}
_STORE_MAX = 200
_MAX_SCAN_POINTS = 6000


def _evict() -> None:
    if len(_STORE) <= _STORE_MAX:
        return
    oldest = min(_STORE.values(), key=lambda v: v["ts"])["id"]
    _STORE.pop(oldest, None)


def _get_doc(spectrum_id: str) -> SpectrumDoc:
    entry = _STORE.get(spectrum_id)
    if not entry:
        raise HTTPException(status_code=404, detail="谱图不存在或已过期(请重新上传)")
    return entry["doc"]


def _downsample(points: List[dict], cap: int = _MAX_SCAN_POINTS) -> List[dict]:
    n = len(points)
    if n <= cap:
        return points
    # 均匀抽样 + 保留每对
    step = n / cap
    out = []
    for i in range(cap):
        j = int(i * step)
        out.append(points[j])
    return out


class AnalyzeRequest(BaseModel):
    formula: Optional[str] = None
    elements: Optional[List[str]] = None
    small_candidates: Optional[List[dict]] = None
    mode: Optional[str] = "predict"


# --------------------------------------------------------------------------- #
# 完整管线任务(复用 batch_msms 的 WebBatchClient → main_agent 多智能体解谱)
# --------------------------------------------------------------------------- #
_JOBS: dict = {}


def _doc_to_record(doc: SpectrumDoc):
    """从上传解析结果构造 batch_msms.SpectrumRecord(仅谱峰,不带标准答案)。"""
    from batch_msms import SpectrumRecord

    ms1 = doc.ms1 or []
    parentmass = max((p.mz for p in ms1), default=0.0)
    if not parentmass and doc.ms2:
        parentmass = max(p.mz for p in doc.ms2)
    peaks = [(p.mz, p.intensity) for p in doc.ms2[:200]]
    return SpectrumRecord(
        record_key="upload#1",
        compound=doc.scan_title or "upload",
        parentmass=parentmass,
        ionization="[M+H]+",
        inchi="",
        peaks=peaks,
        instruction="不准匹配任何数据库",
    )


def _score_pred_candidate(pred: dict, doc: SpectrumDoc, formula: Optional[str],
                          elements: Optional[List[str]]):
    """把原管线预测(5 字段)组装成与轻量 analyze 相同形状的候选。"""
    from ..spectrum.candidates import _knowledge_score, _rdkit_data
    from ..spectrum.checks import _parse_formula_counts
    from ..spectrum.fragmentation import annotate_fragments
    from ..spectrum.scoring import compute_sixdim

    smiles_raw = (pred.get("smiles") or "").strip()
    _rep = _repair_smiles(smiles_raw, pred)
    smiles = _rep["smiles"]
    repair_mode = _rep["mode"]
    repair_name = _rep.get("name")
    rd = _rdkit_data(smiles) if smiles else None
    pred_formula = (pred.get("molecular_formula") or "").strip()
    # 公式校验:结构有效 → 一律以 RDKit 重算为准;模型自报仅对照
    if rd:
        cformula = rd["formula"]
        formula_source = "rdkit"
    else:
        cformula = pred_formula or formula
        formula_source = "model" if (pred_formula or formula) else "none"
    smiles_valid = bool(rd)
    model_conflict = bool(rd and pred_formula and pred_formula != rd["formula"])
    ccounts = _parse_formula_counts(cformula) or {}
    ref_counts = _parse_formula_counts(formula) or None
    ann = annotate_fragments(doc, cformula) if cformula else []
    kscore, khits = _knowledge_score(cformula) if cformula else (None, [])
    dims = compute_sixdim(
        checks=run_checks(doc), self_confidence=None, candidate_counts=ccounts,
        ref_counts=ref_counts, elements=elements, annotations=ann, knowledge_score=kscore,
    )
    derived_self_conf = max(0, 55
                            + (20 if (pred.get("mother_core") and pred.get("substituent_count") and pred.get("substituent_position")) else 0)
                            + (25 if rd else 0)
                            - (10 if model_conflict else 0))

    return {
        "rank": 1,
        "rank_label": f"{dims['overall']}%" if dims["overall"] is not None else "待定",
        "smiles": smiles or None,
        "formula": cformula,
        "formula_source": formula_source,
        "smiles_valid": smiles_valid,
        # 派生自评:5字段完整性 + 结构有效性 + 证据一致性(标注 derived)
        "self_confidence_derived": True,
        "self_confidence": derived_self_conf,
        "smiles_repaired": repair_mode if repair_mode in ("cleaned", "dictionary") else None,
        "smiles_repaired_name": repair_name,
        "model_formula_conflict": model_conflict,
        "name": (pred.get("mother_core") or "").strip(),
        "mw": (rd or {}).get("mw"),
        "rationale": (f"原完整管线(main_agent 多智能体)预测 · 母核:{pred.get('mother_core') or '—'} · "
                      f"取代基数量:{pred.get('substituent_count') or '—'} · 位置:{pred.get('substituent_position') or '—'}"
                      + ("" if pred.get("smiles") else " · ⚠ 本轮未按协议输出 SMILES(已重试),仅按公式占位")
                      + (" · ⚠ 模型输出 SMILES 无法解析(RDKit),结构未渲染,公式为模型自报" if smiles_raw and not rd else "")
                      + (" · 🔧 已按命名修复为正确结构(" + str(repair_name or "词典") + ")" if repair_mode == "dictionary" else "")
                      + (" · 🔧 SMILES 已清洗(去除标签/引号)" if repair_mode == "cleaned" else "")
                      + (" · ⚠ 模型自报分子式与结构重算不一致,已以重算为准" if model_conflict else "")),
        "self_confidence": None,
        "score": dims["overall"],
        "sixdim": dims["dims"],
        "sixdim_status": dims["status"],
        "peak_annotations": [a.to_dict() for a in ann[:12]],
        "peak_explained_ratio": round((sum(a.intensity for a in ann if a.explainable) or 0.0) /
                                      (sum(a.intensity for a in ann) or 1.0), 4),
        "knowledge_hits": khits,
        "source": "original-pipeline",
    }


def _run_real_job(job: dict, doc: SpectrumDoc, base_url: str, formula: Optional[str],
                  small_cands: Optional[list] = None) -> None:
    try:
        import batch_msms as B

        job["status"] = "running"
        job["progress"].append("构造谱图记录…")
        rec = _doc_to_record(doc)
        message = B.build_query(rec)
        client = B.WebBatchClient(base_url=base_url)
        # 防反问:要求直接输出 batch_result;最多重试 3 个新会话
        if small_cands:
            hint = "; ".join(
                f"{i}. smiles={c.get('smiles')} (tanimoto {round(c.get('tanimoto') or 0, 3)})"
                for i, c in enumerate(small_cands[:5], 1)
            )
            message = message + "\n\n[候选提示(小模型 FRIGID 采样128,供参考/验证,禁止直接采用,仍须独立解谱并输出完整 5 字段)]\n" + hint
        base_msg = ("[任务指令:这是用户提供的一条完整 MS/MS 谱图解析请求。"
                    "禁止提问/寒暄/自我介绍/求确认/征求偏好;必须依据下方谱图数据完成解谱推理,"
                    "并直接输出 batch_result JSON(含 smiles 字段)。"
                    "数据完整性声明:下方数据即为该任务的完整输入(含 MS1 与 MS2 峰表);"
                    "即使只有单一碰撞能、无离子模式标注、无来源背景信息,也视为全部已给,"
                    "严禁以缺少碰撞能梯度/离子模式/来源/分子式等任何理由反请用户补充或重述需求;"
                    "直接按四步协议对现有数据完成解谱并输出结果。"
                    "效率要求:总推理步数尽量不超过 30;禁止对大段候选进行重复性大规模枚举"
                    "(如需枚举只做一次,后续用中间结果验证)。]\n" + message)
        pred = {}
        for attempt in range(1, 4):
            job["progress"].append(f"创建解谱会话(第{attempt}次尝试)…")
            sid = client.create_session(memory="memory", workspace="", agent_names=None, sandbox=False)
            job["session_id"] = sid
            job["progress"].append("main_agent 多智能体解谱运行中(数分钟;可在「Agent 控制台」查看该会话)")
            msg = base_msg
            if attempt > 1:
                msg += (
                    "\n\n注意:禁止反问/澄清/索要更多信息(谱图数据已完整提供)。"
                    "必须直接输出最终结果 JSON:batch_result: {'molecular_formula':.., 'mother_core':.., "
                    "'substituent_count':.., 'substituent_position':.., 'smiles':..}"
                )
            before = client.chat(sid, msg)
            snap = client.wait_until_idle(sid, timeout=1200)
            final = client.extract_final_answer(snap, before)
            pred = B.parse_batch_result(final)
            if pred.get("smiles"):
                break
            job["progress"].append(f"第{attempt}次未按协议输出结构(smiles 缺失),重试…")
        job["predicted"] = pred
        if not pred.get("smiles"):
            job["progress"].append("大模型未按协议输出结构(已重试3次),按公式占位;建议先用自动预测分子式后重新生成")
        job["progress"].append("解谱完成,解析 5 字段…")
        cand = _score_pred_candidate(pred, doc, formula, None)
        # 对照前端结果形状
        checks = run_checks(doc)
        job["result"] = {
            "blocked": False,
            "formula": formula,
            "predicted_formula": formula,
            "checks": checks.to_dict(),
            "radar_dims": ["大模型自评", "谱图质量", "分子式准确度", "峰可解释性", "预测谱图吻合", "化学知识证据"],
            "candidates": [cand],
            "candidate_count": 1,
            "llm_available": True,
            "note": "结果来自完整解谱管线(main_agent 多智能体解谱 + 原预测格式);"
                    "预测谱图吻合维度无模型,以占位呈现。",
            "session_id": sid,
            "five_field": pred,
        }
        job["status"] = "done"
        job["progress"].append("完成")
    except Exception as exc:  # noqa: BLE001
        job["status"] = "error"
        job["error"] = f"{type(exc).__name__}: {exc}"


@router.post("/api/spectrum/{spectrum_id}/job")
def submit_real_job(spectrum_id: str, req: AnalyzeRequest, request: Request):
    doc = _get_doc(spectrum_id)
    checks = run_checks(doc)
    formula = (req.formula or "").strip() or None
    if checks.too_few_peaks:
        return JSONResponse({"blocked": True,
                             "blocked_reason": "MS2 强峰不足(<4 个):信息太少,暂不解谱。",
                             "checks": checks.to_dict()})
    if checks.missing_ms1 and not formula:
        return JSONResponse({"blocked": True,
                             "blocked_reason": "缺少 MS1:请提供分子式,否则分子式难以命中。",
                             "checks": checks.to_dict()})
    base_url = os.environ.get("JIE_PU_WEB_URL") or str(request.base_url).rstrip("/")
    jid = uuid.uuid4().hex
    job = {"id": jid, "status": "queued", "progress": [], "result": None,
           "session_id": None, "error": None}
    _JOBS[jid] = job
    threading.Thread(target=_run_real_job, args=(job, doc, base_url, formula, req.small_candidates),
                     daemon=True).start()
    return JSONResponse({"job_id": jid})


@router.get("/api/spectrum/job/{job_id}")
def job_status(job_id: str):
    job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return JSONResponse(job)


@router.post("/api/spectrum/upload")
async def upload_spectrum(file: UploadFile = File(...)):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="上传内容为空")
    try:
        doc = parse_spectrum_bytes(data, filename=file.filename or "spectrum")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    sid = uuid.uuid4().hex
    _STORE[sid] = {"id": sid, "ts": time.time(), "doc": doc}
    _evict()
    checks = run_checks(doc)
    return JSONResponse({
        "spectrum_id": sid,
        "source": doc.source,
        "scan_title": doc.scan_title,
        "checks": checks.to_dict(),
        "n_peaks": doc.n_peaks,
        "ms1_count": len(doc.ms1) if doc.ms1 else 0,
        "parse_warnings": doc.parse_warnings,
    })


@router.get("/api/spectrum/{spectrum_id}")
def get_spectrum(spectrum_id: str):
    doc = _get_doc(spectrum_id)
    ms1 = [{"mz": p.mz, "intensity": p.intensity} for p in (doc.ms1 or [])]
    ms2 = [{"mz": p.mz, "intensity": p.intensity} for p in doc.ms2]
    return JSONResponse({
        "spectrum_id": spectrum_id,
        "scan_title": doc.scan_title,
        "ms1": _downsample(ms1),
        "ms2": _downsample(ms2),
        "n_peaks": doc.n_peaks,
    })


@router.post("/api/spectrum/{spectrum_id}/predict-formula")
def predict_formula(spectrum_id: str):
    """MS1+MS2 联合预测分子式(工具辅助,DeepSeek 风格)。

    ① 从 MS1 各主峰 × 各加合类型,按 MS2 中性丢失谱打分选出最可能的母离子;
    ② enumerate_formulas 枚举候选(CHNO, ppm/DBE 约束);
    ③ DBE 整数性 + 同位素 M+1 峰形匹配过滤排序;
    ④ LLM 从过滤后的短名单里挑选,并给置信度与理由。
    """
    import json as _json

    from ..tools.msms_calc import enumerate_formulas, calc_isotope_pattern
    from ..spectrum.checks import _parse_formula_counts
    from ..spectrum.fragmentation import annotate_fragments

    doc = _get_doc(spectrum_id)
    if not doc.ms2:
        raise HTTPException(status_code=400, detail="谱图没有 MS2 峰,无法预测分子式")

    ms1 = doc.ms1 or []
    ms2 = doc.ms2 or []
    LOSSES = [18.0106, 46.0055, 28.0313, 44.0262, 17.0265, 27.9949, 34.0055, 62.0004]
    top_ms2 = sorted(ms2, key=lambda p: -p.intensity)[:12]
    ADDUCTS = [("[M+H]+", 1.007276), ("[M]+.", 0.0), ("[M+Na]+", 22.989221)]

    def _loss_score(precursor_mz: float) -> float:
        score = 0.0
        for pk in top_ms2:
            d = precursor_mz - pk.mz
            for L in LOSSES:
                if abs(d - L) < 0.012:
                    score += pk.intensity
                    break
        return score

    def _iso_score(formula: str, precursor_mz: float) -> float:
        try:
            iso = _json.loads(calc_isotope_pattern(formula, top=3))
            m1_exp = None
            for mz, a in (iso.get("peaks") or []):
                if abs(mz - (precursor_mz + 1.00336)) < 0.02:
                    m1_exp = a
                    break
            if m1_exp is None:
                return 0.5
            obs = None
            for pk in ms1:
                if abs(pk.mz - (precursor_mz + 1.00336)) < 0.02:
                    obs = pk.intensity
                    break
            if not obs:
                return 0.6
            return round(min(m1_exp, obs) / max(m1_exp, obs), 3)
        except Exception:
            return 0.5

    pre_cands = []
    for pk in sorted(ms1, key=lambda p: -p.intensity)[:3]:
        for label, a in ADDUCTS:
            neutral = pk.mz - a
            if neutral <= 50 or neutral > 1200:
                continue
            pre_cands.append({"mz": pk.mz, "label": label, "neutral": neutral,
                              "loss": _loss_score(pk.mz)})
    if not pre_cands:
        pk = max(ms2, key=lambda p: p.intensity)
        pre_cands.append({"mz": pk.mz, "label": "[M+H]+", "neutral": pk.mz - 1.007276, "loss": 0.0})
    pre_cands.sort(key=lambda x: (-x["loss"], x["mz"]))
    pre_cands = pre_cands[:2]

    candidates_pool = []
    seen = set()
    for pre in pre_cands:
        try:
            enum = _json.loads(enumerate_formulas(neutral_mass=pre["neutral"], elements="CHNO",
                                                  ppm_tol=8, max_dbe=20, min_dbe=0.0))
        except Exception:
            continue
        for c in (enum.get("candidates") or []):
            f = c.get("formula")
            dbe = c.get("dbe") or 0
            if not f or f in seen:
                continue
            if abs(dbe - round(dbe)) > 0.08 or not (0 <= dbe <= 20):
                continue
            seen.add(f)
            try:
                anns = annotate_fragments(doc, f, tolerance_ppm=10.0)
                frag_support = round(sum(a.intensity for a in anns if a.explainable) /
                                     (sum(a.intensity for a in anns) or 1.0), 3)
            except Exception:
                frag_support = 0.0
            candidates_pool.append({
                "formula": f, "exact_mass": c.get("exact_mass"), "ppm": round(c.get("ppm") or 0, 2),
                "dbe": round(dbe, 1), "n_atoms": c.get("n_atoms"),
                "iso_score": _iso_score(f, pre["mz"]), "adduct": pre["label"],
                "precursor_mz": round(pre["mz"], 4), "loss_score": pre["loss"],
                "frag_support": frag_support,
            })
    candidates_pool.sort(key=lambda x: (-x["frag_support"], x["ppm"], -x["iso_score"]))
    pool = candidates_pool[:15]

    top = sorted(ms2, key=lambda p: -p.intensity)[:20]
    peak_str = "; ".join(f"{p.mz:.3f}@{p.intensity:.0f}" for p in top)

    if not pool:
        system = "你是质谱解谱专家,从 MS1/MS2 信息推断分子式。只输出 JSON,不要多余文字。"
        user = (
            "MS1 质荷比:" + ("; ".join(f"{p.mz:.4f}" for p in ms1) or "无 MS1") +
            "\nMS2 关键峰:" + peak_str +
            "\n" + '{"formula":"例如 C15H10O5","confidence":0-100,"rationale":"一句话"}'
        )
        data = chat_json(user, system=system)
        if data and data.get("formula"):
            return JSONResponse({"formula": str(data["formula"]), "confidence": data.get("confidence"),
                                 "rationale": data.get("rationale", ""), "method": "llm-only"})
        raise HTTPException(status_code=501, detail="预测分子式失败(LLM 未配置)")

    shortlist = "\n".join(
        "- {f}({a}, 母离子 {pm}): ppm {ppm}, DBE {dbe}, 同位素M+1 {iso}, "
        "MS2峰可解释 {fs}, 中性丢失支持 {ls}".format(
            f=c["formula"], a=c["adduct"], pm=c["precursor_mz"], ppm=c["ppm"],
            dbe=c["dbe"], iso=c["iso_score"], fs=c["frag_support"], ls=c["loss_score"])
        for c in pool
    )
    system = ("你是质谱解谱专家。依据 MS1/MS2 与候选分子式短名单,选出最可能的分子式。MS2 峰可解释性(碎片子式能否对上峰)是最重要依据;目标是 400-Da 小分子天然产物(如黄酮类),N 数过高/过低的候选应降权。只输出 JSON。")
    user = (
        "MS1 实测峰:" + ("; ".join(f"{p.mz:.4f}" for p in ms1) or "无") +
        "\nMS2 关键峰:" + peak_str +
        "\n候选短名单(按 MS2 峰可解释性→ppm→同位素排序):\n" + shortlist +
        "\n" + '{"formula":"从短名单里选一个","confidence":0-100,"rationale":"一句话(引用 ppm/DBE/同位素证据)"}'
    )
    data = chat_json(user, system=system)
    if not data or not data.get("formula"):
        raise HTTPException(status_code=501, detail="预测分子式失败(LLM 未配置)")
    formula = str(data["formula"]).strip()
    if _parse_formula_counts(formula) is None:
        formula = pool[0]["formula"]
    return JSONResponse({"formula": formula, "confidence": data.get("confidence"),
                         "rationale": data.get("rationale", ""), "method": "enumeration+llm",
                         "candidates_shortlist": [c["formula"] for c in pool[:8]],
                         "pool_size": len(candidates_pool)})


@router.post("/api/spectrum/{spectrum_id}/analyze")
def analyze_spectrum(spectrum_id: str, req: AnalyzeRequest):
    doc = _get_doc(spectrum_id)
    checks = run_checks(doc)
    formula = (req.formula or "").strip() or None
    elements = [e.strip() for e in (req.elements or []) if e.strip()] or None

    # 一致性校验
    if formula and elements:
        v = validate_formula_elements(formula, elements)
        if not v["ok"]:
            return JSONResponse({"blocked": True, "blocked_reason": v["message"],
                                 "checks": checks.to_dict(), "candidates": [], "radar": None})

    # 阻塞:强峰不足 或 缺 MS1 且无分子式
    if checks.too_few_peaks:
        return JSONResponse({"blocked": True,
                             "blocked_reason": "MS2 强峰不足(<4 个):信息太少,暂不解谱。",
                             "checks": checks.to_dict(), "candidates": [], "radar": None})
    if checks.missing_ms1 and not formula:
        return JSONResponse({"blocked": True,
                             "blocked_reason": "缺少 MS1:请提供分子式,否则分子式难以命中。",
                             "checks": checks.to_dict(), "candidates": [], "radar": None})

    # 确定参考分子式(优先用户输入,否则 LLM 预测)
    predicted_formula = formula
    if not predicted_formula:
        top = sorted(doc.ms2, key=lambda p: -p.intensity)[:25]
        system = "你是质谱解谱专家,从 MS/MS 信息推断分子式。只输出 JSON。"
        user = (f"MS2 关键峰:{'; '.join(f'{p.mz:.3f}@{p.intensity:.0f}' for p in top)}\n"
                '输出 {"formula":"C15H10O5","confidence":80,"rationale":"..."}。')
        data = chat_json(user, system=system)
        if data and data.get("formula"):
            predicted_formula = str(data["formula"]).strip()

    result = generate_candidates(doc, checks=checks, formula=formula,
                                 elements=elements,
                                 predicted_formula=predicted_formula)
    radar_dims = ["大模型自评", "谱图质量", "分子式准确度", "峰可解释性", "预测谱图吻合", "化学知识证据"]
    return JSONResponse({
        "blocked": False,
        "formula": formula,
        "predicted_formula": predicted_formula,
        "checks": checks.to_dict(),
        "radar_dims": radar_dims,
        "candidates": result["candidates"],
        "candidate_count": result["count"],
        "llm_available": bool(result.get("llm_available")),
        "note": ("预测谱图吻合维度目前无模型,以占位呈现。" if result["candidates"] else "没有生成候选。"),
    })


@router.get("/api/mol/svg")
def mol_svg(smiles: str, width: int = 260, height: int = 220):
    svg = mol_to_svg(smiles, width=width, height=height)
    if not svg:
        raise HTTPException(status_code=422, detail="SMILES 无效或无法渲染")
    return HTMLResponse(svg, media_type="image/svg+xml")


# --------------------------------------------------------------------------- #
# 小模型(FRIGID 扩散解谱服务)—— docx:小模型结构生成约 20s 内,提取 top5
# --------------------------------------------------------------------------- #


def _clean_smiles(smiles: str) -> str:
    """去掉粘在 SMILES 上的引号/标签/空白(如 </batch_result>)。"""
    import re as _re
    t = str(smiles or "").strip()
    t = _re.sub(r"<[^>]*>", "", t)
    t = _re.sub(r"[\"'`]", "", t)
    t = _re.sub(r"\s+", "", t)
    t = _re.sub(r"^(batch_result[:：]|json[:：]|smiles[:：])", "", t, flags=_re.I)
    return t


def _repair_smiles(smiles: str, pred: dict):
    """优先清洁;仍无效 → 按命名(母核/位置文本)查黄酮词典修复。
    返回 {smiles, mode: 'valid'|'cleaned'|'dictionary'|None}"""
    from ..spectrum.smiles_dict import find_by_name
    from ..spectrum.candidates import _rdkit_data

    cand = _clean_smiles(smiles)
    if cand and _rdkit_data(cand):
        return {"smiles": cand, "mode": "valid" if cand == str(smiles or "").strip() else "cleaned"}
    if cand and _rdkit_data(cand):
        return {"smiles": cand, "mode": "cleaned"}
    # 命名修复1:词典(常见黄酮名→SMILES)
    text = " ".join([
        str(pred.get("mother_core") or ""),
        str(pred.get("substituent_position") or ""),
        str(pred.get("substituent_count") or ""),
        str(pred.get("smiles") or ""),
    ])
    name, fixed = find_by_name(text)
    if fixed and _rdkit_data(fixed):
        return {"smiles": fixed, "mode": "dictionary", "name": name}
    # 命名修复2:模板化生成(母核类型 + 取代基位置 → 骨架拼接)
    try:
        from ..spectrum.template_builder import template_lookup
        fam_hint = " ".join([str(pred.get("mother_core") or ""), str(pred.get("smiles") or "")])
        tmpl = template_lookup(fam_hint, str(pred.get("substituent_position") or ""))
        if tmpl and _rdkit_data(tmpl):
            return {"smiles": tmpl, "mode": "template", "name": "模板生成(母核+取代基)"}
    except Exception:
        pass
    return {"smiles": None, "mode": None}


def _frigid_top5(doc: SpectrumDoc, formula: str, top_k: int = 5) -> dict:
    import os as _os
    import json as _json
    import requests as _requests
    from ..spectrum.llm import chat_json as _cj
    from ..spectrum.candidates import _rdkit_data

    base = _os.environ.get("FRIGID_BASE", "http://127.0.0.1:18080")
    peaks = [[round(p.mz, 4), float(p.intensity)] for p in sorted(doc.ms2, key=lambda p: -p.intensity)]  # 全谱峰
    sample_n = 512  # 拉满:大模型反正要几分钟,小模型多采样不亏;本地再精选 top_k
    payload = {
        "model": "frigid-base",
        "messages": [{"role": "user", "content": "解谱"}],
        "peaks": peaks,
        "formula": formula,
        "top_k": sample_n,
        "mode": "full",
        "num_samples": sample_n,
    }
    resp = _requests.post(f"{base}/v1/chat/completions", json=payload, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    res = _json.loads(content) if isinstance(content, str) and content.strip().startswith("{") else {}
    cands = res.get("candidates") or []
    # 去重 + 按 tanimoto 精选(可能包含更多样本)
    seen_dedup = set()
    sorted_cands = []
    for c in sorted(cands, key=lambda x: -(x.get("tanimoto") or 0)):
        k = (c.get("smiles") or "").strip()
        if not k or k in seen_dedup:
            continue
        seen_dedup.add(k)
        sorted_cands.append(c)
    out = []
    for i, c in enumerate(sorted_cands[:top_k], 1):
        csmi = (c.get("smiles") or "").strip()
        rd = _rdkit_data(csmi) if csmi else None
        out.append({
            "rank": i,
            "smiles": csmi,
            "inchikey": c.get("inchikey"),
            "tanimoto": c.get("tanimoto"),
            "formula_match": c.get("formula_match"),
            "source": "frigid",
            "formula": (rd or {}).get("formula") or formula,   # 统一:SMILES 重算优先
            "requested_formula": formula,
            "formula_source": "rdkit" if rd else "model",
            "smiles_valid": bool(rd),
            "mw": (rd or {}).get("mw"),

            "score": round((c.get("tanimoto") or 0) * 100, 1) if c.get("tanimoto") is not None else None,
            "sixdim": {"大模型自评": derived_self_conf, "谱图质量": None, "分子式准确度": None if not c.get("formula_match") else 100,
                       "峰可解释性": None, "预测谱图吻合": None, "化学知识证据": None},
            "peak_annotations": [], "peak_explained_ratio": 0.0, "knowledge_hits": [],
        })
    return {"candidates": out, "count": len(out), "sampled": sample_n,
            "raw_returns": len(cands), "unique": len(sorted_cands),
            "elapsed": res.get("elapsed_seconds"),
            "num_unique": res.get("num_unique")}


@router.post("/api/spectrum/{spectrum_id}/small-top5")
def small_model_top5(spectrum_id: str, req: AnalyzeRequest):
    """小模型(FRIGID)端到端结构生成:输入谱图+分子式 → top-k 候选(约 20s)。"""
    doc = _get_doc(spectrum_id)
    formula = (req.formula or "").strip() or None
    if not formula:
        # 缺分子式时尝试 LLM 预测(与 predict-formula 同一逻辑)
        top = sorted(doc.ms2, key=lambda p: -p.intensity)[:25]
        data = _llm_json(f"MS2 关键峰:{'; '.join(f'{p.mz:.3f}' for p in top)}\n"
                         '输出 {"formula":"C15H10O5","confidence":80,"rationale":"..."}')
        if data and data.get("formula"):
            formula = str(data["formula"]).strip()
    if not formula:
        raise HTTPException(status_code=422, detail="小模型需要分子式(未提供且预测失败)")
    try:
        return JSONResponse(_frigid_top5(doc, formula, top_k=5))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"小模型服务不可用:{exc}")


def _llm_json(prompt: str):
    from ..spectrum.llm import chat_json
    return chat_json(prompt, system="你是质谱解谱专家,从 MS/MS 信息推断分子式,只输出 JSON。")






@router.get("/api/mol/fragment-map")
def fragment_map_api(smiles: str, fragment_formula: str):
    """碎片子式 → 分子原子定位:MAGMa(18081)优先 + 暴力割键兜底。
    返回 {matched, method, atom_indices, fragment_smiles?, fragment_svg?}"""
    import os as _os
    import requests as _requests
    from ..spectrum.fragmap import map_fragment, _render_highlight

    # 1) MAGMa(行业标准碎片枚举)
    try:
        base = _os.environ.get("ICEBERG_BASE", "http://127.0.0.1:18081")
        r = _requests.post(f"{base}/v1/magma-fragments",
                           json={"smiles": smiles, "fragment_formula": fragment_formula},
                           timeout=25.0)
        r.raise_for_status()
        j = r.json()
        if j.get("matched"):
            idxs = j.get("atom_indices") or []
            from rdkit import Chem as _Chem
            mol = _Chem.MolFromSmiles(smiles)
            svg = _render_highlight(mol, idxs) if mol else ""
            return JSONResponse({"ok": True, "matched": True, "method": "magma",
                                 "fragment_formula": fragment_formula,
                                 "atom_indices": idxs, "svg": svg, "fragment_svg": svg,
                                 "fragment_smiles": None})
    except Exception:
        pass
    # 2) 暴力割键兜底(整分子丢失型等)
    res = map_fragment(smiles, fragment_formula)
    res["ok"] = bool(res.get("matched"))
    return JSONResponse(res)


@router.get("/api/spectrum/{spectrum_id}/annotations")
def spectrum_annotations(spectrum_id: str, formula: str):
    """即时计算某分子式对该谱的峰-碎片子式标注(供结构查看页用)。"""
    from ..spectrum.fragmentation import annotate_fragments

    doc = _get_doc(spectrum_id)
    anns = annotate_fragments(doc, formula, tolerance_ppm=10.0)
    total = sum(a.intensity for a in anns) or 1.0
    explained = sum(a.intensity for a in anns if a.explainable)
    return JSONResponse({
        "annotations": [a.to_dict() for a in anns],
        "explain_ratio": round(explained / total, 4),
    })


@router.get("/api/mol/molecule")
def molecule_2d_api(smiles: str):
    """可点击分子图数据(原子坐标+键),供前端"谱峰↔分子断裂位点"双向联动。"""
    from ..spectrum.fragmap import molecule_2d

    return JSONResponse(molecule_2d(smiles))


@router.get("/api/mol/structure")
def molecule_structure_api(smiles: str):
    """RDKit 标准结构式 SVG + 原子像素坐标(透明点击层用)。"""
    from ..spectrum.fragmap import molecule_svg_rx

    return JSONResponse(molecule_svg_rx(smiles))


@router.post("/api/spectrum/{spectrum_id}/predict-spectrum")
def predict_spectrum_api(spectrum_id: str, req: dict = Body(default_factory=dict)):
    """ICEBERG 正向预测:SMILES → 预测 MS/MS 峰表;与实测谱算 cosine 相似度。"""
    import os as _os
    import json as _json
    import requests as _requests

    doc = _get_doc(spectrum_id)
    smiles = (req.get("smiles") or "").strip()
    if not smiles:
        raise HTTPException(status_code=400, detail="缺少 smiles")
    # 母离子:MS2 丢失谱打分选 [M+H]+ 型(而非盲目取基峰)
    precursor = 0.0
    _LOSSES = [18.0106, 46.0055, 28.0313, 44.0262, 17.0265, 27.9949, 34.0055, 62.0004]
    _top = sorted(doc.ms2, key=lambda p: -p.intensity)[:12]
    if doc.ms1:
        best_pk, best_sc = None, -1.0
        for pk in sorted(doc.ms1, key=lambda p: -p.intensity)[:4]:
            sc = 0.0
            for p in _top:
                d = pk.mz - p.mz
                if any(abs(d - L) < 0.012 for L in _LOSSES):
                    sc += p.intensity
            if sc > best_sc:
                best_pk, best_sc = pk, sc
        precursor = best_pk.mz if best_pk else max(doc.ms1, key=lambda p: p.intensity).mz
    else:
        precursor = max(doc.ms2, key=lambda p: p.intensity).mz
    base = _os.environ.get("ICEBERG_BASE", "http://127.0.0.1:18081")
    try:
        resp = _requests.post(f"{base}/v1/predict", json={
            "smiles": smiles, "precursor": precursor, "ionization": req.get("ionization", "[M+H]+"),
            "ces": req.get("ces", [35]),
        }, timeout=900)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ICEBERG 服务不可用: {exc}")

    peaks = data.get("peaks") or []
    obs = [[p.mz, p.intensity] for p in doc.ms2]
    # cosine(容差 0.02 Da):预测峰与实测峰匹配
    matched = []
    for pm, pi in peaks:
        best = None
        for om, oi in obs:
            if abs(pm - om) < 0.02:
                if best is None or om < best[0]:
                    best = (om, oi)
        if best:
            matched.append((pi, best[1]))
    pa = sum(x * x for x, _ in [(p[1], 0) for p in peaks]) or 1.0
    oa = sum(oi * oi for _, oi in obs) or 1.0
    pp = sum(pi * pi for pi, _ in matched)
    oo = sum(oi * oi for _, oi in matched)
    cosine = round((pp ** 0.5) * (oo ** 0.5) / ((pa ** 0.5) * (oa ** 0.5)), 4) if matched else 0.0
    # 光谱熵相似度(主指标,Li & Kind 2021;库:ms_entropy)
    entropy = None
    try:
        import numpy as _np
        from ms_entropy import calculate_entropy_similarity as _ces
        pa = _np.array([[m, i] for m, i in peaks], dtype=_np.float64)
        oa2 = _np.array([[p.mz, p.intensity] for p in doc.ms2], dtype=_np.float64)
        # 母离子区(≥ 选定的 [M+H]+ m/z − 2)不计入相似度:预测谱含母离子,实测 MS2 通常排除
        precursor_mz = precursor
        max_mz = (precursor_mz - 2.0) if precursor_mz else -1.0
        entropy = round(float(_ces(pa, oa2, max_mz=max_mz)), 4)
        precursor_excluded = max_mz > 0
    except Exception:
        entropy = None
    return JSONResponse({"ok": True, "peaks": peaks, "n_peaks": len(peaks),
                         "matched_peaks": len(matched), "cosine": cosine,
                         "entropy_similarity": entropy, "similarity_metric": "entropy",
                         "precursor_mz": round(precursor_mz, 4),
                         "precursor_excluded": precursor_excluded if 'precursor_excluded' in dir() else False,
                         "elapsed": data.get("elapsed"), "cached": data.get("cached")})
