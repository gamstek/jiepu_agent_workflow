"""Export deterministic S1 examples from an archived CSV input column, no LLM.

Selection is the first N distinct spectra in source order, never reference
answers or model success. Existing output directories are not overwritten.
"""
import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .calculations import FactCardBuilder, ToolRunner, search_configuration
from .input_parser import parse_spectrum
from ..core.recovery import ENGINE_VERSION
from ..core.schemas import FactCard
from ..core.state import WorkflowState
from ..llm.shared_context import compact_fact_card, FACT_SUMMARY_VERSION


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding="utf-8")


def export(source,output,limit=20):
    source,output=Path(source),Path(output)
    if not 1<=limit<=100:raise ValueError("limit必须为1到100")
    if output.exists():raise ValueError("输出目录已存在，请使用新目录，避免覆盖实验")
    selected,duplicates,seen=[],[],set()
    with source.open(encoding="utf-8-sig",newline="") as handle:
        reader=csv.DictReader(handle)
        if "input" not in (reader.fieldnames or ()):raise ValueError("CSV必须包含input列")
        for row_number,row in enumerate(reader,1):
            # CSV reference-answer columns are deliberately never accessed.
            raw=row["input"]
            start=re.search(r"(?m)^>compound\s",raw)
            if not start:raise ValueError(f"源记录{row_number}缺少>compound")
            text=raw[start.start():].strip()+"\n"
            spectrum=parse_spectrum(text,spectrum_id=f"source-row-{row_number}")
            identity=json.dumps(spectrum.model_dump(mode="json",exclude={"spectrum_id","raw_text"}),sort_keys=True)
            identity=hashlib.sha256(identity.encode()).hexdigest()
            if identity in seen:
                duplicates.append(row_number);continue
            seen.add(identity)
            selected.append((row_number,raw,text,spectrum))
            if len(selected)==limit:break
    if len(selected)<limit:raise ValueError(f"仅发现{len(selected)}张不同谱图，不能冒充{limit}张")
    output.mkdir(parents=True)
    settings=search_configuration()
    manifest=dict(created_at=datetime.now(timezone.utc).isoformat(),engine_version=ENGINE_VERSION,
        source=str(source.resolve()),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        selection=f"前{limit}张不同谱图，保持源记录顺序；不按答案或计算成功筛选",duplicates_skipped=duplicates,
        reference_columns_used=False,model_calls=0,search_configuration=settings,
        summary_version=FACT_SUMMARY_VERSION,full_evidence_schema="FactCard.schema.json",samples=[])
    write(output/"FactCard.schema.json",FactCard.model_json_schema())
    for number,(row_number,raw,text,spectrum) in enumerate(selected,1):
        sample=output/f"{number:02d}"
        sample.mkdir()
        (sample/"input.txt").write_text(text,encoding="utf-8")
        runner=ToolRunner()
        state=WorkflowState.from_spectrum(run_id=f"fact-example-{number:02d}",spectrum=spectrum,code_version=ENGINE_VERSION)
        state=state.validated_update(current_attempt_id=f"{state.run_id}:S1:1")
        runner.begin_attempt(state.current_attempt_id)
        entry=dict(number=number,source_record=row_number,spectrum_id=spectrum.spectrum_id,input_hash=state.input_hash,
            source_input_sha256=hashlib.sha256(raw.encode()).hexdigest(),tool_version=runner.version,
            input_file=f"{number:02d}/input.txt",tool_log=f"{number:02d}/tool_calls.json")
        try:
            card=FactCardBuilder(runner,**settings)(state).fact_card
            encoded=card.model_dump(mode="json")
            assert FactCard.model_validate(encoded)==card
            write(sample/"fact_card.json",encoded)
            write(sample/"fact_card_evidence.json",encoded)
            summary=compact_fact_card(card)
            write(sample/"fact_card_summary.json",summary)
            entry.update(status="generated",fact_card_file=f"{number:02d}/fact_card.json",peaks=len(card.spectrum.peaks),
                summary_file=f"{number:02d}/fact_card_summary.json",evidence_file=f"{number:02d}/fact_card_evidence.json",
                summary_json_chars=len(json.dumps(summary,ensure_ascii=False)),
                evidence_json_chars=len(json.dumps(encoded,ensure_ascii=False)),
                computed_peaks=len(card.coverage.computed_peak_ids),formula_count=len(card.formula_candidates),
                truncated_formula_count=len(card.formula_search.omitted),isotope_observed=card.isotope_observed.status.value)
        except Exception as exc:
            entry.update(status="error",error_type=type(exc).__name__,error=str(exc))
        write(sample/"tool_calls.json",runner.records)
        manifest["samples"].append(entry)
        write(output/"manifest.json",manifest)
        print(f"{number}/{limit} {spectrum.spectrum_id}: {entry['status']}",flush=True)
    manifest["generated_count"]=sum(e["status"]=="generated" for e in manifest["samples"])
    write(output/"manifest.json",manifest)
    lines=["# 事实卡交付样例", "",f"代码版本：{ENGINE_VERSION}；生成{manifest['generated_count']}/{limit}条。",
        "只使用源CSV的input列，按源顺序取前N张不同谱图，不读取答案，不调用大模型。",
        "", "优先查看每条的fact_card_summary.json，它与服务模型读取的精简事实卡使用同一个生成函数。",
        "fact_card_evidence.json保存完整S1计算证据；fact_card.json是兼容旧交付路径的完整卡副本。",
        f"FactCard.schema.json约束完整卡；精简卡是summary_version={FACT_SUMMARY_VERSION}的确定性投影，不能用完整卡schema直接校验。",
        "精简卡保留全部原始峰和保留的分子式候选；候选组成不是结构确证，缺实测同位素保持missing_input。",
        "这20条是A2事实卡样例，不代表20条完整解谱成功或PPT评测结果。",
        "", "|序号|样本|精简事实卡|完整证据|原始峰数|计算峰数|分子式候选数|", "|---|---|---|---|---|---|---|"]
    for e in manifest["samples"]:
        if e["status"]=="generated":
            lines.append(f"|{e['number']:02d}|{e['spectrum_id']}|[查看]({e['summary_file']})|[查看]({e['evidence_file']})|{e['peaks']}|{e['computed_peaks']}|{e['formula_count']}|")
        else:lines.append(f"|{e['number']:02d}|{e['spectrum_id']}|生成失败：{e['error_type']}|||||")
    (output/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--limit",type=int,default=20)
    args=parser.parse_args()
    result=export(args.source,args.output_dir,args.limit)
    return 0 if result["generated_count"]==args.limit else 2


if __name__=="__main__":raise SystemExit(main())
