import pytest

from macfin.orchestration.scaffold.scaffold_channel_alignment import (
    incremental_channel_loss,
    named_channel_loss,
    reference_channel_losses,
)


@pytest.mark.parametrize("channel,adduct,expected", [
    ("[M-CH3-CO+H]+", "[M+H]+", "C2H3O"),
    ("[M-H2O-2CO+H]+", "[M+H]+", "C2H2O3"),
    ("[M-CO2-CO-H]-", "[M-H]-", "C2O3"),
    ("[M-C2H2O-H]-", "[M-H]-", "C2H2O"),
    ("[M+H]+", "[M+H]+", None),
    ("[M-CH3+H]+", "[M-H]-", None),
    ("[M-CH3]+", "[M]+", None),
    ("[M-Bring+H]+", "[M+H]+", None),
    ("[M-Prenyl-CH3+H]+", "[M+H]+", None),
    ("1,3A- -CO2", "[M-H]-", None),
    ("[M-CO--H]-", "[M-H]-", None),
    ("[M-CO0+H]+", "[M+H]+", None),
])
def test_named_channel_loss_preserves_formula_and_adduct_scope(channel, adduct, expected):
    assert named_channel_loss(channel, adduct) == expected


def test_reference_channel_index_uses_registered_relative_channels():
    channels = reference_channel_losses("isoflavone", "[M+H]+")
    assert channels["[M-2CO+H]+"] == "C2O2"
    assert "1,3A+" not in channels
    assert "[M-CH3-H]-" not in channels
    assert reference_channel_losses("unregistered-table", "[M+H]+") == {}


@pytest.mark.parametrize("first,second,expected", [
    ("CH3", "C2H3O", "CO"),
    ("CH2O2", "C2H2O3", "CO"),
    ("H2O", "C2H2O3", "C2O2"),
    ("C2H3O", "CH3", None),
    ("C2H3O", "CH3CO", None),
    ("CH3", "unbound", None),
])
def test_incremental_channel_loss_requires_a_positive_nested_difference(first, second, expected):
    assert incremental_channel_loss(first, second) == expected
