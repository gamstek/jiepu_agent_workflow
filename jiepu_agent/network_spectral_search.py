"""Independent online retrieval CLI. Does not change or invoke S1–S6."""
import argparse
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description="独立联网谱库检索：MoNA / GNPS，不调用大模型，不读取结构标签")
    parser.add_argument("--input", required=True, help="单谱/多谱JSON、MGF、>ms2peaks文本或现有测试CSV")
    parser.add_argument("--output-dir", required=True, help="新的运行目录，已有结果不会覆盖")
    parser.add_argument("--sources", nargs="+", choices=("mona", "gnps"), default=["mona"])
    parser.add_argument("--ms-level", type=int, choices=(2,), help="输入缺少MS级别时明确声明为MS2")
    parser.add_argument("--adduct", help="仅补充输入缺少的加合物，不从结构或峰表猜测")
    parser.add_argument("--mass-convention", choices=("ion_mz",), help="确认旧parentmass字段是实测前体离子m/z")
    parser.add_argument("--limit", type=int, help="只运行前N条输入，用于小样本联调")
    parser.add_argument("--allow-spectrum-upload", action="store_true", help="允许GNPS将预处理后的MS2峰表发送至UCSD")
    parser.add_argument("--cache-dir", help="可选HTTP响应缓存目录；运行目录始终保存原始响应")
    parser.add_argument("--gnps-library", default="gnpslibrary")
    parser.add_argument("--no-resolve-smiles", action="store_true", help="关闭按已命中InChIKey向PubChem补全缺失SMILES")
    from macfin.retrieval.runner import DEFAULTS, configuration, run_batch
    floats = {"precursor_ppm": "前体ppm容差", "fragment_ppm": "MoNA碎片ppm容差", "fragment_da": "碎片绝对容差Da；MoNA取ppm/Da较宽窗口，GNPS仅用Da",
              "min_cosine": "候选相似度阈值，非正确概率", "relative_cutoff": "相对碎片基峰强度阈值，0.01=1%%",
              "precursor_exclusion_da": "移除前体附近及更高m/z峰的窗口Da", "request_timeout": "单次请求超时秒数",
              "source_budget": "每张谱每个来源的时间预算秒数", "cache_ttl": "可选缓存有效期秒数"}
    integers = {"min_matches": "最小匹配碎片峰数", "max_peaks": "保留最强碎片峰数", "max_records": "来源参考谱/注释预算",
                "max_pages": "MoNA分页预算", "top_k": "每来源输出前K个结构候选"}
    for name, description in floats.items():
        parser.add_argument("--" + name.replace("_", "-"), type=float, default=DEFAULTS[name], help=f"{description}；默认{DEFAULTS[name]}")
    for name, description in integers.items():
        parser.add_argument("--" + name.replace("_", "-"), type=int, default=DEFAULTS[name], help=f"{description}；默认{DEFAULTS[name]}")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if "gnps" in args.sources and not args.allow_spectrum_upload:
        parser.error("GNPS uploads your MS2 peaks to UCSD; explicitly enable --allow-spectrum-upload to use it")
    try:
        from macfin.retrieval.inputs import load_measurements
        cfg = configuration(**{name: getattr(args, name) for name in DEFAULTS if name != "resolve_smiles"},
                            resolve_smiles=not args.no_resolve_smiles)
        measurements = load_measurements(args.input, limit=args.limit, ms_level=args.ms_level,
                                         adduct=args.adduct, mass_convention=args.mass_convention)
        results = run_batch(measurements, cfg, list(dict.fromkeys(args.sources)), args.output_dir,
                            cache_dir=args.cache_dir, progress=lambda line: print(line, flush=True))
    except (ValueError, OSError, ImportError, TypeError) as exc:
        print(f"检索未完成：{exc}", file=sys.stderr)
        return 2
    print("报告：" + str((Path(args.output_dir) / "report.html").resolve()))
    return 1 if any(r["incomplete"] for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
