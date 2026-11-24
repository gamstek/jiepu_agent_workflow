from types import SimpleNamespace

from rdkit import Chem
from rdkit.Chem import rdRascalMCES

from macfin.evaluation.mces import calculate_mces, summarize_mces


def test_native_mces_identity_known_position_difference_and_ignored_bond_orders():
    q = Chem.MolFromSmiles("O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12")
    m = Chem.MolFromSmiles("O=c1c(O)c(-c2ccc(O)cc2O)oc2cc(O)cc(O)c12")
    identity = calculate_mces(q, q)
    assert identity["exact"] and identity["distance"] == 0
    near = calculate_mces(q, m)
    assert near["exact"] and near["distance"] == 2
    assert near["predicted_edges"] == near["reference_edges"] == 24 and near["common_edges"] == 23
    order = calculate_mces(Chem.MolFromSmiles("CC"), Chem.MolFromSmiles("C=C"))
    assert order["exact"] and order["distance"] == 0  # Explicitly a relaxed graph metric.


def test_timeout_is_only_an_upper_bound_and_abstention_stays_in_denominator(monkeypatch):
    a, b = Chem.MolFromSmiles("CCC"), Chem.MolFromSmiles("CCO")
    fake = SimpleNamespace(bondMatches=lambda: [(0, 0)], timedOut=True)
    monkeypatch.setattr(rdRascalMCES, "FindMCES", lambda *args: [fake])
    timed = calculate_mces(a, b, timeout=1)
    assert timed["status"] == "timeout" and timed["distance"] is None and not timed["exact"]
    assert timed["distance_upper_bound"] == 2
    identity = calculate_mces(a, a)
    missing = calculate_mces(None, b)
    complete = summarize_mces([dict(mces=identity), dict(mces=missing)])
    assert complete["hit_le_4"]["count"] == 1 and complete["hit_le_4"]["total"] == 2
    assert complete["hit_le_4"]["pct"] == 50 and complete["no_valid_prediction"] == 1
    partial = summarize_mces([dict(mces=identity), dict(mces=missing), dict(mces=timed)])
    assert partial["unresolved"] == 1 and partial["hit_le_4"]["pct"] is None


def test_older_binding_without_disabled_restrictions_runs_native_search(monkeypatch):
    original_options=rdRascalMCES.RascalOptions
    original_search=rdRascalMCES.FindMCES
    hidden={"completeSmallestRings","exactConnectionsMatch"}
    class OlderOptions:
        def __init__(self):object.__setattr__(self,"native",original_options())
        def __getattr__(self,key):
            if key in hidden:raise AttributeError(key)
            return getattr(self.native,key)
        def __setattr__(self,key,value):
            if key in hidden:raise AssertionError("must not set an absent restriction")
            setattr(self.native,key,value)
    monkeypatch.setattr(rdRascalMCES,"RascalOptions",OlderOptions)
    monkeypatch.setattr(rdRascalMCES,"FindMCES",lambda a,b,options:original_search(a,b,options.native))
    result=calculate_mces(Chem.MolFromSmiles("O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"),
        Chem.MolFromSmiles("O=c1c(O)c(-c2ccc(O)cc2O)oc2cc(O)cc(O)c12"))
    assert result["status"]=="exact" and result["distance"]==2
    assert {r["option"] for r in result["compatibility_notes"]}==hidden
    assert not hidden.intersection(result["applied_options"])
    assert result["applied_options"]["similarityThreshold"]==0


def test_required_options_still_block_and_optional_true_cannot_be_ignored(monkeypatch):
    from macfin.evaluation.mces import _configure_options
    _,notes,missing=_configure_options(SimpleNamespace(),{"completeSmallestRings":True,"timeout":15})
    assert not notes and set(missing)=={"completeSmallestRings","timeout"}
    monkeypatch.setattr(rdRascalMCES,"RascalOptions",lambda:SimpleNamespace())
    def unexpected_search(*args):raise AssertionError("unsupported required options must block search")
    monkeypatch.setattr(rdRascalMCES,"FindMCES",unexpected_search)
    result=calculate_mces(Chem.MolFromSmiles("CCC"),Chem.MolFromSmiles("CCO"))
    assert result["status"]=="unavailable" and result["distance"] is None
    assert "timeout" in result["reason"] and not result["exact"]
