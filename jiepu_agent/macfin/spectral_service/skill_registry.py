"""Original domain skill documents and bounded CLI parameter contracts."""
import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .tools import SCRIPTS

# Only domain skills are executable; installer/credential/skill-creator helpers
# are deliberately not part of the analysis agent's tool catalogue.
SKILLS = {
    "spectrum-preprocessing": "preprocessing", "adduct-mass": "adduct",
    "mona-spectral-search": "mona", "gnps-spectral-search": "gnps",
    "sirius": "sirius", "neutral-loss-lookup": "neutral_loss",
    "metfrag": "metfrag", "magma": "magma",
    "rdkit-smiles-validation": "validation", "spectral-coverage": "coverage",
}

# Model-visible parameters. All paths, measured masses, ion metadata, candidate
# SMILES used for scoring, and installation options are supplied by the host.
# Native wrappers perform their own additional scientific validation.
PARAMETERS = {
    "preprocessing": {"merge_duplicate_mz","mz_from","mz_to","intensity_from","n_max","n_required","mz_tolerance"},
    "adduct": set(),
    "mona": {"fallback_without_precursor_type","precursor_tolerance_ppm","min_cosine","fragment_tolerance_da","intensity_power","mz_power","max_results","max_library_spectra","min_matched_peaks","timeout_s"},
    "gnps": {"library","precursor_tolerance_da","fragment_tolerance_da","min_cosine","min_matched_peaks","analog","lower_delta","upper_delta","cache","max_results","task_timeout_s","request_timeout_s"},
    "sirius": {"profile","precursor_tolerance_ppm","fragment_tolerance_ppm","elements","bottom_up_search","candidates","formula"},
    "neutral_loss": {"loss_tolerance_da","mode"},
    "metfrag": {"fragment_tolerance_ppm","fragment_tolerance_da","maximum_tree_depth","formula","elements","database_mass_tolerance_ppm","max_candidates","pubchem_max_cids","pubchem_retrieval_timeout_s"},
    "magma": {"precursor_tolerance_ppm","fragment_tolerance_ppm","fragment_tolerance_da","max_broken_bonds","max_water_losses"},
    "validation": {"expected_formula"},
    "coverage": {"fragment_tolerance_ppm","fragment_tolerance_da"},
}


class SkillRegistry:
    def __init__(self,vendor):
        self.vendor = vendor

    def read(self,name):
        if name not in SKILLS:
            raise ValueError("Unknown domain skill")
        folder,_ = SCRIPTS[SKILLS[name]]
        text = (self.vendor/"skills"/folder/"SKILL.md").read_text(encoding="utf-8")
        return dict(name=name,sha256=hashlib.sha256(text.encode()).hexdigest(),text=text)

    def catalogue(self):
        catalogue=[]
        for name,tool in SKILLS.items():
            doc=self.read(name)
            header=doc["text"].split("---",2)[1]
            description=header.split("description:",1)[1].split("metadata:",1)[0].strip().lstrip(">- ").strip()
            catalogue.append(dict(name=name,description=" ".join(description.split()),parameters=sorted(PARAMETERS[tool])))
        return catalogue


class Action(BaseModel):
    """One model decision. No arbitrary shell, URL or filesystem access."""
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
    action: Literal['read_skill','run_skill','inspect_result','inspect_spectrum','propose_candidate','finalize']
    reason: str = Field(min_length=1,max_length=1200)
    skill: str | None = None
    parameters: dict[str,str|int|float] = Field(default_factory=dict)
    spectrum_ref: str = "raw"
    candidate_ids: list[str] = Field(default_factory=list,max_length=25)
    result_ref: str | None = None
    field: str = ""
    offset: int = Field(default=0,ge=0,le=10000)
    limit: int = Field(default=10,ge=1,le=100)
    smiles: str | None = Field(default=None,max_length=2000)
    selected_candidate_id: str | None = None
    ranked_candidate_ids: list[str] = Field(default_factory=list,max_length=25)
    summary: str | None = Field(default=None,max_length=6000)
    limitations: list[str] = Field(default_factory=list,max_length=30)
    candidate_reasons: dict[str,str] = Field(default_factory=dict)

    @field_validator('parameters',mode='before')
    @classmethod
    def primitive_flags(cls,value):
        if not isinstance(value,dict) or any(type(v) not in (str,int,float) for v in value.values()):
            raise ValueError('CLI parameters must be strings or numbers')
        return value


