"""质谱谱图解析子模块:mgf/mzML 解析、质量检查、碎片子式标注、六维评分与结构候选。

v1 定位:
- mgf 解析为完整实现;mzML 采用 lxml 最小实现(支持 base64+zlib 原始数组)。
- 六维评分中 dim1/2/3/4/6 真实计算,dim5(预测谱图吻合)在无预测模型前返回 not_implemented 占位。
"""

from .parser import parse_spectrum_bytes, SpectrumDoc, Peak
from .checks import run_checks, validate_formula_elements, ChecksResult
from .fragmentation import annotate_fragments
from .scoring import compute_sixdim
from .candidates import generate_candidates
from .molview import mol_to_svg

__all__ = [
    "parse_spectrum_bytes",
    "SpectrumDoc",
    "Peak",
    "run_checks",
    "validate_formula_elements",
    "ChecksResult",
    "annotate_fragments",
    "compute_sixdim",
    "generate_candidates",
    "mol_to_svg",
]
