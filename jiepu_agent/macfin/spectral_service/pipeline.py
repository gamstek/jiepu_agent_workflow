"""Reference retrieval -> formula evidence -> candidate fragmentation -> synthesis."""
import json
from pathlib import Path

from macfin.retrieval.matching import preprocess
from macfin.retrieval.runner import configuration, run_batch
from macfin.retrieval.transport import digest, write_json
from .chemistry import explained_coverage, ion_shift, validate_candidate
from .synthesis import synthesize
from .tools import ToolRunner


def peak_file(path, peaks):
    write_json(path, dict(schema_version="ms_peaks_v1", ms_level=2,
                         peaks=[dict(mz=mz,intensity=intensity) for mz,intensity in peaks]))


def analyze_one(query, options, settings, directory, progress, cancelled, *, tool_runner=None, retrieval_runner=run_batch):
    if options.mode == "agent":
        from .agent import analyze_agent
        return analyze_agent(query,options,settings,directory,progress,cancelled,tool_runner=tool_runner)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tools = tool_runner or ToolRunner(settings, cancelled)
    tools.check_cancelled()
    progress("检索参考谱", query["spectrum_id"])
    cfg = configuration(precursor_ppm=options.precursor_ppm, fragment_ppm=options.fragment_ppm,
                        fragment_da=options.fragment_da, min_cosine=options.min_cosine,
                        min_matches=options.min_matches, relative_cutoff=options.relative_cutoff,
                        max_peaks=100, max_records=500, top_k=max(10,options.max_candidates),
                        allow_spectrum_upload=options.allow_spectrum_upload, source_budget=options.retrieval_budget)
    retrieval = retrieval_runner([query], cfg, options.sources, directory / "retrieval", cache_dir=settings.cache_dir / "http")[0]
    result = dict(spectrum_id=query["spectrum_id"], measurement=query, mode=options.mode, retrieval=retrieval,
                  tools={}, candidates=[], rejected_candidates=[], model=None, selected_candidate_id=None,
                  status="completed", limitations=["所有输出均为候选注释，不是唯一结构或立体化学确证"])
    if query.get('mass_input_provenance',{}).get('requires_verification'):
        result['limitations'].append(query['mass_input_provenance']['note'])
    if options.mode == "retrieval":
        result["status"] = "partial" if retrieval["incomplete"] else "completed"
        write_json(directory / "analysis.json", result)
        return result
    tools.check_cancelled()
    fragments, prep = preprocess(query["peaks"], query["precursor_mz"], relative_cutoff=options.relative_cutoff, max_peaks=100)
    if not fragments:
        result.update(status="partial", limitations=["没有可供核验的碎片峰"])
        write_json(directory / "analysis.json", result)
        return result
    processed_file, raw_file = directory / "fragments.json", directory / "raw_peaks.json"
    peak_file(processed_file,fragments)
    peak_file(raw_file,query["peaks"])
    result["preprocessing"] = prep
    neutral_mass = query["precursor_mz"] - float(ion_shift(query["adduct"]))
    shared = dict(peaks_file=str(processed_file), monomer_adduct=query["adduct"],
                  fragment_tolerance_ppm=options.fragment_ppm, fragment_tolerance_da=options.fragment_da)
    progress("SIRIUS 分子式与碎裂树",query["spectrum_id"])
    sirius = tools.run("sirius",dict(peaks_file=str(raw_file),monomer_precursor_mz=query["precursor_mz"],
        monomer_adduct=query["adduct"],profile=options.profile,precursor_tolerance_ppm=options.precursor_ppm,
        fragment_tolerance_ppm=options.fragment_ppm,elements=options.elements,bottom_up_search="CUSTOM",candidates=5),directory / "sirius.json")
    result["tools"]["sirius"] = sirius
    tools.check_cancelled()
    progress("中性丢失证据",query["spectrum_id"])
    result["tools"]["neutral_loss"] = tools.run("neutral_loss",dict(peaks_file=str(processed_file),precursor_mz=query["precursor_mz"],
        precursor_charge=1 if query["polarity"] == "positive" else -1,
        loss_tolerance_da=max(options.fragment_da*2,query["precursor_mz"]*options.fragment_ppm*2e-6),
        mode="all_pairs"),directory / "neutral_loss.json")
    pool = {}

    def add(smiles, name, evidence=None, metfrag=None):
        if not smiles:
            return
        validation = validate_candidate(smiles,query,options.precursor_ppm)
        if not validation.get("mass_pass"):
            result["rejected_candidates"].append(dict(smiles=smiles,name=name,validation=validation))
            return
        canonical = validation["canonical_smiles"]
        if canonical not in pool:
            pool[canonical] = dict(candidate_id="c-" + digest(canonical)[:12],smiles=canonical,name=name,
                                   validation=validation,library_evidence=[],metfrag=None,magma=None)
        candidate = pool[canonical]
        if evidence:
            candidate["library_evidence"].append(evidence)
        if metfrag:
            candidate["metfrag"] = {k:metfrag.get(k) for k in ("score","fragmenter_score","num_explained_peaks","explained_peaks","source_db")}

    for source in retrieval["source_results"]:
        for candidate in source["candidates"][:options.max_candidates]:
            add(candidate.get("smiles"),candidate.get("name"),{k:candidate.get(k) for k in ("source","record_id","source_url","score","algorithm","matched_peak_count","query_intensity_coverage")})
    tools.check_cancelled()
    progress("MetFrag 候选碎裂与排序",query["spectrum_id"])
    metfrag_args = dict(**shared,neutral_precursor_mass=neutral_mass,maximum_tree_depth=options.metfrag_depth)
    if pool:
        metfrag_args["candidates_smiles"] = ",".join(list(pool)[:options.max_candidates])
        subcommand = "score-smiles"
    else:
        top_formula = sirius.get("data",{}).get("top_formula_candidate")
        metfrag_args.update(database="PubChem",max_candidates=options.max_candidates,pubchem_max_cids=200,
                            pubchem_retrieval_timeout_s=min(120,settings.tool_timeout))
        if isinstance(top_formula,str) and top_formula:
            metfrag_args["formula"] = top_formula
        else:
            metfrag_args.update(elements=options.elements,database_mass_tolerance_ppm=options.precursor_ppm)
        subcommand = "database-search"
        result["limitations"].append("PubChem回退仅搜索首选分子式（或明确的质量窗口），并受候选数量/时间预算限制")
    metfrag = tools.run("metfrag",metfrag_args,directory / "metfrag.json",subcommand=subcommand)
    result["tools"]["metfrag"] = metfrag
    for candidate in metfrag.get("data",{}).get("candidates",[])[:options.max_candidates]:
        add(candidate.get("smiles"),candidate.get("name"),metfrag=candidate)
    candidates = list(pool.values())
    candidates.sort(key=lambda c: -(c.get("metfrag") or {}).get("fragmenter_score",-1))
    for index,candidate in enumerate(candidates[:options.max_magma_candidates],1):
        tools.check_cancelled()
        progress(f"MAGMa 子结构核验 {index}/{min(len(candidates),options.max_magma_candidates)}",query["spectrum_id"])
        magma = tools.run("magma",dict(**shared,smiles=candidate["smiles"],monomer_precursor_mz=query["precursor_mz"],
            precursor_tolerance_ppm=options.precursor_ppm,max_broken_bonds=options.max_broken_bonds,max_water_losses=1),
            directory / (candidate["candidate_id"] + "-magma.json"))
        result["tools"][candidate["candidate_id"] + ":magma"] = magma
        explained = magma.get("data",{}).get("explained_peaks",[])
        candidate["magma"] = dict(status=magma["status"], coverage=explained_coverage(fragments,explained,options.fragment_ppm,options.fragment_da)
            if magma["status"] == "completed" else None, explained_peaks=explained,
            error=magma.get("error"))
    candidates.sort(key=lambda c: (-((c.get("magma") or {}).get("coverage") or {}).get("intensity_coverage",-1),
                                   -((c.get("magma") or {}).get("coverage") or {}).get("matched_peak_count",-1),
                                   -(c.get("metfrag") or {}).get("fragmenter_score",-1)))
    result["candidates"] = candidates
    result["program_candidate_order"] = [c["candidate_id"] for c in candidates]
    tools.check_cancelled()
    if options.use_model:
        progress("模型综合核验与候选比较",query["spectrum_id"])
        result["model"] = synthesize(settings,{**query,"peaks":fragments},candidates,sirius,directory,
                                     neutral_loss_result=result["tools"].get("neutral_loss"))
        if result["model"]["status"] == "completed":
            result["selected_candidate_id"] = result["model"]["selected_candidate_id"]
            result["selection_source"] = "model_comparison_of_computed_evidence"
        else:
            result["selection_source"] = "abstained_model_unavailable_or_no_mass_valid_candidates"
    else:
        result["model"] = dict(status="not_run",reason="Disabled by request")
        result["selection_source"] = "program_order_only_no_final_model_selection"
    incomplete_tools = any(t["status"] != "completed" or t.get("data",{}).get("status") in ("tool_failure","incomplete_retrieval") for t in result["tools"].values())
    if retrieval["incomplete"] or incomplete_tools or (options.use_model and result["model"]["status"] == "error"):
        result["status"] = "partial"
    if not candidates:
        result["limitations"].append("未取得通过结构和前体质量核对的候选；不生成新的SMILES补齐答案")
    if len(candidates) > options.max_magma_candidates:
        result["limitations"].append("MAGMa只核验预算内候选，未计算者不作为化学否决")
    write_json(directory / "analysis.json",result)
    return result


def analyze_batch(measurements,options,settings,directory,progress,cancelled):
    from .report import write_analysis_report
    results = []
    directory = Path(directory)
    for index,query in enumerate(measurements,1):
        if cancelled():
            from .tools import Cancelled
            raise Cancelled("Task cancelled")
        case_dir = directory / f"sample-{index:03d}"
        result = analyze_one(query,options,settings,case_dir,progress,cancelled)
        result["artifact_directory"] = case_dir.name
        results.append(result)
        write_json(directory / "analysis_results.json",dict(results=results))
        write_analysis_report(directory,results)
    return dict(status="partial" if any(r["status"] != "completed" for r in results) else "completed",
                processed=len(results),samples=[dict(spectrum_id=r["spectrum_id"],status=r["status"],
                    candidate_count=len(r["candidates"]) if r["mode"] != "retrieval" else None,
                    retrieval_candidate_counts={s["source"]:len(s["candidates"]) for s in r["retrieval"]["source_results"]},
                    selected_candidate_id=r["selected_candidate_id"]) for r in results])
