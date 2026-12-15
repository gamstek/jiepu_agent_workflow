"""Parse a single spectrum, treating surrounding prose only as untrusted input."""
import re

from ..core.schemas import SpectrumInput


def parse_spectrum(text: str, *, spectrum_id: str) -> SpectrumInput:
    meta, pairs = {}, []
    if "BEGIN IONS" in text.upper():
        blocks = re.findall(r"BEGIN IONS\s*(.*?)END IONS", text, re.I | re.S)
        ms2 = [b for b in blocks if not re.search(r"(?im)^MSLEVEL\s*=\s*1\s*$", b)]
        if len(ms2) != 1:
            raise ValueError("每次请提供一张MS2谱图；多个MS2块需分别提交")
        for line in ms2[0].splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                meta[key.strip().lower()] = value.strip()
            elif line.strip():
                values = line.split()
                if len(values) != 2:
                    raise ValueError("MGF峰行必须为m/z和强度两列")
                pairs.append(tuple(values))
        precursor = meta.get("pepmass", "").split()
        meta["parentmass"] = precursor[0] if precursor else ""
        if meta.get("mass_convention", "ion_mz") != "ion_mz":
            raise ValueError("MGF PEPMASS按前体离子m/z解析；中性质量请使用parentmass与mass_convention neutral_mass")
        # CHARGE alone doesn't prove the adduct; don't silently infer [M+H]+.
    else:
        in_peaks = False
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.lower() == ">ms2peaks":
                if in_peaks:
                    raise ValueError("每次只支持一张谱图")
                in_peaks = True
            elif line.startswith(">"):
                if in_peaks:
                    raise ValueError("峰表后出现新元数据，请检查是否混入多个谱图")
                key, _, value = line[1:].partition(" ")
                meta[key.lower()] = value.strip()
            elif in_peaks:
                values = line.split()
                if len(values) != 2:
                    raise ValueError("峰表每行必须为m/z和强度两列")
                pairs.append(tuple(values))
    if not meta.get("parentmass") or not meta.get("ionization"):
        raise ValueError("请提供 >parentmass 前体m/z 和 >ionization 加合物，例如 [M+H]+；MGF可用 IONIZATION= 标注")
    if len(pairs) > 1000:
        raise ValueError("单次最多接收1000个MS2峰，请先拆分或筛选输入")
    return SpectrumInput.from_peak_pairs(
        spectrum_id=meta.get("compound", spectrum_id), pairs=tuple(pairs),
        precursor_mz=meta["parentmass"], declared_adduct=meta["ionization"],
        precursor_source="user_declared", retention_time=meta.get("retentiontime"),
        mass_field="PEPMASS" if "BEGIN IONS" in text.upper() else "parentmass",
        mass_convention=meta.get("mass_convention", "ion_mz" if "BEGIN IONS" in text.upper() else "unknown"),
        collision_energy_description=meta.get("collision_energy"), raw_text=text,
        instrument=meta.get("instrument"),
    )
