"""
.ms 谱图文件 → JSON 解析脚本。

.ms 标准格式:
    >compound TCMNPID0238288
    >parentmass 344.082724
    >ionization [M+H]+
    >instrument ESI-ITFT
    >ms2peaks
    162.0680 0.024000
    168.0060 0.203000
    ...

用法:
    python3 parse_ms.py TCMNPID0238288.ms              # 打印 JSON
    python3 parse_ms.py TCMNPID0238288.ms -o out.json  # 写入文件

永远用 json.dumps 生成 JSON，不要手拼字符串——
手拼 '{"parentmass": ' + x 会漏引号/闭合括号，导致
json.loads 报 "Expecting ',' delimiter: line 1 column 26 (char 25)"。
"""
import argparse
import json
import sys


def parse_ms_file(path: str) -> dict:
    meta: dict = {}
    peaks = []
    in_peaks = False
    with open(path, "r", encoding="utf-8", errors="replace") as fp:
        for raw in fp:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(">"):
                in_peaks = False
                parts = line[1:].split(" ", 1)
                key = parts[0].strip()
                value = parts[1].strip() if len(parts) > 1 else ""
                if key == "ms2peaks":
                    in_peaks = True
                elif key in ("parentmass", "precursormass", "rt"):
                    meta[key] = float(value)
                else:
                    meta[key] = value
            elif in_peaks:
                fields = line.split()
                if len(fields) >= 2:
                    try:
                        peaks.append([float(fields[0]), float(fields[1])])
                    except ValueError:
                        continue
    if "peaks" not in meta:
        meta["peaks"] = peaks
    else:
        meta["ms2peaks"] = peaks
    return meta


def main():
    parser = argparse.ArgumentParser(description=".ms 谱图文件解析为 JSON")
    parser.add_argument("ms_file", help=".ms 文件路径")
    parser.add_argument("-o", "--output", help="输出 JSON 文件（默认打印到 stdout）")
    args = parser.parse_args()

    try:
        data = parse_ms_file(args.ms_file)
    except FileNotFoundError:
        print(f"错误: 文件不存在 {args.ms_file}", file=sys.stderr)
        sys.exit(1)

    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"已写入 {args.output}")
    else:
        print(text)


if __name__ == "__main__":
    main()
