"""Offline contract example for saved >ms2peaks prompts, not the S1 builder.

Usage from jiepu_agent/:
python -m macfin.orchestration.spectrum.validate_inputs INPUT.txt ... --output-dir OUTPUT
"""
import argparse
import json
from pathlib import Path

from ..core import schemas
from ..core.schemas import SpectrumInput
from ..core.state import WorkflowState


def load_saved_prompt(path: Path) -> SpectrumInput:
    raw = path.read_text(encoding="utf-8-sig")
    metadata = {}
    pairs = []
    in_peaks = False
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.lower() == ">ms2peaks":
            in_peaks = True
        elif line.startswith(">"):
            if in_peaks:
                raise ValueError("this example accepts exactly one spectrum block")
            key, _, value = line[1:].partition(" ")
            metadata[key.lower()] = value.strip()
        elif in_peaks:
            columns = line.split()
            if len(columns) != 2:
                raise ValueError(f"invalid peak line: {line}")
            pairs.append(tuple(columns))
    if "compound" not in metadata:
        raise ValueError("saved example requires an explicit >compound ID")
    return SpectrumInput.from_peak_pairs(
        spectrum_id=metadata["compound"], pairs=tuple(pairs),
        precursor_mz=metadata.get("parentmass"),
        declared_adduct=metadata.get("ionization"),
        precursor_source="user_declared" if "parentmass" in metadata else "unknown",
        mass_field="parentmass",mass_convention=metadata.get("mass_convention","unknown"),
        retention_time=metadata.get("retentiontime"), raw_text=raw,
        collision_energy_description=metadata.get("collision_energy"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    # Validate every input before generating output.
    spectra = [load_saved_prompt(p) for p in args.inputs]
    ids = [s.spectrum_id for s in spectra]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate spectrum IDs would overwrite a snapshot")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for index, spectrum in enumerate(spectra, 1):
        state = WorkflowState.from_spectrum(run_id=f"offline-input-{index}", spectrum=spectrum)
        encoded = state.model_dump_json(indent=2)
        assert WorkflowState.model_validate_json(encoded) == state
        # Use generated names; IDs from input must not become filesystem paths.
        target = args.output_dir / f"input_{index:02d}.state.json"
        target.write_text(encoded, encoding="utf-8")
        print(f"{spectrum.spectrum_id}: {len(spectrum.peaks)} peaks, "
              f"6 stages not_run, round-trip OK -> {target}")
    models = (schemas.FactCard, schemas.FactsResult, schemas.FormulaAssessment,
              schemas.ScaffoldAssessment, schemas.ModificationAssessment,
              schemas.StructureCandidates, schemas.ValidationReport, WorkflowState)
    for model in models:
        (args.output_dir / f"{model.__name__}.schema.json").write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
