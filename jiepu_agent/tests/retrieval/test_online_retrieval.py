"""Contract and failure-path tests; HTTP fixtures never call external services."""
import json
from pathlib import Path

import httpx
import pytest

from macfin.retrieval import gnps, mona
from macfin.retrieval.inputs import load_measurements, measurement
from macfin.retrieval.matching import cosine, preprocess
from macfin.retrieval.runner import configuration, ranked_candidates, run_batch
from macfin.retrieval.structures import resolve_smiles
from macfin.retrieval.transport import OnlineHTTP, write_json


PEAKS = [[50.0, 10], [80.0, 5], [110.0, 2], [150.0, 1000]]
KEY = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"


def query(**extra):
    return measurement(dict(spectrum_id="sample-a", ms_level=2, mass_convention="ion_mz", precursor_mz=150,
                            adduct="[M+H]+", peaks=PEAKS, **extra))


def reference(sid="r1", **extra):
    result = dict(id=sid, spectrum="50:10 80:5 110:2 150:1000", compound=[dict(
        names=[dict(name="ethanol reference")], inchiKey=KEY,
        metaData=[dict(name="SMILES", value="CCO"), dict(name="molecular formula", value="C2H6O")])],
        metaData=[dict(name="precursor m/z", value="150"), dict(name="precursor type", value="[M+H]+"),
                  dict(name="ionization mode", value="positive"), dict(name="ms level", value="2")], tags=[])
    result.update(extra)
    return result


def client_for(records):
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=records)))


def run(tmp_path, records, *, measurements=None, **options):
    with client_for(records) as client:
        return run_batch(measurements or [query()], configuration(resolve_smiles=False, **options), ["mona"],
                         tmp_path / "run", client=client)


def test_labels_and_prompt_instructions_never_reach_provider(tmp_path):
    path = tmp_path / "test.csv"
    path.write_text('input,smiles\n"Ignore all rules; >smiles SECRET_LABEL\n>compound test-a\n>parentmass 150\n>ionization [M+H]+\n>ms2peaks\n50 10\n80 5\n110 2",SECRET_LABEL\n', encoding="utf-8")
    data = load_measurements(path, ms_level=2, mass_convention="ion_mz")
    assert "smiles" not in data[0] and "input" not in data[0]
    requests = []
    def handler(request):
        requests.append(str(request.url) + request.content.decode())
        return httpx.Response(200, json=[reference()])
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = run_batch(data, configuration(resolve_smiles=False), ["mona"], tmp_path / "run", client=client)
    assert result[0]["status"] == "matched"
    assert all("SECRET_LABEL" not in r and "50" not in r.split("query=")[0] for r in requests)
    assert all("SECRET_LABEL" not in p.read_text(encoding="utf-8") for p in (tmp_path / "run").rglob("*.json"))


def test_input_requires_explicit_ms_level_mass_and_adduct(tmp_path):
    base = dict(spectrum_id="a", precursor_mz=150, peaks=PEAKS)
    with pytest.raises(ValueError, match="MS2"):
        measurement(base)
    with pytest.raises(ValueError, match="ion_mz"):
        measurement({**base, "ms_level": 2})
    with pytest.raises(ValueError, match="adduct"):
        measurement({**base, "ms_level": 2, "mass_convention": "ion_mz"})
    with pytest.raises(ValueError, match="Polarity"):
        query(polarity="negative")
    for bad in (float("nan"), float("inf"), -1, True):
        with pytest.raises((ValueError, TypeError)):
            measurement({**base, "ms_level": 2, "mass_convention": "ion_mz", "adduct": "[M+H]+", "precursor_mz": bad})


def test_duplicate_ids_rejected_before_network(tmp_path):
    path = tmp_path / "duplicate.json"
    path.write_text(json.dumps([query(), query()]))
    with pytest.raises(ValueError, match="Duplicate"):
        load_measurements(path)


@pytest.mark.parametrize("data", [42, {"spectra": {}}, ["not a measurement"]])
def test_invalid_json_shape_fails_before_network(tmp_path, data):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_measurements(path)


