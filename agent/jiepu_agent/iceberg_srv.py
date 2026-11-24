"""ICEBERG 谱图预测服务(18081):SMILES → 预测 MS/MS 峰表。
纯标准库实现(无 fastapi 依赖,直接用 .venv python 跑);
内部:写 TSV → 调 run_predict.sh → 解析 preds.mgf → 返回 {peaks:[[mz,int]...]}。
缓存:同一 smiles+CE 只算一次。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_HERE = os.path.dirname(os.path.abspath(__file__))


def _find_iceberg_root():
    """定位 ICEBERG 小模型根目录。

    优先顺序:环境变量 ICEBERG_ROOT → 由本文件逐级向上找 <工作区>/models/ICEBERG
    → 工作区绝对路径 → 外部原仓库。只要目录里有 checkpoints/iceberg 即认定命中,
    这样小模型整个搬进工作区后无需再改代码。
    """
    cands = []
    env = os.environ.get("ICEBERG_ROOT")
    if env:
        cands.append(env)
    d = _HERE
    for _ in range(4):
        d = os.path.dirname(d)
        cands.append(os.path.join(d, "models", "ICEBERG"))
    cands.append("/root/gamstek/agent/models/ICEBERG")   # 工作区绝对回退
    cands.append("/root/gamstek/ICEBERG")                # 外部原仓库回退
    for c in cands:
        if os.path.isdir(os.path.join(c, "checkpoints", "iceberg")):
            return c
    return cands[0]


ICEBERG_ROOT = _find_iceberg_root()

# Python 解释器:环境变量 → 小模型自带 .venv → 外部原 venv → 当前解释器
_PY_CANDS = [
    os.environ.get("ICEBERG_PYTHON"),
    os.path.join(ICEBERG_ROOT, ".venv", "bin", "python"),
    "/root/gamstek/ICEBERG/.venv/bin/python",
    sys.executable,
]
PYTHON = next((p for p in _PY_CANDS if p and os.access(p, os.X_OK)), "python3")

PORT = int(os.environ.get("ICEBERG_SRV_PORT", "18081"))

_cache = {}  # key: smiles|ce -> peaks


def run_predict(smiles: str, precursor: float, ionization: str = "[M+H]+", ces=None):
    ces = ces or [35]
    key = f"{smiles}|{'/'.join(map(str, ces))}"
    if key in _cache:
        return {"peaks": _cache[key], "cached": True}
    tmp = tempfile.mkdtemp(prefix="iceberg_")
    tsv = os.path.join(tmp, "in.tsv")
    rows = ["spec\tsmiles\tionization\tprecursor\tcollision_energies\tinstrument"]
    for i, ce in enumerate(ces):
        rows.append(f"spec{i}\t{smiles}\t{ionization}\t{precursor:.4f}\t[{ce}]\tQTOF")
    with open(tsv, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")
    out_dir = os.path.join(tmp, "out")
    env = dict(os.environ, ICEBERG_PYTHON=PYTHON)
    cmd = ["bash", "scripts/run_predict.sh", tsv, out_dir]
    p = subprocess.run(cmd, cwd=ICEBERG_ROOT, env=env, capture_output=True, text=True, timeout=600)
    mgf = os.path.join(out_dir, "preds.mgf")
    peaks = []
    if os.path.exists(mgf):
        txt = open(mgf, encoding="utf-8").read()
        for m in re.finditer(r"^\s*([0-9.]+)\s+([0-9.eE+-]+)\s*$", txt, re.M):
            peaks.append([float(m.group(1)), float(m.group(2))])
    shutil.rmtree(tmp, ignore_errors=True)
    if not peaks and p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "")[-300:])
    # 峰合并去重(同一 m/z 保留强度最大)
    merged = {}
    for mz, it in peaks:
        merged[mz] = max(merged.get(mz, 0.0), it)
    peaks = sorted([[mz, it] for mz, it in merged.items()])
    _cache[key] = peaks
    return {"peaks": peaks, "cached": False, "key": key, "elapsed": p.returncode if False else None}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path not in ("/v1/predict", "/v1/magma-fragments"):
            self.send_response(404); self.end_headers(); return
        ln = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(ln) or b"{}")
        try:
            t0 = time.time()
            if self.path == "/v1/magma-fragments":
                res = _do_magma(req)
                res["elapsed"] = round(time.time() - t0, 3)
                body = json.dumps(res).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            res = run_predict(
                req.get("smiles", ""),
                float(req.get("precursor", 0) or 0),
                req.get("ionization", "[M+H]+"),
                req.get("ces", [35]),
            )
            res["elapsed"] = round(time.time() - t0, 2)
            body = json.dumps(res).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            body = json.dumps({"error": str(e)}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *a):
        pass




# ---------- MAGMa(MAGMa 级碎片枚举,行业标准) ----------
# 源码目录:环境变量 → 小模型自带 src → 外部原仓库
_MAGMA_SRC = os.environ.get("ICEBERG_MAGMA_SRC") or (
    os.path.join(ICEBERG_ROOT, "src")
    if os.path.isdir(os.path.join(ICEBERG_ROOT, "src", "ms_pred", "magma"))
    else "/root/gamstek/ICEBERG/src"
)
_magma_cache = {}   # smiles -> (fe, frag_ids)


def _magma_match(smiles, fragment_formula):
    import re as _re
    import sys as _sys
    if _MAGMA_SRC not in _sys.path:
        _sys.path.insert(0, _MAGMA_SRC)
    from ms_pred.magma import fragmentation as fg
    from rdkit import Chem
    from rdkit.Chem.rdchem import RWMol

    entry = _magma_cache.get(smiles)
    if entry is None:
        fe = fg.FragmentEngine(smiles, **fg.FRAGMENT_ENGINE_PARAMS)
        fe.generate_fragments()
        masses = fe.get_frag_masses()
        entry = (fe, list(range(len(masses[0]))))
        _magma_cache[smiles] = entry
    fe, fids = entry

    def tcounts(f):
        out = {}
        for m in _re.finditer(r"([A-Z][a-z]?)(\d*)", f):
            out[m.group(1)] = out.get(m.group(1), 0) + (int(m.group(2)) if m.group(2) else 1)
        return out

    th = tcounts(fragment_formula)
    for fid in fids:
        for hshift in (0, 1, 2, -1):
            try:
                fr = fe.formula_from_frag(fid, hshift)
            except Exception:
                continue
            c = tcounts(fr)
            if all(c.get(k, 0) == v for k, v in th.items()):
                atoms = list(fe.get_present_atoms(fid)[0])
                # 片段 SMILES:从原子集合重建(补 H)
                smiles = _frag_smiles(fe, atoms)
                return {"matched": True, "method": "magma", "atom_indices": atoms,
                        "fragment_formula": fragment_formula, "smiles": smiles}
    return {"matched": False, "method": "magma"}


def _frag_smiles(fe, atoms):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    from rdkit.Chem.rdchem import RWMol
    try:
        keep = set(atoms)
        hmap = {a: int(fe.atom_hs[a]) for a in atoms}
        sub = RWMol(fe.mol)
        for a in reversed(list(range(fe.mol.GetNumAtoms()))):
            if a not in keep:
                sub.RemoveAtom(a)
        m = sub.GetMol()
        # 按剩余顺序补显式氢(移除后原子序保序)
        for i, a in enumerate(sorted(keep)):
            h = hmap[a]
            if h > 0:
                m.GetAtomWithIdx(i).SetNumExplicitHs(h)
        m.UpdatePropertyCache()
        try:
            Chem.SanitizeMol(m)
        except Exception:
            pass
        smi = Chem.MolToSmiles(m)
        fm = Chem.MolFromSmiles(smi)
        if fm is not None:
            return smi
        return None
    except Exception:
        return None


def _do_magma(req):
    smiles = req.get("smiles", "")
    f = req.get("fragment_formula", "")
    if not smiles or not f:
        return {"error": "smiles/fragment_formula 必填"}
    return _magma_match(smiles, f)

if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print(f"ICEBERG predict service on :{PORT}", flush=True)
    srv.serve_forever()
