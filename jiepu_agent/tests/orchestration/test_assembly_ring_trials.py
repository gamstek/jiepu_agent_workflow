from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES
from macfin.orchestration.assembly.structure_assembly import (
    matched_ring_trials, program_site_options, structure_assembly_plan,
)


def test_ring_conditions_prioritize_one_trial_without_creating_evidence_or_removing_alternatives():
    core = CORE_SMILES["flavonol"]
    plan = structure_assembly_plan("flavonol", core, "C15H10O3",
                                  [dict(name="hydroxy", count=2), dict(name="methoxy", count=1)])
    trials = [{"a_ring": {"hydroxy": 2}}, {"a_ring": {"methoxy": 1, "hydroxy": 1}}]
    base = program_site_options(plan, core)
    chosen = program_site_options(plan, core, ring_trials=trials)
    assert len(chosen) == len(base) == 3
    assert len(matched_ring_trials(plan, chosen[0], trials)) == 1
    assert program_site_options(plan, core, ring_trials=[{"a_ring": {"hydroxy": 9}}]) == base
    assert not matched_ring_trials(plan, [{"atom_index": -1, "modification_name": "hydroxy"}], trials)
    fixed = [dict(atom_index=s["atom_index"], modification_name="hydroxy")
             for s in plan["sites"] if s["region"] == "B"][:2]
    results = program_site_options(plan, core, fixed_edits=fixed, ring_trials=trials)
    assert results and all(all(e in edits for e in fixed) for edits in results)
    assert all(not matched_ring_trials(plan, edits, trials) for edits in results)
