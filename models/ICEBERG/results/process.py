#!/usr/bin/env python3
"""Export ICEBERG PredSpecDB HDF5 predictions to CSV, MGF, and MSP.

Default input:
  results/iceberg_smiles/preds.hdf5

Default outputs:
  results/iceberg_smiles/preds.csv
  results/iceberg_smiles/preds.mgf
  results/iceberg_smiles/preds.msp
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Iterable

import numpy as np

import ms_pred.common as common


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export ICEBERG PredSpecDB HDF5 predictions to CSV, MGF, and MSP."
    )
    parser.add_argument(
        "--input",
        default="results/iceberg_smiles/preds.hdf5",
        help="Path to ICEBERG PredSpecDB HDF5 file.",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Output directory. Defaults to the HDF5 file directory.",
    )
    parser.add_argument(
        "--prefix",
        default=None,
        help="Output filename prefix. Defaults to the input HDF5 stem.",
    )
    parser.add_argument(
        "--formats",
        nargs="+",
        choices=("csv", "mgf", "msp", "all"),
        default=["all"],
        help="Formats to write. Default: all.",
    )
    parser.add_argument(
        "--min-intensity",
        type=float,
        default=0.0,
        help="Drop peaks with intensity <= this value. Default: 0.0.",
    )
    parser.add_argument(
        "--sort-by-mz",
        action="store_true",
        help="Sort peaks by m/z instead of keeping ICEBERG score/intensity order.",
    )
    return parser.parse_args()


def selected_formats(values: Iterable[str]) -> set[str]:
    values = set(values)
    if "all" in values:
        return {"csv", "mgf", "msp"}
    return values


def iter_spectra(h5_path: Path, min_intensity: float = 0.0, sort_by_mz: bool = False):
    db = common.PredSpecDB(h5_path)
    try:
        for item in db.get_all_specs():
            if len(item) == 2:
                name, composite = item
                remark = None
            elif len(item) == 3:
                name, remark, composite = item
            else:
                raise ValueError(f"Unexpected PredSpecDB item: {item!r}")

            for ce_key, spec_obj in composite.items():
                spec = spec_obj.spec
                if spec is None or len(spec) == 0:
                    continue

                spec = np.asarray(spec, dtype=float)
                spec = spec[spec[:, 1] > min_intensity]
                if sort_by_mz and len(spec) > 0:
                    spec = spec[np.argsort(spec[:, 0], kind="stable")]

                yield {
                    "name": name,
                    "remark": remark or spec_obj.remark or "",
                    "smiles": spec_obj.root_canonical_smiles or "",
                    "adduct": spec_obj.adduct or "",
                    "collision_energy": float(spec_obj.collision_energy),
                    "peaks": spec,
                }
    finally:
        db.close()


def spectrum_id(record: dict) -> str:
    ce = f"{record['collision_energy']:.0f}"
    if record["remark"]:
        return f"{record['name']}|{record['remark']}|CE{ce}"
    return f"{record['name']}|CE{ce}"


def write_csv(records: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "spectrum_id",
            "name",
            "remark",
            "smiles",
            "adduct",
            "collision_energy",
            "peak_rank",
            "mz",
            "intensity",
        ])
        for record in records:
            sid = spectrum_id(record)
            for rank, (mz, inten) in enumerate(record["peaks"], start=1):
                writer.writerow([
                    sid,
                    record["name"],
                    record["remark"],
                    record["smiles"],
                    record["adduct"],
                    f"{record['collision_energy']:.0f}",
                    rank,
                    f"{mz:.6f}",
                    f"{inten:.8g}",
                ])


def write_mgf(records: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            parent_mass = ""
            if record["peaks"].size > 0:
                parent_mass = ""
            handle.write("BEGIN IONS\n")
            handle.write(f"TITLE={spectrum_id(record)}\n")
            if record["smiles"]:
                handle.write(f"SMILES={record['smiles']}\n")
            if record["adduct"]:
                handle.write(f"ION={record['adduct']}\n")
            handle.write(f"COLLISION_ENERGY={record['collision_energy']:.0f}\n")
            for mz, inten in record["peaks"]:
                handle.write(f"{mz:.6f} {inten:.8g}\n")
            handle.write("END IONS\n\n")


def write_msp(records: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(f"Name: {spectrum_id(record)}\n")
            if record["smiles"]:
                handle.write(f"SMILES: {record['smiles']}\n")
            if record["adduct"]:
                handle.write(f"Precursor_type: {record['adduct']}\n")
            handle.write(f"Collision_energy: {record['collision_energy']:.0f}\n")
            handle.write(f"Num peaks: {len(record['peaks'])}\n")
            for mz, inten in record["peaks"]:
                handle.write(f"{mz:.6f}\t{inten:.8g}\n")
            handle.write("\n")


def main() -> None:
    args = parse_args()
    h5_path = Path(args.input)
    if not h5_path.exists():
        raise FileNotFoundError(f"Input HDF5 not found: {h5_path}")

    out_dir = Path(args.out_dir) if args.out_dir else h5_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.prefix or h5_path.stem
    formats = selected_formats(args.formats)

    records = list(iter_spectra(h5_path, args.min_intensity, args.sort_by_mz))
    if not records:
        raise ValueError(f"No spectra found in {h5_path}")

    if "csv" in formats:
        write_csv(records, out_dir / f"{prefix}.csv")
    if "mgf" in formats:
        write_mgf(records, out_dir / f"{prefix}.mgf")
    if "msp" in formats:
        write_msp(records, out_dir / f"{prefix}.msp")

    peak_count = sum(len(record["peaks"]) for record in records)
    print(f"Exported {len(records)} spectra and {peak_count} peaks to {out_dir}")


if __name__ == "__main__":
    main()
