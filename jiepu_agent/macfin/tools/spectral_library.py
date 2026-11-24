"""Shared, read-only local spectral-library interface for both agent runners.

Textbook figures and vector-memory hits are not experimental spectrum matches.
Only explicitly identified precursor/adduct/intensity records can be scored.
"""
import hashlib
import json
import math
import os
import re
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 50 * 1024 * 1024
MAX_RECORDS = 100000


def library_sources(config_path=""):
    """Snapshot bounded sources, including hashes, for cache and resume checks."""
    config_path = config_path or os.getenv("WORKFLOW_LIBRARY_CONFIG", "")
    if config_path:
        config = Path(config_path).resolve()
        data = json.loads(config.read_text(encoding="utf-8-sig"))
        if not isinstance(data.get("sources"), list) or len(data["sources"]) > 50:
            raise ValueError("library config requires sources list, maximum 50 files")
        sources = [dict(s) for s in data["sources"]]
        base = config.parent
    else:
        files = sorted(islice((p for p in (ROOT / "data").rglob("*") if p.is_file()),51)) if (ROOT / "data").is_dir() else []
        if len(files) > 50:
            raise ValueError("data contains more than 50 files; configure explicit WORKFLOW_LIBRARY_CONFIG")
        sources = [dict(name=p.stem, path=str(p), kind="spectral_library", format=p.suffix.lstrip(".")) for p in files]
        if not sources:
            sources = [dict(name=n, path=str(ROOT / "data" / n), format="auto", kind="spectral_library")
                       for n in ("NIST", "MassSpecGym", "MoNA")]
        sources.append(dict(name="extract_pipeline", path=str(ROOT / "result/extract_pipeline/knowledge_database.json"),
                            kind="text_knowledge", format="json"))
        base = ROOT
    result,seen = [],set()
    for source in sources:
        path = Path(source["path"])
        path = (base / path).resolve() if not path.is_absolute() else path.resolve()
        if str(path) in seen:raise ValueError("duplicate library source path: "+str(path))
        seen.add(str(path))
        row = dict(name=str(source.get("name") or path.stem), path=str(path),
                   kind=source.get("kind", "spectral_library"), format=source.get("format", path.suffix.lstrip(".")).lower())
        if row["kind"] not in ("spectral_library", "text_knowledge"):
            raise ValueError("unknown library source kind")
        try:
            row["size_bytes"] = path.stat().st_size if path.is_file() else None
            row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and path.stat().st_size <= MAX_BYTES else None
        except OSError:
            row.update(size_bytes=None, sha256=None)
        result.append(row)
    return result


def _number(value):
    if isinstance(value, bool):
        raise ValueError("boolean is not a mass/intensity")
    value = float(str(value).split()[0])
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def _peaks(value):
    if isinstance(value, str):
        rows = re.findall(r"([0-9.]+)\s*:\s*([0-9.eE+\-]+)", value)
    else:
        rows = [(r.get("mz"), r.get("intensity")) if isinstance(r, dict) else r for r in value]
    pairs = [(_number(m), _number(i)) for m, i in rows]
    if len(pairs) > 2000:
        raise ValueError("spectrum exceeds 2000 peak limit; provide a documented bounded export")
    if not pairs or any(m <= 0 or i < 0 for m, i in pairs) or not any(i > 0 for _, i in pairs):
        raise ValueError("spectrum requires positive m/z and nonnegative intensities")
    merged = {}
    for m, i in pairs:
        merged[m] = merged.get(m, 0) + i
    return sorted(merged.items())


