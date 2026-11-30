"""Read measurement fields only. Prompts and structure labels never reach providers."""
import csv
import io
import json
import math
import re
from pathlib import Path


def positive(value, name, *, zero=False):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be numeric, not boolean")
    number = float(value)
    if not math.isfinite(number) or (number < 0 if zero else number <= 0):
        raise ValueError(f"{name} must be finite and {'nonnegative' if zero else 'positive'}")
    return number


def adduct_name(value):
    text = str(value or "").replace(" ", "").replace("−", "-")
    # Conventional database spellings, normalized from the adduct itself,
    # never inferred from precursor mass, CHARGE or the candidate structure.
    aliases = {"M+H": "[M+H]+", "M-H": "[M-H]-", "M+Na": "[M+Na]+",
               "M+K": "[M+K]+", "M+NH4": "[M+NH4]+", "M+Cl": "[M+Cl]-"}
    text = aliases.get(text, text)
    if re.fullmatch(r"M(?:[+-][A-Za-z0-9]+)*[+-]", text):
        text = "[" + text[:-1] + "]" + text[-1]
    if not re.fullmatch(r"\[M(?:[+-][A-Za-z0-9]+)*\][+-]", text):
        raise ValueError("Provide an explicit singly charged monomer adduct, e.g. [M+H]+ or [M-H]-")
    return text


def peaks_from(value, *, max_count=2000):
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= max_count:
        raise ValueError(f"A spectrum requires 1–{max_count} peaks")
    merged = {}
    for row in value:
        mz, intensity = (row["mz"], row["intensity"]) if isinstance(row, dict) else row
        mz = positive(mz, "peak m/z")
        intensity = positive(intensity, "peak intensity", zero=True)
        merged[mz] = merged.get(mz, 0) + intensity
        if not math.isfinite(merged[mz]):
            raise ValueError("Merged intensity overflow")
    if not any(merged.values()):
        raise ValueError("At least one peak must have positive intensity")
    return [[mz, intensity] for mz, intensity in sorted(merged.items())]


def measurement(row, *, ms_level=None, adduct=None, mass_convention=None):
    if not isinstance(row, dict):
        raise ValueError("Every spectrum must be a JSON object or CSV row")
    level = row.get("ms_level")
    if level is None or level == "":
        level = ms_level
    if isinstance(level, bool) or str(level) != "2":
        raise ValueError("MS2 must be explicit: ms_level=2 in input or --ms-level 2")
    convention = row.get("mass_convention") or mass_convention
    if convention != "ion_mz":
        raise ValueError("Confirm precursor is measured ion m/z with mass_convention=ion_mz or --mass-convention ion_mz")
    precursor = positive(row.get("precursor_mz"), "precursor_mz")
    ion = adduct_name(row.get("adduct") or adduct)
    polarity = "positive" if ion.endswith("+") else "negative"
    declared = row.get("polarity")
    if declared and declared.lower() not in (polarity, "+" if polarity == "positive" else "-"):
        raise ValueError("Polarity conflicts with the declared adduct")
    sid = str(row.get("spectrum_id") or "").strip()
    if not sid:
        raise ValueError("Missing spectrum_id")
    # Deliberate allowlist: smiles, inchikey, formula, raw prompt, etc. discarded.
    return dict(spectrum_id=sid, ms_level=2, precursor_mz=precursor, adduct=ion,
                polarity=polarity, mass_convention="ion_mz", peaks=peaks_from(row.get("peaks")),
                instrument=str(row.get("instrument") or ""),
                collision_energy=str(row.get("collision_energy") or ""))


def text_rows(text, fallback_id):
    """Parse MGF or >ms2peaks data without interpreting surrounding instructions."""
    if "BEGIN IONS" in text.upper():
        blocks = re.findall(r"BEGIN IONS\s*(.*?)END IONS", text, re.I | re.S)
        for index, block in enumerate(blocks, 1):
            meta, peaks = {}, []
            for line in block.splitlines():
                line = line.strip()
                if not line or line.startswith(("#", ";")):
                    continue
                if "=" in line:
                    key, val = line.split("=", 1)
                    meta[key.strip().lower()] = val.strip()
                else:
                    parts = line.split()
                    if len(parts) != 2:
                        raise ValueError("MGF peak rows must contain m/z and intensity")
                    peaks.append(parts)
            if meta.get("mslevel") == "1":
                continue
            pepmass = meta.get("pepmass", "").split()
            yield dict(spectrum_id=meta.get("spectrum_id") or f"{fallback_id}:{index}",
                       ms_level=meta.get("mslevel"), precursor_mz=pepmass[0] if pepmass else None,
                       adduct=meta.get("adduct") or meta.get("ionization"), mass_convention="ion_mz",
                       instrument=meta.get("instrument"), collision_energy=meta.get("collision_energy"), peaks=peaks)
    else:
        meta, peaks, in_peaks = {}, [], False
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.lower() == ">ms2peaks":
                if in_peaks:
                    raise ValueError("Multiple >ms2peaks blocks; use one spectrum per CSV row")
                in_peaks = True
            elif line.startswith(">"):
                if in_peaks:
                    raise ValueError("Unexpected metadata after peak block")
                key, _, val = line[1:].partition(" ")
                meta[key.lower()] = val.strip()
            elif in_peaks:
                parts = line.split()
                if len(parts) != 2:
                    raise ValueError("Peak rows must contain m/z and intensity")
                peaks.append(parts)
        yield dict(spectrum_id=meta.get("compound") or fallback_id, precursor_mz=meta.get("parentmass"),
                   adduct=meta.get("ionization"), mass_convention=meta.get("mass_convention"),
                   ms_level=meta.get("mslevel") or meta.get("ms_level"), peaks=peaks,
                   instrument=meta.get("instrument"), collision_energy=meta.get("collision_energy"))


def read_csv_rows(path):
    raw = Path(path).read_bytes()
    encodings = ("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
        except UnicodeError:
            continue
        csv.field_size_limit(16 * 1024 * 1024)
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ValueError("CSV has no column headers")
        return list(reader)
    raise ValueError("Cannot decode CSV as UTF-8, GB18030 or UTF-16")


def load_measurements(path, *, limit=None, **overrides):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        raw_rows = read_csv_rows(path)
        rows = []
        for index, row in enumerate(raw_rows, 1):
            sid = row.get("spectrum_id") or row.get("ID") or row.get("id") or f"sample-{index}"
            if row.get("input") or row.get("prompt"):
                parsed = list(text_rows(row.get("input") or row["prompt"], sid))
                for item in parsed:
                    for key in ("ms_level", "adduct", "mass_convention"):
                        item[key] = item.get(key) or row.get(key)
                rows.extend(parsed)
            else:
                rows.append({**row, "spectrum_id": sid})
    elif path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, (dict, list)):
            raise ValueError("JSON input must be a spectrum object or array")
        rows = data if isinstance(data, list) else data.get("spectra", [data])
        if not isinstance(rows, list):
            raise ValueError("spectra must be a JSON array")
    else:
        rows = list(text_rows(path.read_text(encoding="utf-8-sig"), path.stem))
    if not rows:
        raise ValueError("No spectra found")
    rows = rows[:limit] if limit is not None else rows
    result, seen = [], set()
    for row in rows:
        item = measurement(row, **overrides)
        if item["spectrum_id"] in seen:
            raise ValueError("Duplicate spectrum_id: " + item["spectrum_id"])
        seen.add(item["spectrum_id"])
        result.append(item)
    return result
