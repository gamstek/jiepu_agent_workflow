"""Numerical checks never use a label or modify observed mass to fit a candidate."""
from decimal import Decimal

from macfin.retrieval.inputs import adduct_name, measurement, positive

PROTON = Decimal("1.007276466621")
ELECTRON = Decimal("0.000548579909")


def ion_shift(adduct):
    from rdkit import Chem
    pt = Chem.GetPeriodicTable()
    shifts = {"[M+H]+": PROTON, "[M-H]-": -PROTON,
              "[M+Na]+": Decimal(str(pt.GetMostCommonIsotopeMass("Na"))) - ELECTRON,
              "[M+K]+": Decimal(str(pt.GetMostCommonIsotopeMass("K"))) - ELECTRON,
              "[M+NH4]+": Decimal(str(pt.GetMostCommonIsotopeMass("N"))) + 4 * Decimal(str(pt.GetMostCommonIsotopeMass("H"))) - ELECTRON,
              "[M+Cl]-": Decimal(str(pt.GetMostCommonIsotopeMass("Cl"))) + ELECTRON,
              "[M]+": -ELECTRON, "[M]-": ELECTRON}
    if adduct not in shifts:
        raise ValueError("Mass conversion is not implemented for this adduct; supply measured ion m/z")
    return shifts[adduct]


def normalize(row, *, ms_level=None, mass_convention=None, adduct=None):
    raw = dict(row)
    convention = raw.get("mass_convention") or mass_convention
    ion = adduct_name(raw.get("adduct") or adduct)
    original = positive(raw.get("precursor_mz"), "input mass")
    if convention == "neutral_mass":
        raw["precursor_mz"] = float(Decimal(str(original)) + ion_shift(ion))
        raw["mass_convention"] = "ion_mz"
    result = measurement(raw, ms_level=ms_level, mass_convention=mass_convention, adduct=adduct)
    result["mass_input_provenance"] = dict(original_value=original, declared_convention=convention,
        query_ion_mz=result["precursor_mz"], conversion="declared adduct shift" if convention == "neutral_mass" else "none")
    if raw.get('_ms_level_source'):
        result['ms_level_source']=raw['_ms_level_source']
    if raw.get('_parentmass_default'):
        result['mass_input_provenance'].update(declared_convention=None,effective_convention='ion_mz',
            interpretation_source='legacy_parentmass_default',requires_verification=True,
            note='原文未声明质量约定；按输入格式将 parentmass 原值作为前体离子 m/z 初始查询，质量含义仍需结合证据核验。')
    return result


def validate_candidate(smiles, query, tolerance_ppm):
    from rdkit import Chem, rdBase
    from rdkit.Chem import Descriptors, rdMolDescriptors
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles or "")
    if mol is None or mol.GetNumAtoms() == 0:
        return dict(valid=False, mass_pass=False, error="SMILES cannot be parsed")
    connected = len(Chem.GetMolFrags(mol)) == 1
    neutral = Chem.GetFormalCharge(mol) == 0 and all(a.GetFormalCharge() == 0 for a in mol.GetAtoms())
    mass = Descriptors.ExactMolWt(mol)
    theoretical_mz = mass + float(ion_shift(query["adduct"]))
    error = (query["precursor_mz"] - theoretical_mz) / theoretical_mz * 1e6
    canonical = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
    return dict(valid=connected and neutral, connected=connected, neutral=neutral,
                canonical_smiles=canonical, formula=rdMolDescriptors.CalcMolFormula(mol),
                neutral_mass=mass, theoretical_precursor_mz=theoretical_mz, precursor_error_ppm=error,
                mass_pass=connected and neutral and abs(error) <= tolerance_ppm)


def explained_coverage(query_peaks, explained, tolerance_ppm, tolerance_da):
    """Coverage of positive fragment intensities; never predicts intensity."""
    matched = []
    for index, (mz, intensity) in enumerate(query_peaks):
        if intensity > 0 and any(abs(mz - float(e["mz"])) <= max(tolerance_da, mz * tolerance_ppm * 1e-6) for e in explained):
            matched.append(index)
    total = sum(p[1] for p in query_peaks)
    return dict(matched_peak_count=len(matched), total_peak_count=len(query_peaks),
                count_coverage=len(matched) / len(query_peaks) if query_peaks else None,
                intensity_coverage=sum(query_peaks[i][1] for i in matched) / total if total else None,
                unexplained_peaks=[p for i, p in enumerate(query_peaks) if i not in matched],
                interpretation="Mass-matched annotation coverage, not structure correctness probability")
