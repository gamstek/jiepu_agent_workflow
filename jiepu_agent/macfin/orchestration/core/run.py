"""Run one real spectrum from a text file; uses the same nodes as the web app."""
import argparse
import json
from datetime import datetime
from pathlib import Path

from ..spectrum.input_parser import parse_spectrum
from ..llm.model_client import ModelSettings
from .service import WorkflowService
from .workflow import Workflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path,nargs="?")
    parser.add_argument("--config", type=Path, default=Path("config/default.py"))
    parser.add_argument("--output-dir", type=Path)
    controls=parser.add_mutually_exclusive_group()
    controls.add_argument("--resume",action="store_true",help="从指定输出目录的LangGraph检查点继续")
    controls.add_argument("--inspect",action="store_true",help="只查看检查点，不调用模型")
    controls.add_argument("--graph",action="store_true",help="输出实际LangGraph的Mermaid图，不调用模型")
    parser.add_argument("--step",action="store_true",help="新运行停在S1前；恢复时只执行一个节点尝试")
    parser.add_argument("--family-review",type=Path,help="可选的人工审阅家族反证JSON；必须绑定输入与全部活动分子式")
    parser.add_argument("--elements",help="S1元素搜索范围，例如CHNOPS；默认WORKFLOW_ELEMENTS或CHNO")
    parser.add_argument("--max-formulas",type=int,help="S1公式保留预算1～128；默认WORKFLOW_MAX_FORMULAS或12，S2仍最多10个")
    parser.add_argument("--memory-mode",choices=("disabled","read_only"),help="经验召回策略；默认WORKFLOW_MEMORY_MODE或read_only")
    parser.add_argument("--memory-dir",type=Path,help="原版记忆目录；默认WORKFLOW_MEMORY_DIR或项目memory目录，只读")
    args = parser.parse_args()
    if args.graph:
        print(Workflow({}).mermaid())
        return 0
    if args.resume or args.inspect:
        if not args.output_dir:parser.error("--resume/--inspect必须提供--output-dir")
        if args.input:parser.error("恢复已有运行时不重新提供输入谱图")
    elif not args.input:parser.error("请提供输入谱图文件，或使用--resume/--inspect/--graph")
    if args.inspect:
        info=WorkflowService.inspect_saved(args.output_dir)
        print(json.dumps(dict(run_id=info["thread_id"],checkpoint_id=info["checkpoint_id"],next_nodes=info["next_nodes"],
            run_status=info["state"]["run_status"],stages=info["state"]["stages"]),ensure_ascii=False,indent=2))
        return 0
    run_id = datetime.now().strftime("%Y%m%d%H%M%S%f")
    output = args.output_dir or Path("result/workflow_cli") / run_id
    spectrum = None if args.resume else parse_spectrum(args.input.read_text(encoding="utf-8-sig"), spectrum_id=args.input.stem)

    def progress(kind, payload):
        if kind == "step_started":
            print(f"Stage {payload['step']}/{payload['max_steps']}", flush=True)

    service = WorkflowService(ModelSettings.from_config(args.config), output_dir=output, emit=progress,family_review_path=args.family_review,
        elements=args.elements,max_formulas=args.max_formulas,memory_mode=args.memory_mode,memory_dir=args.memory_dir)
    if args.resume:service.resume(single_step=args.step)
    else:service.run(spectrum, run_id=run_id,single_step=args.step)
    if service.latest.run_status!="finished":
        print("Paused; next: "+", ".join(service.graph_info["next_nodes"]))
        print(f"Artifacts: {output.resolve()}")
        return 0
    result = service.latest.validation_report
    print(f"Decision: {result.decision}; selected structures: {len(result.selected_structure_ids)}", flush=True)
    print(f"Artifacts: {output.resolve()}", flush=True)
    return 0 if result.decision == "candidate_set" else 2


if __name__ == "__main__":
    raise SystemExit(main())