def validate_parameters(tool,parameters,options,query):
    extra=set(parameters)-PARAMETERS[tool]
    if extra:
        raise ValueError("Host-controlled or unknown flags: "+", ".join(sorted(extra)))
    for key,value in parameters.items():
        if isinstance(value,bool):
            raise ValueError("Boolean parameters are not CLI numbers")
        if key in {"formula","expected_formula"} and (not isinstance(value,str) or not re.fullmatch(r"(?:[A-Z][a-z]?\d*)+",value)):
            raise ValueError("Invalid formula")
        if key == "elements":
            symbols=re.findall(r"[A-Z][a-z]?",str(value))
            if "".join(symbols)!=value or len(symbols)!=len(set(symbols)) or not set(symbols)<=set(re.findall(r"[A-Z][a-z]?",options.elements)):
                raise ValueError("Element alphabet exceeds user-declared scope")
        if key in {"precursor_tolerance_ppm","database_mass_tolerance_ppm"} and not 0<float(value)<=options.precursor_ppm:
            raise ValueError("Precursor tolerance exceeds user limit")
        if key == "precursor_tolerance_da" and not 0<float(value)<=query["precursor_mz"]*options.precursor_ppm*1e-6:
            raise ValueError("Precursor tolerance exceeds user limit")
        if key == "fragment_tolerance_ppm" and not 0<float(value)<=options.fragment_ppm:
            raise ValueError("Fragment ppm tolerance exceeds user limit")
        if key == "fragment_tolerance_da" and not 0<float(value)<=options.fragment_da:
            raise ValueError("Fragment Da tolerance exceeds user limit")
        if key in {"max_results","max_candidates","candidates"} and not 1<=int(value)<=options.max_candidates:
            raise ValueError("Candidate limit exceeds user limit")
        if key == "max_library_spectra" and not 1<=int(value)<=500:
            raise ValueError("Library spectrum limit is 500 per call")
        if key in {"timeout_s","request_timeout_s"} and not 0<float(value)<=30:
            raise ValueError("HTTP request timeout limit is 30 seconds")
        if key in {"task_timeout_s","pubchem_retrieval_timeout_s"} and not 0<float(value)<=options.retrieval_budget:
            raise ValueError("Retrieval timeout exceeds user limit")
        if key == "n_max" and not 1<=int(value)<=100:
            raise ValueError("At most 100 preprocessed peaks")
        if key == 'intensity_from' and float(value)!=options.relative_cutoff:
            raise ValueError('Use the caller-declared relative intensity cutoff')
        if key in ('intensity_power','mz_power') and not 0<=float(value)<=2:
            raise ValueError('Cosine exponents must be between 0 and 2')
        if key == 'loss_tolerance_da' and not 0<float(value)<=.1:
            raise ValueError('Neutral-loss tolerance must be between 0 and 0.1 Da')
        if key == "max_broken_bonds" and not 1<=int(value)<=options.max_broken_bonds:
            raise ValueError("Bond-cleavage budget exceeded")
        if key == "max_water_losses" and not 0<=int(value)<=2:
            raise ValueError("At most two water losses")
        if key == "maximum_tree_depth" and not 1<=int(value)<=options.metfrag_depth:
            raise ValueError("MetFrag depth budget exceeded")
        if key == "pubchem_max_cids" and not 1<=int(value)<=200:
            raise ValueError("PubChem CID budget exceeded")
        if key in {"min_cosine"} and not options.min_cosine<=float(value)<=1:
            raise ValueError("Cannot lower the user similarity threshold")
        if key == "min_matched_peaks" and not options.min_matches<=int(value)<=100:
            raise ValueError("Cannot lower the user matched-peak threshold")
        if key == "library" and value!="gnpslibrary":
            raise ValueError("Only the public gnpslibrary is enabled")