def _record(meta, peaks, index):
    meta = {str(k).lower().replace(" ", "_"): v for k, v in meta.items()}
    mz = meta.get("precursor_mz", meta.get("precursor_m/z", meta.get("precursormz", meta.get("pepmass"))))
    adduct = meta.get("adduct", meta.get("precursor_type", meta.get("precursortype", meta.get("ion_type"))))
    if mz is None or adduct not in ("[M+H]+", "[M-H]-", "[M+Na]+", "[M+K]+", "[M+NH4]+"):
        raise ValueError("missing/unsupported explicit precursor m/z or adduct")
    mz = _number(mz)
    if mz <= 0:
        raise ValueError("precursor must be positive")
    if meta.get("num_peaks") is not None and int(meta["num_peaks"]) != len(peaks):
        raise ValueError("Num Peaks differs from parsed peak count; unsupported or incomplete MSP record")
    return dict(record_id=str(meta.get("id", meta.get("spectrum_id", index))), name=str(meta.get("name", meta.get("title", "unnamed"))),
                precursor_mz=mz, adduct=adduct, peaks=_peaks(peaks), formula=meta.get("formula", meta.get("molecular_formula")),
                inchikey=meta.get("inchikey"), cas=meta.get("cas"), smiles=meta.get("smiles"))


def _records(path, fmt):
    text = path.read_text(encoding="utf-8-sig")
    if fmt in ("json", "mona_json"):
        data = json.loads(text)
        if isinstance(data, dict) and "figures" in data:
            raise ValueError("textbook figure database is not a spectral library")
        rows = data if isinstance(data, list) else data.get("spectra", [])
        if not isinstance(rows, list) or not rows:
            raise ValueError("JSON requires spectra list or MoNA export records")
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                yield i, None, "record is not an object"
                continue
            meta = dict(row)
            for item in row.get("metaData", []):
                meta[item["name"]] = item.get("value")
            compounds = row.get("compound") or []
            if compounds:
                compound = compounds[0]
                for item in compound.get("metaData", []):
                    meta[item["name"]] = item.get("value")
                names = compound.get("names") or []
                if names: meta["name"] = names[0].get("name", "unnamed")
            yield i, (meta, row.get("peaks", row.get("spectrum", []))), None
    elif fmt in ("msp", "mgf"):
        meta, peaks = {}, []
        index = 0
        for line in text.splitlines() + ["END IONS" if fmt == "mgf" else ""]:
            line = line.strip()
            if fmt == "msp" and line.lower().startswith("name:") and meta and peaks:
                yield index, (meta, peaks), None
                index += 1
                meta, peaks = {}, []
            boundary = line.upper() == "END IONS" if fmt == "mgf" else not line
            if boundary:
                if meta or peaks:
                    yield index, (meta, peaks), None
                    index += 1
                meta, peaks = {}, []
            elif line.upper() == "BEGIN IONS" or line.startswith(("#", ";")):
                continue
            elif re.match(r"^[0-9]", line):
                values = line.split()
                if len(values) >= 2: peaks.append(values[:2])
            elif ("=" if fmt == "mgf" else ":") in line:
                key, value = line.split("=" if fmt == "mgf" else ":", 1)
                meta[key.strip()] = value.strip()
    else:
        raise ValueError("unsupported format; supported: msp, mgf, json, mona_json")


def _similarity(query, reference, ppm):
    # Deterministic one-to-one peak matching; sqrt-intensity cosine, no learned score.
    edges = sorted((abs(a-b), i, j) for i, (a, qa) in enumerate(query) for j, (b, rb) in enumerate(reference)
                   if qa > 0 and rb > 0 and abs(a-b) / b * 1e6 <= ppm)
    left, right, dot = set(), set(), 0.0
    for _, i, j in edges:
        if i not in left and j not in right:
            left.add(i); right.add(j)
            dot += math.sqrt(query[i][1] * reference[j][1])
    denominator = math.sqrt(sum(i for _, i in query) * sum(i for _, i in reference))
    return min(1.0, dot / denominator) if denominator else 0.0, len(left), sum(query[i][1] for i in left) / sum(i for _, i in query)


