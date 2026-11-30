"""Opt-in GNPS fastMASST direct search. No analog identification or pooled scores."""
import json
import time
from urllib.parse import quote

from .inputs import adduct_name
from .mona import number

BASE = "https://api.fasst.gnps2.org"
DETAILS = "https://external.gnps2.org/gnpsspectrum"


def search(query, cfg, http):
    if not cfg.get("allow_spectrum_upload"):
        return dict(source="gnps", status="disabled", incomplete=True, hits=[], issues=[
            "GNPS sends the MS2 peak list to UCSD; enable with --allow-spectrum-upload"],
            algorithm="gnps_fastmasst_server_cosine", data_transmitted="none")
    hits, issues = [], []
    incomplete, fetched, raw_count, eligible_count = False, 0, 0, 0
    try:
        payload = dict(library=cfg["gnps_library"], usi=None,
                       query_spectrum=json.dumps(dict(precursor_mz=query["precursor_mz"], precursor_charge=1,
                                                                  peaks=query["peaks"])),
                       analog="No", pm_tolerance=query["precursor_mz"] * cfg["precursor_ppm"] * 1e-6,
                       fragment_tolerance=cfg["fragment_da"], cosine_threshold=cfg["min_cosine"], cache="Yes")
        task = http.request("POST", BASE + "/search", payload=payload, cache=False)
        task_id = task.get("id") if isinstance(task, dict) else None
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("GNPS returned no task id")
        task_id = quote(task_id, safe="")
        while True:
            time.sleep(min(2, http.remaining()))
            status = http.request("GET", f"{BASE}/search/status/{task_id}", cache=False)
            state = status.get("status") if isinstance(status, dict) else None
            if state == "COMPLETED":
                break
            if state not in ("PENDING", "STARTED", "RETRY", "RUNNING"):
                raise ValueError(f"GNPS task status: {status}")
        response = http.request("GET", f"{BASE}/search/result/{task_id}", cache=False)
        rows = response.get("results") if isinstance(response, dict) else None
        if not isinstance(rows, list):
            raise ValueError("GNPS result has no results list")
        raw_count = len(rows)
        eligible_rows = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed GNPS result row")
            score, matched = number(row.get("Cosine")), number(row.get("Matching Peaks"))
            if score is None or matched is None or not 0 <= score <= 1 or matched < 0 or not matched.is_integer():
                raise ValueError("Invalid GNPS similarity or match count")
            if score >= cfg["min_cosine"] and matched >= cfg["min_matches"]:
                eligible_rows.append(row)
        eligible_rows.sort(key=lambda r: (-float(r["Cosine"]), -int(float(r["Matching Peaks"]))))
        eligible_count = len(eligible_rows)
        if len(eligible_rows) > cfg["max_records"]:
            incomplete = True
            issues.append("GNPS annotation budget reached")
        for row in eligible_rows[:cfg["max_records"]]:
            accession = str(row.get("GNPSLibraryAccession") or "")
            try:
                if not accession:
                    raise ValueError("GNPS row has no library accession")
                detail = http.request("GET", DETAILS, params=dict(SpectrumID=accession))
                annotations = detail.get("annotations") if isinstance(detail, dict) else None
                if not isinstance(annotations, list) or not annotations:
                    raise ValueError("GNPS spectrum has no annotation")
                # ISO-like timestamps sort chronologically. Conflicting latest
                # annotations are not silently converted to a definitive hit.
                annotations = sorted(annotations, key=lambda a: str(a.get("create_time") or ""), reverse=True)
                annotation = annotations[0]
                latest = [a for a in annotations if a.get("create_time") == annotation.get("create_time")]
                conflict = len({(a.get("Smiles"), a.get("INCHI"), a.get("Adduct")) for a in latest}) > 1
                ion = adduct_name(annotation.get("Adduct") or row.get("Adduct"))
                precursor = number(annotation.get("Precursor_MZ"))
                if ion != query["adduct"]:
                    continue
                if precursor is None or precursor <= 0:
                    raise ValueError("Missing GNPS reference precursor m/z")
                error = (query["precursor_mz"] - precursor) / precursor * 1e6
                if abs(error) > cfg["precursor_ppm"]:
                    continue
                mode = str(annotation.get("Ion_Mode") or "").lower()
                wrong_mode = mode in ("positive", "negative") and mode != query["polarity"]
                if wrong_mode:
                    continue
                peaks = (detail.get("spectruminfo") or {}).get("peaks_json")
                limitations = ["coverage_and_peak_pairs_not_reported_by_server"]
                if conflict:
                    limitations.append("conflicting_latest_annotations")
                hits.append(dict(source="gnps", record_id=accession,
                                 source_url=DETAILS + "?SpectrumID=" + quote(accession, safe=""),
                                 name=annotation.get("Compound_Name") or row.get("CompoundName") or "",
                                 smiles=annotation.get("Smiles") or None, inchi=annotation.get("INCHI") or None,
                                 inchikey=annotation.get("InChIKey") or None,
                                 formula=annotation.get("MolecularFormula") or annotation.get("Formula"),
                                 adduct=ion, polarity=query["polarity"], precursor_mz=precursor,
                                 precursor_error_ppm=error, instrument=annotation.get("Instrument"),
                                 collision_energy=annotation.get("Collision_Energy"), in_silico=None, is_mixture=None,
                                 score=float(row["Cosine"]), matched_peak_count=int(float(row["Matching Peaks"])),
                                 algorithm="gnps_fastmasst_server_cosine", query_intensity_coverage=None,
                                 matched_pairs=None, reference_peaks_json=peaks,
                                 direct_match_eligible=not conflict, limitations=limitations))
                fetched += 1
            except Exception as exc:
                incomplete = True
                if len(issues) < 20:
                    issues.append(f"{accession}: {type(exc).__name__}: {exc}")
        status = "partial" if incomplete else "completed"
    except Exception as exc:
        status, incomplete = "partial" if hits else "error", True
        issues.append(f"{type(exc).__name__}: {exc}")
    return dict(source="gnps", status=status, incomplete=incomplete, hits=hits,
                algorithm="gnps_fastmasst_server_cosine", statistics=dict(server_returned_matches=raw_count,
                    passing_score_and_peak_count=eligible_count, annotated_hits=fetched), issues=issues,
                data_transmitted="precursor m/z and preprocessed MS2 peak list uploaded to UCSD GNPS2",
                limitations=["GNPS uses an absolute fragment tolerance; its score is not pooled with MoNA scores"])
