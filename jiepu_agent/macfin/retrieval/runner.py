"""Measurement-only batch runner. It never reads ground-truth structure labels."""
import importlib.metadata
import time
from datetime import datetime, timezone
from pathlib import Path

from . import VERSION, gnps, mona
from .matching import preprocess
from .transport import OnlineHTTP, digest, write_json

DEFAULTS = dict(precursor_ppm=10.0, fragment_ppm=10.0, fragment_da=0.002,
                min_cosine=0.7, min_matches=3, relative_cutoff=0.01, precursor_exclusion_da=0.01,
                max_peaks=500, max_records=500, max_pages=20, top_k=10,
                request_timeout=30.0, source_budget=180.0, cache_ttl=86400,
                gnps_library="gnpslibrary", allow_spectrum_upload=False, resolve_smiles=True)


def configuration(**options):
    import math
    cfg = {**DEFAULTS, **options}
    for key in ("precursor_ppm", "fragment_da", "precursor_exclusion_da", "request_timeout", "source_budget", "cache_ttl"):
        if not math.isfinite(cfg[key]) or cfg[key] <= 0:
            raise ValueError(key + " must be finite and positive")
    if not math.isfinite(cfg["fragment_ppm"]) or cfg["fragment_ppm"] < 0:
        raise ValueError("fragment_ppm must be finite and nonnegative")
    for key in ("min_cosine", "relative_cutoff"):
        if not math.isfinite(cfg[key]) or not 0 <= cfg[key] <= 1:
            raise ValueError(key + " must be between 0 and 1")
    for key in ("min_matches", "max_peaks", "max_records", "max_pages", "top_k"):
        if isinstance(cfg[key], bool) or not isinstance(cfg[key], int) or cfg[key] < 1:
            raise ValueError(key + " must be a positive integer")
    if cfg["max_peaks"] > 1000 or cfg["max_records"] > 10000 or cfg["max_pages"] > 1000:
        raise ValueError("Work budget exceeds supported limits (1000 peaks, 10000 records, 1000 pages)")
    return cfg


def ranked_candidates(hits, top_k):
    """Group canonical structures when RDKit is available; retain all references."""
    try:
        from rdkit import Chem, rdBase
    except ImportError:
        Chem = rdBase = None
    candidates, by_key = [], {}
    for hit in hits:
        if not hit["direct_match_eligible"]:
            continue
        canonical = None
        if Chem is not None and (hit.get("smiles") or hit.get("inchi")):
            with rdBase.BlockLogs():
                mol = Chem.MolFromSmiles(hit["smiles"]) if hit.get("smiles") else Chem.MolFromInchi(hit["inchi"])
            if mol is None:
                hit["direct_match_eligible"] = False
                hit.setdefault("limitations", []).append("invalid_structure_annotation")
                continue
            for atom in mol.GetAtoms():
                atom.SetAtomMapNum(0)
            canonical = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
            if not hit.get("smiles"):
                hit["smiles"] = canonical
        key = ("inchikey", hit["inchikey"]) if hit.get("inchikey") else (
            ("canonical_smiles" if canonical else "smiles", canonical or hit["smiles"]) if hit.get("smiles") else
            ("inchi", hit["inchi"]) if hit.get("inchi") else ("record", hit["record_id"]))
        if key in by_key:
            by_key[key]["reference_record_ids"].append(hit["record_id"])
            continue
        candidate = {k: hit.get(k) for k in ("name", "smiles", "inchi", "inchikey", "formula", "score", "algorithm",
                                              "matched_peak_count", "query_intensity_coverage", "precursor_error_ppm",
                                              "source", "source_url", "record_id")}
        candidate.update(rank=len(candidates) + 1, identity_basis=key[0], canonical_smiles=canonical,
                         reference_record_ids=[hit["record_id"]])
        by_key[key] = candidate
        candidates.append(candidate)
    # No structure identifier => a spectrum hint cannot occupy a compound rank.
    named = [c for c in candidates if c["identity_basis"] != "record"]
    for rank, candidate in enumerate(named[:top_k], 1):
        candidate["rank"] = rank
    return named[:top_k]