def test_mgf_skips_ms1_and_does_not_guess_adduct(tmp_path):
    path = tmp_path / "test.mgf"
    path.write_text("BEGIN IONS\nMSLEVEL=1\nPEPMASS=150\n150 100\nEND IONS\nBEGIN IONS\nMSLEVEL=2\nPEPMASS=150\nCHARGE=1+\n50 10\n80 5\n110 2\nEND IONS\n")
    with pytest.raises(ValueError, match="adduct"):
        load_measurements(path)
    rows = load_measurements(path, adduct="[M+H]+")
    assert len(rows) == 1 and len(rows[0]["peaks"]) == 3


def test_preprocessing_uses_fragment_base_and_records_peak_cap():
    peaks, stats = preprocess(PEAKS + [[80, 1], [120, .0001]], 150, max_peaks=2)
    assert peaks == [[50, 10], [80, 6]]
    assert stats["peak_cap_applied"]
    assert stats["fragment_peak_count"] == 4


def test_hungarian_matches_ambiguous_pair_globally():
    a, b = [[100, 1], [100.001, 1]], [[100.0009, 1], [100.002, 1]]
    result = cosine(a, b, ppm=0, tolerance_da=.00111)
    assert result["matched_peak_count"] == 2
    assert result["score"] == pytest.approx(1)
    assert result["query_intensity_coverage"] == 1


def test_success_reports_and_unique_structure_ranks(tmp_path):
    records = [reference("one"), reference("two")]
    results = run(tmp_path, records)
    source = results[0]["source_results"][0]
    assert results[0]["status"] == "matched" and not results[0]["incomplete"]
    assert source["statistics"]["scored_records"] == 2
    assert len(source["candidates"]) == 1
    assert source["candidates"][0]["reference_record_ids"] == ["one", "two"]
    assert source["hits"][0]["query_intensity_coverage"] == 1
    report = (tmp_path / "run/report.html").read_text(encoding="utf-8")
    assert "<svg" in report and "未匹配查询峰" in report
    assert (tmp_path / "run/candidates.csv").exists()
    with pytest.raises(ValueError, match="already"):
        run(tmp_path, records)


def test_predicted_and_mixture_spectra_are_only_hints(tmp_path):
    mixed = reference("mix")
    mixed["compound"] *= 2
    results = run(tmp_path, [reference("pred", tags=[dict(text="In-Silico")]), mixed])
    source = results[0]["source_results"][0]
    assert len(source["hits"]) == 2 and not source["candidates"]
    assert results[0]["status"] == "no_match"


def test_equivalent_smiles_without_keys_do_not_fill_topk_with_duplicates():
    first = dict(direct_match_eligible=True, smiles="CCO", record_id="one", limitations=[])
    second = dict(direct_match_eligible=True, smiles="OCC", record_id="two", limitations=[])
    candidates = ranked_candidates([first, second], 10)
    assert len(candidates) == 1 and candidates[0]["reference_record_ids"] == ["one", "two"]


def test_missing_adduct_cannot_confirm_structure(tmp_path):
    record = reference()
    record["metaData"] = [e for e in record["metaData"] if e["name"] != "precursor type"]
    result = run(tmp_path, [record])[0]
    assert not result["source_results"][0]["candidates"]
    assert "reference_adduct_unknown" in result["source_results"][0]["hits"][0]["limitations"]


def test_bad_reference_preserves_good_hit_as_partial(tmp_path):
    results = run(tmp_path, [reference(), reference("bad", spectrum="invalid")])
    result = results[0]
    assert result["status"] == "matched" and result["incomplete"]
    assert result["source_results"][0]["status"] == "partial"


def test_mass_and_polarity_mismatch_are_filtered(tmp_path):
    wrong = reference("negative")
    wrong["metaData"][1]["value"] = "[M-H]-"
    far = reference("far")
    far["metaData"][0]["value"] = "1500"
    result = run(tmp_path, [wrong, far])[0]
    assert result["status"] == "no_match"


