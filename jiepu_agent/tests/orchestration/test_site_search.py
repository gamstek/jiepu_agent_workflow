"""Synthetic ring assignments only, independent of any assessment collection."""
from collections import Counter

from rdkit import Chem
from rdkit.Chem.rdMolDescriptors import CalcMolFormula

from macfin.orchestration.assembly import site_search, structure_assembly
from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES
from macfin.orchestration.assembly.structure_assembly import program_site_options, structure_assembly_plan


def _plan(subtype="flavone", **counts):
    core = CORE_SMILES[subtype]
    return structure_assembly_plan(subtype, core, CalcMolFormula(Chem.MolFromSmiles(core)),
                                   [dict(name=name, count=n) for name, n in counts.items()])


def _placement(plan, edits):
    pos = {s["atom_index"]: s["position"] for s in plan["sites"]}
    return {pos[e["atom_index"]]: e["modification_name"] for e in edits}


def _edit(plan, position, name):
    return dict(atom_index=next(s["atom_index"] for s in plan["sites"] if s["position"] == position),
                modification_name=name)


def _hint(peak, ring, hydroxy, methoxy, intensity=50, mark="++"):
    return dict(peak_id=peak, source="fixture", line=20, ring=ring, intensity=intensity,
                counts={"hydroxy": hydroxy, "methoxy": methoxy}, mark=mark)


def _smiles(plan, edits):
    return Chem.MolToSmiles(structure_assembly._edited_core(Chem.MolFromSmiles(plan["core_smiles"]), edits))


def test_exact_zeroes_peak_alternatives_and_markers_do_not_stack():
    plan = _plan(hydroxy=3, methoxy=2)
    weak = _hint("p1", "A", 2, 0, mark="+")
    same = _hint("p1", "B", 1, 2, mark="+")
    strong = _hint("p2", "B", 3, 0, intensity=40)
    audit = {}
    options = program_site_options(plan, None, site_hints=(weak, weak, same, strong), kg_audit=audit)
    assert len(options) == 3
    first = _placement(plan, options[0])
    assert Counter(name for p, name in first.items() if "'" in p) == {"hydroxy": 3}
    assert Counter(name for p, name in first.items() if p in ("5", "6", "7", "8")) == {"methoxy": 2}
    assert audit == dict(peak_ids=["p2"], use="sampling_only", site_hints=[strong])
    assert len({_smiles(plan, edits) for edits in options}) == 3


def test_conditional_a_and_b_side_can_intersect_and_source_change_disables_position_hint(monkeypatch):
    plan = _plan(hydroxy=4, methoxy=1)
    trials = [dict(rule="DI-1", a_ring={"hydroxy": 2}, peak_id="p1")]
    hints = [_hint("p2", "B", 2, 1), _hint("p3", "B", 3, 0, intensity=100)]
    audit = {}
    first = program_site_options(plan, None, ring_trials=trials, site_hints=hints, kg_audit=audit)[0]
    assert {p for p in _placement(plan, first) if p in ("5", "6", "7", "8")} == {"5", "7"}
    assert audit["peak_ids"] == ["p1", "p2"]
    assert any(h.get("scope_sha256") for h in audit["site_hints"])
    monkeypatch.setattr(site_search, "_A_SOURCE", "absent.md")
    audit = {}
    program_site_options(plan, None, ring_trials=trials, site_hints=hints, kg_audit=audit)
    assert audit["peak_ids"] == ["p2"]


def test_reflected_minimum_motif_preserves_fixed_substituents_and_allows_additional_oh():
    plan = _plan("flavonol", hydroxy=3, methoxy=1)
    motif = dict(peak_id="p", source="fixture", rule_key="fixture", intensity=35, ring="B", minimum=True,
                 counts={"hydroxy": 2}, positions={"hydroxy": ["3'", "4'"]})
    fixed = [_edit(plan, "3'", "methoxy"), _edit(plan, "2'", "hydroxy")]
    audit = {}
    options = program_site_options(plan, None, fixed_edits=fixed, site_hints=[motif], kg_audit=audit)
    assert all(edits[:2] == fixed for edits in options)
    assert _placement(plan, options[0]) == {"3'": "methoxy", "2'": "hydroxy", "4'": "hydroxy", "5'": "hydroxy"}
    assert audit["site_hints"] == [motif]
    audit = {}
    more = program_site_options(plan, None, existing_smiles=[_smiles(plan, options[0])],
                                fixed_edits=fixed, site_hints=[motif], kg_audit=audit)
    assert not audit and more and not any(edits == options[0] for edits in more)


def test_c_ring_edit_blocks_ring_only_support_and_preview_budget_stays_small(monkeypatch):
    plan = _plan(hydroxy=3, methoxy=2)
    fixed = [_edit(plan, "3", "hydroxy")]
    audit = {}
    previews = []
    build = structure_assembly._edited_core

    def count(core, edits):
        previews.append(edits)
        return build(core, edits)

    monkeypatch.setattr(structure_assembly, "_edited_core", count)
    options = program_site_options(plan, None, fixed_edits=fixed, site_hints=[_hint("p", "A", 1, 1)], kg_audit=audit)
    assert 3 <= len(previews) <= 9 and not audit
    assert len(options) == 3 and all(edits[0] == fixed[0] for edits in options)
    assert all(Counter(e["modification_name"] for e in edits) == plan["expected_edits"] for edits in options)


def test_reflection_removed_before_assembly_and_no_hints_for_nonmapped_core():
    plan = _plan("flavonol", hydroxy=1)
    options = program_site_options(plan, None, limit=24)
    assert len(options) == len({_smiles(plan, edits) for edits in options}) == 7
    other = _plan("chalcone", hydroxy=1)
    audit = {}
    assert program_site_options(other, None, site_hints=[_hint("p", "A", 1, 0)], kg_audit=audit)
    assert not audit
