#!/usr/bin/env python3
"""
阶段C: Qwen2.5-VL 批量提取裂解信息 (裂解类型/断裂键/碎片m/z/通路)

输入: result/extract_pipeline/manifest.json + figures/
输出: result/extract_pipeline/vlm/vlm_results.json
  [{
    "file", "page", "section", "kind",
    "compound_name", "fragmentation_type", "broken_bonds",
    "fragment_ions": [{"mz", "formula_hint", "structure_desc"}],
    "pathway", "raw_vlm"
  }]

提示词基于 Niessen 书第3章 EE 碎裂术语体系。
"""
import os
import re
import sys
import json
import time
import argparse

MODEL_DIR = os.environ.get(
    "QWEN_VL_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models", "Qwen2.5-VL-7B-Instruct"))

PROMPT = """你是质谱碎裂解析专家。这是一张来自 Niessen《Interpretation of MS-MS Mass Spectra of Drugs and Pesticides》的插图(质谱图/结构式/碎裂示意图)。
请提取图中呈现的碎裂知识, 输出严格JSON(不要其他任何文字):
{
  "compound_name": "化合物名称(若图中可见, 否则null)",
  "fragmentation_type": ["裂解类型列表, 从: 诱导断裂/电荷位点碎裂, 游离基碎裂, H-重排碎裂, α-断裂, β-断裂, γ-氢重排(McLafferty), retro-Diels-Alder(RDA), 中性丢失(如H2O/NH3/CO/CO2/甲醇), 电荷远程碎裂(CRF), 其他(注明)"],
  "broken_bonds": "断裂的化学键描述(如 C-N 键、O-烷基键, 若图中可见)",
  "fragment_ions": [{"mz": "m/z数值(若可见, 否则null)", "formula_hint": "碎片可能的分子式或组成提示", "structure_desc": "碎片结构描述"}],
  "pathway": "文字描述整条碎裂通路(前体离子→碎片离子→子碎片, 含图中标注的m/z)",
  "key_observation": "图中最重要的一个质谱规律观察(如: 偶电子离子、奇电子离子、互补离子对等)"
}
若图中没有碎裂信息, fragmentation_type 给 ["无碎裂信息"] 且其他字段用 null/[]。"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default="result/extract_pipeline")
    ap.add_argument("--limit", type=int, default=0, help="只处理前N张")
    ap.add_argument("--sections", default="ch3,ch4,ch5", help="逗号分隔的章节过滤")
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()

    pd = os.path.abspath(args.pipeline)
    fig_dir = os.path.join(pd, "figures")
    vlm_dir = os.path.join(pd, "vlm")
    os.makedirs(vlm_dir, exist_ok=True)
    sections = set(args.sections.split(","))

    manifest = json.load(open(os.path.join(pd, "manifest.json")))["figures"]
    targets = [m for m in manifest if m["section"].split(":")[0] in sections]
    if args.limit:
        targets = targets[:args.limit]
    print(f"[Qwen2.5-VL] 目标: {len(targets)} 张 ({sorted(sections)})")

    from transformers import Qwen2_5_VLForConditionalGeneration, AutoProcessor
    import torch
    t0 = time.time()
    processor = AutoProcessor.from_pretrained(MODEL_DIR, local_files_only=True)
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
        MODEL_DIR, local_files_only=True, torch_dtype=torch.bfloat16, device_map=args.device)
    print(f"[Qwen2.5-VL] 模型就绪 {time.time()-t0:.0f}s")

    results, n_err = [], 0
    for i, m in enumerate(targets):
        fpath = os.path.join(fig_dir, m["file"])
        if not os.path.exists(fpath):
            continue
        messages = [{"role": "user", "content": [
            {"type": "image", "image": fpath}, {"type": "text", "text": PROMPT}]}]
        try:
            text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            inputs = processor(text=[text], images=[fpath], return_tensors="pt").to(args.device)
            with torch.inference_mode():
                gen = model.generate(**inputs, max_new_tokens=768, do_sample=False)
            out = processor.batch_decode(gen[:, inputs["input_ids"].shape[1]:],
                                         skip_special_tokens=True)[0]
            # 提取 JSON
            mch = re.search(r"\{.*\}", out, re.S)
            data = json.loads(mch.group(0)) if mch else {"parse_error": out[:200]}
            data["raw_vlm"] = out[:400]
        except Exception as e:
            data = {"error": f"{type(e).__name__}: {e}"}
            n_err += 1
        rec = {"file": m["file"], "page": m["page"], "section": m["section"],
               "kind": m["kind"]}
        rec.update(data)
        results.append(rec)
        if (i + 1) % 10 == 0:
            print(f"  进度 {i+1}/{len(targets)} (err={n_err})")

    json.dump({"total": len(results), "results": results},
              open(os.path.join(vlm_dir, "vlm_results.json"), "w"),
              ensure_ascii=False, indent=1)
    print(f"完成: {len(results)} 张, 异常 {n_err}")
    print(f"结果 → {os.path.join(vlm_dir, 'vlm_results.json')}")


if __name__ == "__main__":
    main()
