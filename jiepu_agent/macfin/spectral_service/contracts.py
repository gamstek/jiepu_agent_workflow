import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["retrieval", "full", "agent"] = "full"
    sources: list[Literal["mona", "gnps"]] = Field(default_factory=lambda: ["mona"], min_length=1, max_length=2)
    allow_spectrum_upload: bool = False
    use_model: bool = True
    profile: Literal["orbitrap", "qtof"] = "qtof"
    elements: str = Field(default="CHNO", min_length=1, max_length=24)
    precursor_ppm: float = Field(default=10, gt=0, le=50)
    fragment_ppm: float = Field(default=10, gt=0, le=50)
    fragment_da: float = Field(default=.002, gt=0, le=.1)
    relative_cutoff: float = Field(default=.01, ge=0, le=.5)
    min_cosine: float = Field(default=.7, ge=0, le=1)
    min_matches: int = Field(default=3, ge=1, le=50)
    max_candidates: int = Field(default=10, ge=1, le=25)
    max_magma_candidates: int = Field(default=5, ge=1, le=10)
    max_broken_bonds: int = Field(default=3, ge=1, le=4)
    metfrag_depth: int = Field(default=2, ge=1, le=3)
    retrieval_budget: int = Field(default=180, ge=15, le=600)
    agent_max_steps: int = Field(default=30, ge=4, le=60)
    agent_time_budget: int = Field(default=900, ge=60, le=3600)
    agent_token_budget: int = Field(default=150000, ge=4000, le=500000)

    @model_validator(mode="after")
    def valid(self):
        symbols = re.findall(r"[A-Z][a-z]?", self.elements)
        if not symbols or "".join(symbols) != self.elements or len(set(symbols)) != len(symbols) or not set(symbols) <= {"C", "H", "N", "O", "P", "S", "F", "Cl", "Br", "I"}:
            raise ValueError("elements must contain unique supported element symbols")
        if "gnps" in self.sources and not self.allow_spectrum_upload:
            raise ValueError("GNPS requires explicit permission to upload the MS2 peak list")
        if self.mode == "agent" and not self.use_model:
            raise ValueError("自主 Agent 模式需要启用模型")
        if len(set(self.sources)) != len(self.sources):
            raise ValueError("sources must not contain duplicates")
        return self


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    measurements: list[dict] | None = Field(default=None, min_length=1, max_length=25)
    input_text: str | None = Field(default=None, max_length=2_000_000)
    input_format: Literal["auto", "json", "csv", "mgf", "txt"] = "auto"
    ms_level: Literal[2] | None = None
    mass_convention: Literal["ion_mz", "neutral_mass"] | None = None
    adduct: str | None = Field(default=None, max_length=40)
    options: Options = Field(default_factory=Options)

    @model_validator(mode="after")
    def one_input(self):
        if (self.measurements is None) == (self.input_text is None):
            raise ValueError("Provide measurements or input_text, exactly one")
        return self