def run_one(measurement, cfg, sources, directory, *, client=None, cache_dir=None):
    directory = Path(directory)
    started = time.monotonic()
    clean, prep = preprocess(measurement["peaks"], measurement["precursor_mz"],
                             relative_cutoff=cfg["relative_cutoff"],
                             precursor_exclusion_da=cfg["precursor_exclusion_da"], max_peaks=cfg["max_peaks"])
    query = {**measurement, "peaks": clean}
    query_hash = digest({k: query[k] for k in ("ms_level", "precursor_mz", "adduct", "polarity", "peaks")})
    write_json(directory / "measurement.json", measurement)
    write_json(directory / "query.json", dict(measurement=query, preprocessing=prep, query_hash=query_hash))
    result = dict(schema_version=VERSION, spectrum_id=measurement["spectrum_id"], query_hash=query_hash,
                  queried_at_utc=datetime.now(timezone.utc).isoformat(), configuration=cfg,
                  preprocessing=prep, source_results=[],
                  assumptions=["Default mass tolerances and candidate thresholds are configurable assumptions, not instrument calibration or identification confidence"],
                  limitations=["No model API calls, formula prediction or in-silico fragmentation in this module",
                               "Candidate scores are not correctness probabilities; sources are ranked separately",
                               "Grouping uses canonical isomeric SMILES if RDKit is installed, otherwise exact explicit identifiers",
                               "No stereochemistry confirmation from MS/MS alone"])
    if len(clean) < cfg["min_matches"]:
        result.update(status="invalid_query", incomplete=True, error="Too few fragment peaks remain for min_matches")
    else:
        for source in sources:
            if source not in ("mona", "gnps"):
                raise ValueError("Unknown source: " + source)
            http = OnlineHTTP(directory / "raw" / source, timeout=cfg["request_timeout"], budget=cfg["source_budget"],
                              client=client, cache_dir=cache_dir, cache_ttl=cfg["cache_ttl"])
            try:
                data = (mona if source == "mona" else gnps).search(query, cfg, http)
                if cfg["resolve_smiles"]:
                    from .structures import resolve_smiles
                    resolve_smiles(data, http, limit=cfg["top_k"])
            finally:
                http.close()
            data["candidates"] = ranked_candidates(data["hits"], cfg["top_k"])
            data["request_count"] = len(http.events)
            data["cache_hit_count"] = sum(e["cached"] for e in http.events)
            result["source_results"].append(data)
            write_json(directory / (source + ".json"), data)
        completed = [s for s in result["source_results"] if s["status"] == "completed"]
        incomplete = any(s["incomplete"] for s in result["source_results"])
        matched = any(s["candidates"] for s in result["source_results"])
        usable_partial = completed or any(s["status"] == "partial" for s in result["source_results"])
        result.update(status="matched" if matched else "no_match" if len(completed) == len(sources) else "partial" if usable_partial else "error",
                      incomplete=incomplete)
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    write_json(directory / "result.json", result)
    return result


def run_batch(measurements, cfg, sources, output_dir, *, client=None, cache_dir=None, progress=None):
    output_dir = Path(output_dir)
    if (output_dir / "manifest.json").exists() or (output_dir / "results.json").exists():
        raise ValueError("Output already contains a run; choose a new output directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    # MoNA queries depend only on the mass window. Reuse those reference
    # responses within a batch, but rescore every sample's own fragment peaks.
    effective_cache = Path(cache_dir) if cache_dir else output_dir / "http_cache"
    versions = {}
    for name in ("httpx", "scipy", "numpy"):
        versions[name] = importlib.metadata.version(name)
    try:
        versions["rdkit"] = importlib.metadata.version("rdkit")
    except importlib.metadata.PackageNotFoundError:
        versions["rdkit"] = None
    manifest = dict(schema_version=VERSION, created_at_utc=datetime.now(timezone.utc).isoformat(),
                    sources=list(sources), configuration=cfg, versions=versions,
                    spectrum_ids=[m["spectrum_id"] for m in measurements],
                    implementation_hash=digest({p.name: p.read_text(encoding="utf-8") for p in sorted(Path(__file__).parent.glob("*.py"))}),
                    http_cache_directory=str(effective_cache.resolve()),
                    label_policy="Only measurement fields parsed; labels evaluated by a separate offline command")
    write_json(output_dir / "manifest.json", manifest)
    results = []
    for index, measurement in enumerate(measurements, 1):
        # IDs are data, never user-controlled paths.
        folder = f"{index:04d}-{digest(measurement['spectrum_id'])[:12]}"
        if progress:
            progress(f"[{index}/{len(measurements)}] {measurement['spectrum_id']}")
        result = run_one(measurement, cfg, sources, output_dir / folder, client=client, cache_dir=effective_cache)
        result["artifact_directory"] = folder
        results.append(result)
        write_json(output_dir / "results.json", dict(schema_version=VERSION, results=results))
        from .report import write_report
        write_report(output_dir, results)
        if progress:
            progress(f"  {result['status']}, incomplete={result['incomplete']}, {result['elapsed_seconds']}s")
    return results
