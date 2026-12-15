from types import SimpleNamespace as Obj

import pytest

from macfin.orchestration.reporting.candidate_display import CandidateLabels


def state(*,matches=(),smiles="O=C1CC(c2ccc(O)cc2)Oc2ccc(O)cc21"):
    formula=Obj(candidate_id="f2",formula="C15H12O4")
    scaffold=Obj(candidate_id="sc2",formula_candidate_id="f2",subtype="flavanone",family_id="flavonoid")
    mod=Obj(candidate_id="m2",scaffold_candidate_id="sc2",modifications=[Obj(name="hydroxy",count=2)])
    structure=Obj(candidate_id="s2",modification_candidate_id="m2",computed_formula="C15H12O4",smiles=smiles)
    return Obj(facts_result=Obj(fact_card=Obj(formula_candidates=[formula])),
        scaffold_assessment=Obj(candidates=[scaffold]),modification_assessment=Obj(candidates=[mod]),
        structure_candidates=Obj(candidates=[structure]),retrieval_result=Obj(search=Obj(matches=matches)))


def match(smiles,*,name="Reference name",formula="C15H12O4"):
    return Obj(smiles=smiles,name=name,formula=formula,formula_consistency="match",
        source="local-reference",record_id="record-1",source_sha256="a"*64)


def test_missing_name_uses_core_and_formula_without_inferring_from_id():
    labels=CandidateLabels(state())
    assert labels.label("structure","s2")=="黄烷酮类结构候选1（C15H12O4）"
    assert labels.metadata("s2")["compound_name"] is None
    assert labels.metadata("s2")["name_status"]=="unavailable"
    assert labels.label("modification","m2")=="黄烷酮修饰方案（附加2个羟基；C15H12O4）"


def test_text_replaces_whole_ids_once_and_preserves_other_tokens():
    labels=CandidateLabels(state())
    text=labels.text("s2 (f2)、sc2。xs2 s20 call-s2；137.0232")
    assert text=="黄烷酮类结构候选1（C15H12O4） (C15H12O4)、黄烷酮母核候选（C15H12O4）。xs2 s20 call-s2；137.0232"
    assert labels.text("f2 C15H12O4；C15H12O4（f2，2.86ppm）")=="C15H12O4；C15H12O4（2.86ppm）"
    assert labels.text("首选s2，s2的解释")=="首选黄烷酮类结构候选1（C15H12O4），黄烷酮类结构候选1（C15H12O4）的解释"


def test_name_requires_actual_exact_structure_hit_with_provenance():
    value=state();value.retrieval_result.search.matches=[match(value.structure_candidates.candidates[0].smiles)]
    metadata=CandidateLabels(value).metadata("s2")
    assert metadata["display_label"]=="Reference name对应结构候选1（C15H12O4）"
    assert metadata["name_sources"][0]["record_id"]=="record-1"


@pytest.mark.parametrize("reference",[
    match("O=C(C=Cc1ccc(O)cc1)c1ccc(O)cc1O"), # Same formula, different topology.
    match("O=C1CC(c2ccc(O)cc2)Oc2ccc(O)cc21",formula="C15H12O5"),
    match("O=C1C[C@H](c2ccc(O)cc2)Oc2ccc(O)cc21"), # No invented stereochemical identity.
])
def test_formula_or_partial_identity_cannot_supply_compound_name(reference):
    assert CandidateLabels(state(matches=[reference])).metadata("s2")["compound_name"] is None


def test_conflicting_names_fall_back_instead_of_selecting_first():
    value=state();smiles=value.structure_candidates.candidates[0].smiles
    value.retrieval_result.search.matches=[match(smiles,name="name A"),match(smiles,name="name B")]
    assert CandidateLabels(value).metadata("s2")["compound_name"] is None
