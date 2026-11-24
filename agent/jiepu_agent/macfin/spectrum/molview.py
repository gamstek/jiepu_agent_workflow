"""用 RDKit 把 SMILES 渲染为 SVG(离线、无需前端库)。"""
from __future__ import annotations

from rdkit import Chem
from rdkit.Chem import AllChem
from rdkit.Chem.Draw import rdMolDraw2D


def mol_to_svg(smiles: str, width: int = 260, height: int = 220, transparent: bool = True) -> str:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return ""
    AllChem.Compute2DCoords(mol)
    d = rdMolDraw2D.MolDraw2DSVG(max(80, width), max(80, height))
    opts = d.drawOptions()
    opts.bondLineWidth = 2
    opts.padding = 0.08
    if transparent:
        opts.clearBackground = False
    rdMolDraw2D.PrepareAndDrawMolecule(d, mol)
    d.FinishDrawing()
    return d.GetDrawingText()
