from types import SimpleNamespace

import pytest

from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES
from macfin.orchestration.spectrum.calculations import validate_structure
from macfin.orchestration.core.schemas import StructuralFeatures
from macfin.orchestration.assembly.structure_features import count_text

QUERCETIN="O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"


def test_flavonol_core_one_plus_four_is_five_in_complete_structure():
    result=validate_structure(QUERCETIN,"C15H10O7",core_subtype="flavonol",core_formula="C15H10O3",
        modifications=[dict(name="hydroxy",count=4)])
    features=StructuralFeatures(**result["structure_features"])
    assert result["formula_match"] and features.consistency_status=="pass"
    assert features.core_counts["hydroxy"]==1 and features.added_modifications["hydroxy"]==4
    assert features.counts["hydroxy"]==5 and len(features.atom_indices["hydroxy"])==5
    assert count_text(features,[])=="5×hydroxy"


def test_same_formula_and_core_do_not_hide_wrong_functional_groups():
    result=validate_structure("COc1ccccc1","C7H8O",core_smiles="c1ccccc1",core_formula="C6H6",
        modifications=[dict(name="hydroxy",count=1),dict(name="methyl",count=1)])
    assert result["formula_match"] and result["core_match"]=="pass"
    assert result["structure_features"]["consistency_status"]=="fail"
    assert result["structure_features"]["counts"]["hydroxy"]==0
    assert result["structure_features"]["report_counts"] is None


def test_carboxylic_oh_and_ether_oxygen_are_not_free_hydroxy_substituents():
    result=validate_structure("CC(=O)O","C2H4O2")
    assert result["structure_features"]["counts"]["hydroxy"]==0
    assert result["structure_features"]["counts"]["carboxylic_hydroxy"]==1
    assert validate_structure("COC","C2H6O")["structure_features"]["counts"]["hydroxy"]==0


def test_complex_modification_counts_stay_unverified_instead_of_mixing_sugar_oh():
    result=validate_structure(QUERCETIN,"C15H10O7",core_subtype="flavonol",
        modifications=[dict(name="hexosyl",count=1)])
    f=StructuralFeatures(**result["structure_features"])
    assert f.counts["hydroxy"]==5 and f.consistency_status=="unknown" and f.report_counts is None
    assert "整体数量未核对" in count_text(f,[SimpleNamespace(name="hexosyl",count=1)])


def test_no_hidden_feature_comparison_when_core_or_modification_input_is_missing():
    result=validate_structure(QUERCETIN,"C15H10O7")
    assert result["structure_features"]["consistency_status"]=="unknown"
    assert result["structure_features"]["report_counts"] is None


def test_report_counts_cannot_disagree_with_checked_structure_features():
    result=validate_structure(QUERCETIN,"C15H10O7",core_subtype="flavonol",modifications=[dict(name="hydroxy",count=4)])
    result["structure_features"]["report_counts"]={"hydroxy":4}
    with pytest.raises(ValueError,match="交付基团数量"):StructuralFeatures(**result["structure_features"])