def search_library(precursor_mz, adduct, peaks, sources, formulas=(), precursor_ppm=5.0, fragment_ppm=5.0, min_matches=3, top_k=10):
    precursor_mz = _number(precursor_mz)
    query = _peaks(peaks)
    matches, checks = [], []
    for source in sources:
        row = dict(source, status="unavailable", inspected_records=0, valid_records=0, rejected_records=0,
                   precursor_candidates=0, truncated=False, reason="file missing or not a regular file")
        path = Path(source["path"])
        if path.is_file():
            if source["kind"] == "text_knowledge":
                row.update(status="not_spectral", reason="教材/文本知识来源；不能生成谱库匹配分数")
            elif source.get("size_bytes", MAX_BYTES+1) > MAX_BYTES:
                row.update(status="unsupported", reason="file exceeds 50 MiB; use a bounded export")
            else:
                try:
                    raw = path.read_bytes()
                    if hashlib.sha256(raw).hexdigest() != source.get("sha256"):
                        raise ValueError("source changed after snapshot; start a new run")
                    row.update(status="available", reason="completed within declared format and adduct scope")
                    for index, record, error in _records(path, source["format"]):
                        if index >= MAX_RECORDS:
                            row.update(truncated=True, reason="record budget reached; no_match cannot exclude unsearched records")
                            break
                        row["inspected_records"] += 1
                        try:
                            if error: raise ValueError(error)
                            ref = _record(*record, index)
                        except (TypeError, ValueError, KeyError) as exc:
                            row["rejected_records"] += 1
                            row["reason"] = "some records lack supported precursor/adduct/intensity metadata: " + str(exc)[:200]
                            continue
                        row["valid_records"] += 1
                        delta = abs(precursor_mz-ref["precursor_mz"]) / ref["precursor_mz"] * 1e6
                        if ref["adduct"] != adduct or delta > precursor_ppm: continue
                        row["precursor_candidates"] += 1
                        if row["precursor_candidates"] > 2000:
                            row.update(truncated=True,reason="precursor candidate scoring budget reached")
                            break
                        score, count, coverage = _similarity(query, ref["peaks"], fragment_ppm)
                        if count < min_matches or score <= 0: continue
                        matches.append(dict(source=source["name"], source_path=str(path), source_sha256=source["sha256"],
                            **{k:v for k,v in ref.items() if k != "peaks"}, precursor_ppm_abs=delta,
                            matched_peak_count=count, query_intensity_coverage=coverage, score=score,
                            formula_consistency="unknown" if not ref["formula"] or not formulas else "match" if ref["formula"] in formulas else "conflict"))
                        matches = sorted(matches, key=lambda m:(-m["score"],-m["matched_peak_count"],m["source"],m["record_id"]))[:top_k]
                except (OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
                    row.update(status="error", reason=str(exc)[:300])
                    matches = [m for m in matches if m["source_path"] != str(path)]
                if row["status"] == "available" and not row["valid_records"]:
                    row["reason"] = "没有具备前体、显式加合物和有效强度的可检索谱记录；"+row["reason"]
        checks.append(row)
    available = [s for s in checks if s["status"] == "available" and s["valid_records"]]
    incomplete = any(s["truncated"] or s["rejected_records"] or s["status"] in ("error", "unsupported", "unavailable") for s in checks)
    status = "matched" if matches else "partial" if available and incomplete else "no_match" if available else "error" if any(s["status"] == "error" for s in checks) else "unavailable"
    return dict(status=status, sources=checks, matches=matches, incomplete=incomplete,
                parameters=dict(precursor_ppm=precursor_ppm, fragment_ppm=fragment_ppm, min_matched_peaks=min_matches, top_k=top_k,
                                score_algorithm="sqrt_intensity_cosine_one_to_one_v1"),
                limitations=["分数是谱图相似度，不是结构正确率；命中仍需核对异构体、仪器和碰撞能。",
                             "仅检索所列本地文件与显式加合物；未进行在线访问、embedding或历史经验检索。"])


def search_spectral_library(precursor_mz: float, adduct: str, peaks_json: str, formula_candidates_json: str = "[]", config_path: str = "") -> str:
    """检索本地MSP/MGF/MoNA/规范JSON谱库；返回真实相似度、匹配峰数、来源及不可用记录。"""
    result = search_library(precursor_mz, adduct, json.loads(peaks_json), library_sources(config_path), json.loads(formula_candidates_json))
    return json.dumps(result, ensure_ascii=False)
