"""Offline evaluation entry point, deliberately separate from online retrieval."""
import argparse
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线统计在线检索Top-1/5/10；标签不会发送到网络")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--labels", required=True, help="spectrum_id,smiles或InChIKey标签CSV/JSON；兼容现有input,smiles测试CSV")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    try:
        from macfin.evaluation.retrieval_metrics import evaluate
        summary = evaluate(args.run_dir, args.labels, args.output_dir)
    except (ValueError, OSError, ImportError, KeyError) as exc:
        print("评测未完成：" + str(exc), file=sys.stderr)
        return 2
    print(f"已评测 {summary['evaluated_samples']} 个样品。")
    for name, group in summary["groups"].items():
        result = group["metrics"]["connectivity_top1"]
        print(f"{name}: Top-1 {result['correct']}/{result['total']} ({result['accuracy_pct']}%)，完整检索 {group['completed']} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