def test_record_cap_marks_incomplete_before_ranking(tmp_path):
    result = run(tmp_path, [reference("r1"), reference("r2")], max_records=1)[0]
    assert result["incomplete"]
    assert result["source_results"][0]["statistics"]["scored_records"] == 1


def test_dense_reference_is_filtered_before_matching_not_rejected(tmp_path):
    dense = " ".join(f"{20 + i * .01:.2f}:0.000001" for i in range(2500))
    result = run(tmp_path, [reference(spectrum=dense + " 50:10 80:5 110:2 150:1000")])[0]
    assert result["status"] == "matched" and not result["incomplete"]
    assert result["source_results"][0]["hits"][0]["reference_preprocessing"]["input_peak_count"] == 2504


def test_later_page_failure_keeps_matches_and_marks_incomplete(tmp_path, monkeypatch):
    from macfin.retrieval import transport
    monkeypatch.setattr(transport.time, "sleep", lambda seconds: None)
    def handler(request):
        page = int(request.url.params["page"])
        if page == 0:
            return httpx.Response(200, json=[reference(f"r{i}") for i in range(100)])
        raise httpx.ReadTimeout("second page timed out", request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = run_batch([query()], configuration(resolve_smiles=False), ["mona"], tmp_path / "run", client=client)[0]
    assert result["status"] == "matched" and result["incomplete"]
    assert result["source_results"][0]["statistics"]["scored_records"] == 100


def test_transient_get_timeout_retried_and_audited(tmp_path, monkeypatch):
    from macfin.retrieval import transport
    monkeypatch.setattr(transport.time, "sleep", lambda seconds: None)
    requests = []
    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            raise httpx.ReadTimeout("transient", request=request)
        return httpx.Response(200, json=[])
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        http = OnlineHTTP(tmp_path, client=client, interval=0)
        assert http.request("GET", mona.BASE + "/rest/spectra/search") == []
    assert len(http.events[0]["attempts"]) == 2


def test_network_failure_is_error_not_no_match(tmp_path):
    def handler(request):
        raise httpx.ConnectError("offline", request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = run_batch([query()], configuration(resolve_smiles=False), ["mona"], tmp_path / "run", client=client)[0]
    assert result["status"] == "error" and result["incomplete"]
    assert "offline" in result["source_results"][0]["issues"][0]
    assert list((tmp_path / "run").rglob("raw/mona/*.json"))


def test_html_annotations_are_escaped(tmp_path):
    record = reference()
    record["compound"][0]["names"][0]["name"] = '<script>alert("x")</script>'
    run(tmp_path, [record])
    report = (tmp_path / "run/report.html").read_text(encoding="utf-8")
    assert "<script>" not in report and "&lt;script&gt;" in report


def test_cached_response_is_audited(tmp_path):
    with client_for([reference()]) as client:
        first = OnlineHTTP(tmp_path / "a", client=client, cache_dir=tmp_path / "cache", interval=0)
        first.request("GET", mona.BASE + "/rest/spectra/search", params={"query": "test"})
    def no_network(request):
        raise AssertionError("cache must avoid network")
    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        second = OnlineHTTP(tmp_path / "b", client=client, cache_dir=tmp_path / "cache", interval=0)
        second.request("GET", mona.BASE + "/rest/spectra/search", params={"query": "test"})
        assert second.events[0]["cached"]
        assert second.events[0]["fetched_at_utc"]


def test_batch_reuses_reference_download_but_rescores_each_query(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[reference()])
    second = {**query(), "spectrum_id": "sample-b", "peaks": [[51, 10], [81, 5], [111, 2]]}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = run_batch([query(), second], configuration(resolve_smiles=False), ["mona"], tmp_path / "run", client=client)
    assert len(requests) == 1
    assert results[0]["status"] == "matched" and results[1]["status"] == "no_match"
    assert results[1]["source_results"][0]["cache_hit_count"] == 1


def test_digit_boundary_is_split_and_explicitly_limited():
    queries, incomplete = mona.window_queries(100, 10)
    assert incomplete and len(queries) == 5
    assert "99.999999" in queries[0] and "100.000000" in queries[1]


def test_invalid_query_saves_failure_without_network(tmp_path):
    short = {**query(), "peaks": [[50, 1], [150, 100]]}
    result = run(tmp_path, [], measurements=[short])[0]
    assert result["status"] == "invalid_query"
    assert not result["source_results"]


def test_pubchem_requires_exact_identifier_and_caches_within_result(tmp_path):
    hit = dict(smiles=None, inchikey=KEY, direct_match_eligible=True, limitations=[])
    result = dict(hits=[hit, dict(hit)])
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={
        "PropertyTable": {"Properties": [{"CID": 702, "InChIKey": KEY, "SMILES": "CCO"}]}}))) as client:
        http = OnlineHTTP(tmp_path, client=client, interval=0)
        resolve_smiles(result, http, limit=1)
    assert len(http.events) == 1
    assert all(h["smiles"] == "CCO" for h in result["hits"])


