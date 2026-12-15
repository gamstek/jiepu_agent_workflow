"""Offline S6 inversion checks using the registered graph and assembled core maps."""
from collections import Counter
from contextlib import closing
import os
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from macfin.orchestration.kg import kg_compiled as kg
from macfin.orchestration.spectrum.calculations import format_formula, formula_counts
from macfin.orchestration.assembly.structure_assembly import structure_assembly_plan


def _plan(core="flavonol", oh=2, ome=1):
    edits = [dict(name=k, count=v) for k, v in (("hydroxy", oh), ("methoxy", ome)) if v]
    return structure_assembly_plan(core, None, kg.CORE_TEMPLATES[core][1], edits)


def _link(product="C8H7O4", loss="C8H6O2", charge=1, kind="precursor"):
    return (SimpleNamespace(fragment_ion_formula=product, loss_formula=loss,
                            fragment_charge=charge, source_kind=kind), ())


def _matches(plan=None, link=None, **kwargs):
    options = dict(adduct="[M+H]+", intensities={"p": 45.5})
    options.update(kwargs)
    return kg.compiled_matches(plan or _plan(), {"p": link or _link()}, **options)


def test_catalog_cross_checks_every_registered_literal():
    rows = kg._catalog()
    assert len(rows) == 67 and len({c for c, _, _ in rows}) == 14
    assert Counter(t.kind for row in rows.values() for t in row.cells) == {"A": 102, "B": 80, "L": 529}
    for core in kg._CATEGORIES:
        for ome in (0, 1):
            assert kg._applicable(_plan(core, ome=ome), None)


def test_forward_examples_roundtrip_every_supported_cell():
    # Construct products forward, independently of the ring-delta inversion.
    # No spectrum labels or reference compounds participate in these checks.
    covered, skipped = Counter(), Counter()
    for core, category in kg._CATEGORIES.items():
        for (name, group, ester), row in kg._catalog().items():
            if name != category or ester or group not in {"OH", "OH, OMe", "OH / OH, OMe"}:
                continue
            for cell in row.cells:
                ome = {"j": 3, "k": 2, "n": 2}.get(cell.footnote, int(group == "OH, OMe"))
                plan = _plan(core, oh=2, ome=ome)
                parent = Counter(formula_counts(plan["core_formula"]))
                parent.update(C=ome, H=1+2*ome, O=2+ome)
                if cell.kind == "L":
                    loss = Counter(formula_counts(cell.base))
                    product = parent - loss
                else:
                    product = Counter(formula_counts(cell.base))
                    product.update(O=1)
                    loss = parent - product
                hits = _matches(plan, _link(format_formula(product), format_formula(loss)))
                matching = [h for h in hits if h["line"] == row.line and h["mark"] == cell.mark
                            and h.get("ring", "L") == cell.kind and h.get("loss", h.get("base")) == cell.base]
                if cell.footnote in {"s", "l"}:
                    assert not matching
                    skipped[cell.footnote] += 1
                else:
                    assert len(matching) == 1
                    if cell.kind != "L":
                        assert matching[0]["counts"] == {"hydroxy": 1, "methoxy": 0}
                    covered[cell.kind] += 1
    assert covered == {"L": 84, "A": 19, "B": 14} and skipped == {"s": 3, "l": 1}


