"""Offline CLI: evaluate any number of completed Top-1 predictions against labels."""
import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="统计已完成预测的四项Top-1准确率及可选MCES；不调用模型API")
    parser.add_argument("--predictions", required=True, help="predictions.csv、prediction_record.json或包含单次记录的结果目录")
    parser.add_argument("--labels", default=str(Path(__file__).resolve().parent.parent / "batch_测试二_input.csv"),
        help="含input(或ID)、smiles、mother_core的真实标签CSV")
    parser.add_argument("--output-dir", default="result/evaluation", help="输出统计JSON、逐样品CSV和Markdown报告")
    parser.add_argument("--repeats", choices=("all", "latest"), default="all", help="重复测试样品：all每次运行计一条；latest只取每样品最新运行")
    parser.add_argument("--stereo", choices=("ignore", "strict"), default="ignore", help="完整结构比较：默认忽略立体；strict严格比较")
    parser.add_argument("--mces", action="store_true", help="额外计算Top-1 MCES边距离及≤4/≤8命中率（不按键级加权）")
    parser.add_argument("--mces-timeout", type=int, default=15, help="单对MCES搜索超时秒数，默认15；超时不冒充精确距离")
    args = parser.parse_args()
    if args.mces_timeout < 1:
        parser.error("--mces-timeout必须是至少1秒的正整数")
    try:
        from macfin.evaluation.prediction_metrics import evaluate, write_outputs
        summary, rows = evaluate(args.predictions, args.labels, repeats=args.repeats, stereo=args.stereo,
            mces=args.mces, mces_timeout=args.mces_timeout)
        directory = write_outputs(args.output_dir, summary, rows)
    except (ValueError, OSError, ImportError) as exc:
        print("评测未完成：" + str(exc), file=sys.stderr)
        return 2
    print(f"已统计 {summary['total']} 次运行（{summary['unique_samples']} 个样品），失败/弃权 {summary['abstentions']} 条。")
    for metric in summary["metrics"].values():
        rate = f"{metric['accuracy_pct']:g}%" if metric["accuracy_pct"] is not None else f"待判{metric['unassessable']}条，未完整计算"
        print(f"{metric['title']}：{metric['correct']}/{metric['total']}，{rate}")
    if "mces" in summary:
        for key, title in [("hit_le_4", "Top-1 MCES≤4"), ("hit_le_8", "Top-1 MCES≤8")]:
            result = summary["mces"][key]
            rate = f"{result['pct']:g}%" if result["pct"] is not None else f"待判{summary['mces']['unresolved']}条"
            print(f"{title}：{result['count']}/{result['total']}，{rate}")
    print("结果目录：" + str(directory.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