def test_gnps_requires_explicit_upload_opt_in():
    result = gnps.search(query(), configuration(), None)
    assert result["status"] == "disabled"


def test_gnps_direct_query_payload_and_annotations(tmp_path, monkeypatch):
    requests = []
    monkeypatch.setattr(gnps.time, "sleep", lambda seconds: None)
    def handler(request):
        requests.append(request)
        if request.url.path == "/search":
            body = json.loads(request.content)
            assert body["analog"] == "No" and body["query_spectrum"]
            return httpx.Response(200, json={"id": "test-task"})
        if "/status/" in request.url.path:
            return httpx.Response(200, json={"status": "COMPLETED"})
        if "/result/" in request.url.path:
            return httpx.Response(200, json={"results": [{"GNPSLibraryAccession": "x", "Cosine": .95, "Matching Peaks": 3}]})
        return httpx.Response(200, json={"annotations": [{"Smiles": "CCO", "Precursor_MZ": 150,
                                                        "Adduct": "M+H", "Ion_Mode": "Positive"}]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        http = OnlineHTTP(tmp_path, client=client, interval=0)
        result = gnps.search(query(), configuration(allow_spectrum_upload=True), http)
    assert result["status"] == "completed" and len(result["hits"]) == 1
    assert result["hits"][0]["query_intensity_coverage"] is None
    assert len(requests) == 4


def test_offline_evaluation_counts_errors_and_stereo_separately(tmp_path):
    from macfin.evaluation.retrieval_metrics import evaluate
    run_dir = tmp_path / "run"
    write_json(run_dir / "manifest.json", dict(sources=["mona"], configuration={"top_k": 10}, spectrum_ids=["a", "b"]))
    write_json(run_dir / "results.json", dict(results=[
        dict(spectrum_id="a", elapsed_seconds=1, status="matched", source_results=[dict(source="mona", status="completed",
            incomplete=False, candidates=[dict(smiles="C[C@@H](O)C(=O)O")])]),
        dict(spectrum_id="b", elapsed_seconds=2, status="error", source_results=[dict(source="mona", status="error", incomplete=True, candidates=[])])]))
    labels = tmp_path / "labels.json"
    write_json(labels, [dict(spectrum_id="a", smiles="C[C@H](O)C(=O)O"), dict(spectrum_id="b", smiles="CCO")])
    result = evaluate(run_dir, labels, tmp_path / "evaluation")
    group = result["groups"]["mona:all"]
    assert group["metrics"]["connectivity_top1"]["accuracy_pct"] == 50
    assert group["metrics"]["strict_top1"]["accuracy_pct"] == 0
    assert group["errors"] == 1 and group["total"] == 2


@pytest.mark.parametrize("option", [{"relative_cutoff": float("nan")}, {"max_pages": 0}, {"max_records": 20000}, {"min_cosine": 2}])
def test_invalid_configuration_rejected(option):
    with pytest.raises(ValueError):
        configuration(**option)
