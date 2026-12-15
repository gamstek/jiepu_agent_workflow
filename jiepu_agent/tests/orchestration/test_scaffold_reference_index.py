"""Contract tests for the compiled S3 reference layer, independent of model output."""
from contextlib import closing, contextmanager
from decimal import Decimal
import os
import sqlite3

import pytest

from macfin.orchestration.kg import scaffold_kg_retrieval as kg, scaffold_kg_store as store
from test_scaffold_kg_dispatch import _data, _direct
from test_scaffold_kg_retrieval import inputs, LOSSES, TABLE
from test_scaffold_rule_execution import _card, _frag, _peak, _rivals


def test_subtype_limitation_and_precursor_are_independent_of_fragment_matches():
    path = "flavonoid-pmf-msms/rules/pmf-chalcone-rda.md"
    payload, plan, _ = inputs(path)
    plan["candidates"][0]["subtype"] = "chalcone"
    items, audit = kg.retrieve_references(payload, plan, [], "[M+H]+")
    assert any("CR-3" in i["excerpt"] and i["layer"] == "exception" for i in items)
    assert 0 < audit["reference_index"]["candidate_sections"] < audit["scanned"]["sections"]
    assert not audit["fact_checks"]

    payload, plan, _ = inputs("flavonoid-comprehensive-annotation/references/char_fragment_lookup.py")
    f = payload["formula_candidates"][0]
    f.update(formula="C9H8O3", theoretical_precursor_mz="163.0395")
    [record], _ = kg.retrieve_references(payload, plan, [], "[M-H]-")
    assert record["term"] == "163.0395" and record["table"] == "PRECURSOR_TABLE"
    f["theoretical_precursor_mz"] = "163.0496"
    assert not kg.retrieve_references(payload, plan, [], "[M-H]-")[0]


def test_energy_mentions_are_branch_local_hints_and_never_remove_the_comparison():
    card, payload, plan = _data("[M+H]+")
    payload["formula_candidates"][0].update(formula="C15H10O4", theoretical_precursor_mz="255.0649")
    results = []
    for measured, expected in [((), []), ((Decimal("35.0"),), ["35"]), ((Decimal(4),), [])]:
        card.spectrum.collision_energies_ev = measured
        items, audit = kg.retrieve_references(payload, plan, [], "[M+H]+", card=card)
        results.append(items)
        hint = next(h for h in audit["reference_index"]["condition_hints"]
                    if h["source"].endswith("isomer-distinction.md") and h["lines"][0] == 40)
        assert hint["source_energy_ev"] == ["30", "35"]  # Figure 4, 35 eV
        assert hint["coincident_energy_ev"] == expected
        assert any("规则 IS-4：" in item["excerpt"] for item in items)
    assert results[0] == results[1] == results[2]


def test_same_formula_other_charge_and_other_hypothesis_never_inherit_verified_cells():
    _, payload, plan = _data("[M+H]+")
    payload["formula_candidates"].append(dict(payload["formula_candidates"][0],
                                              candidate_id="f2", precursor_hypothesis_id="h2"))
    plan["candidates"] += _rivals("flavone", fid="f2", hid="h2")["candidates"]
    for fid, hid, peak in [("f1", "h1", "p1"), ("f2", "h2", "p2")]:
        other = "f2" if fid == "f1" else "f1"
        wrong = _frag("C7H5O3", fid=other, peak=peak).model_copy(update={"charge": -1})
        card = _card([_frag("C7H5O3", fid=fid, peak=peak), wrong], [_peak(peak, "137.02", "100")])
        items, audit = kg.retrieve_references(payload, plan, [], "[M+H]+", card=card)
        [check] = [c for c in audit["fact_checks"] if c["source"].endswith(TABLE)]
        [match] = check["matches"]
        assert (match["formula_candidate_id"], match["precursor_hypothesis_id"]) == (fid, hid)
        assert all(h["peaks"] == [peak] and h["charge"] == 1 for h in match["verified_cells"])
        table = next(i for i in items if i["source"].endswith(TABLE) and i["lines"] == check["lines"])
        assert any(m["formula_candidate_id"] == other and "verified_cells" not in m for m in table["matches"])


def test_no_runtime_span_or_table_reparse_and_constant_query_count(monkeypatch):
    statements = []

    @contextmanager
    def traced():
        with store.open_scaffold_kg() as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(kg, "open_scaffold_kg", traced)
    counts = []
    card, payload, plan = _data()
    for args, kwargs in [((*inputs(LOSSES), "[M-H]-"), {}),
                         ((payload, plan, [_direct()], "[M-H]-"), {"card": card})]:
        statements.clear()
        items, audit = kg.retrieve_references(*args, **kwargs)
        assert items and audit["status"] == "ready"
        sql = " ".join(statements).lower()
        assert not any(t in sql for t in ("from spans", "knowledge_entries", "kind='table_row'"))
        for table in ("section_index", "ion_index", "loss_index", "subtype_index", "condition_index", "exception_index"):
            assert table in sql
        counts.append(len(statements))
    assert counts[0] == counts[1]


def test_recheck_source_bytes_even_when_size_and_timestamp_do_not_change(tmp_path, monkeypatch):
    path = tmp_path / "skills" / LOSSES
    path.parent.mkdir(parents=True)
    original = (kg._ROOT / "skills" / LOSSES).read_bytes()
    path.write_bytes(original)
    before = path.stat()
    monkeypatch.setattr(kg, "_ROOT", tmp_path)
    assert kg.retrieve_references(*inputs(LOSSES), "[M+H]+")[0]
    path.write_bytes(b"!" + original[1:])
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    items, audit = kg.retrieve_references(*inputs(LOSSES), "[M+H]+")
    assert not items and audit["stale_sources"] == ["skills/" + LOSSES]


def test_check_detects_modified_postings_and_runtime_rejects_missing_version(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(store.SCAFFOLD_KG_PATH.parent))
    from reference_entries import verify_reference_index

    path = tmp_path / "damaged.sqlite"
    with store.open_scaffold_kg() as src, closing(sqlite3.connect(path)) as db:
        src.backup(db)
        db.execute("DELETE FROM loss_index WHERE formula='CO'")
        with pytest.raises(ValueError, match="loss_index"):
            verify_reference_index(db)
        db.execute("DELETE FROM metadata WHERE key='scaffold_reference_index_version'")
        db.commit()
    monkeypatch.setattr(store, "SCAFFOLD_KG_PATH", path)
    items, audit = kg.retrieve_references(*inputs(LOSSES), "[M+H]+")
    assert not items and audit["status"] == "retrieval_error"