def test_readme_example_preserves_competing_origins_and_trace():
    # FP-1's worked composition: the same ion formula fits multiple partitions.
    hits = kg.compiled_site_hints(_plan(), {"x": _link(), "y": _link("C9H7O4", "C7H6O2")},
                                  adduct="[M+H]+", target_formula="C16H12O6",
                                  intensities={"x": 11, "y": 80}, instrument="ESI(+) QTOF",
                                  collision_energy_description="CID 20 eV")
    assert [(r["peak_id"], r["ring"], r["counts"], r["mark"]) for r in hits] == [
        ("x", "A", {"hydroxy": 1, "methoxy": 1}, "+"),
        ("x", "B", {"hydroxy": 2, "methoxy": 1}, "+"),
        ("y", "A", {"hydroxy": 1, "methoxy": 1}, "++"),
    ]
    for h in hits:
        src = (kg._ROOT / h["source"]).read_text(encoding="utf8").splitlines()[h["line"]-1]
        assert "'Flavonol', 'OH, OMe'" in src and h["base"] in src
        assert not h["unknown_conditions"] and h["scope_group"] == "OH, OMe"
    assert _matches()[0]["unknown_conditions"] == ("ionization", "activation")
    assert kg.site_hints_from_matches([*hits, {"peak_id": "x", "loss": "CO"}]) == (hits[2],)


@pytest.mark.parametrize("kwargs", [
    {"target_formula": "C16H12O7"}, {"adduct": "[M-H]-"}, {"adduct": "[M+Na]+"},
    {"instrument": "MALDI TOF"}, {"activation": "ETD"}, {"collision_energy_description": "ESI(-)"},
    {"intensities": {}}, {"intensities": {"p": 0}}, {"intensities": {"p": float("nan")}},
    {"link": _link(charge=-1)}, {"link": _link(kind="fragment")}, {"link": _link(loss="C8H6O3")},
    {"link": _link("C8H8O4", "C8H5O2")}, {"link": _link("C8H7NO3", "C8H6O2")},
])
def test_discard_mismatched_branch_experiment_or_nonintegral_delta(kwargs):
    assert not _matches(**kwargs)


def test_scope_requires_applicable_core_substitution_group_and_capacity():
    # A flavone with OH+OMe has losses but no cleavage entry. Its OH-only
    # row, or the flavonol row with a similar mass, must never fill that gap.
    assert not _matches(_plan("flavone"), _link(loss="C8H6O"))
    assert not _matches(_plan(oh=0), _link("C8H7O3", "C8H6O"))
    assert not _matches(dict(_plan(), expected_edits={"hydroxy": 3, "methyl": 1}))
    assert not _matches(dict(_plan(), core_formula="C15H10O2"))
    # C9H7O8 would require six occupied positions on ring A.
    assert not _matches(_plan(oh=6), _link("C9H7O8", "C7H6O2"))


def test_neutral_loss_footnotes_and_site_separation():
    low = _matches(_plan(ome=1), _link("C15H8O5", "CH5O"))
    high = _matches(_plan(ome=2), _link("C16H10O6", "CH5O"))
    assert not low and len(high) == 1 and high[0]["footnote"] == "k"
    assert not kg.site_hints_from_matches(high)
    one = _matches(_plan("isoflavone"), _link("C15H13O3", "CO2"))
    two = _matches(_plan("isoflavone", ome=2), _link("C16H15O4", "CO2"))
    assert one[0]["footnote"] == "o" and not two


def test_replacing_original_invalidates_warm_result_even_at_same_mtime(tmp_path, monkeypatch):
    for path in kg._PATHS:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kg._ROOT / path, tmp_path / path)
    monkeypatch.setattr(kg, "_ROOT", tmp_path)
    assert _matches()
    src = tmp_path / kg._SOURCE
    stat = src.stat()
    src.write_bytes(src.read_bytes().replace(b"S6_LOOKUP", b"S6_LOOKUP".lower()))
    os.utime(src, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert not _matches()


def test_replaced_typed_node_disables_graph_use(tmp_path, monkeypatch):
    db = tmp_path / "tables.sqlite"
    shutil.copyfile(kg.scaffold_kg_store.SCAFFOLD_KG_PATH, db)
    monkeypatch.setattr(kg.scaffold_kg_store, "SCAFFOLD_KG_PATH", db)
    assert _matches()
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("""UPDATE nodes SET data=json_set(data,'$.value[0][0]', 'Other')
                        WHERE key LIKE '%:S6_LOOKUP'""")
        conn.commit()
    assert not _matches()
