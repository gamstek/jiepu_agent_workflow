"""Fill a missing SMILES by an already-matched identifier, never by mass/label."""
import re
from urllib.parse import quote


def resolve_smiles(source_result, http, *, limit):
    attempted, memo = 0, {}
    for hit in source_result["hits"]:
        if hit.get("smiles") or not hit["direct_match_eligible"]:
            continue
        key = str(hit.get("inchikey") or "").upper()
        if not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key):
            continue
        if key not in memo:
            if attempted >= limit:
                hit.setdefault("limitations", []).append("SMILES lookup budget reached")
                continue
            attempted += 1
            url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/{quote(key, safe='')}/property/SMILES,InChIKey/JSON"
            try:
                data = http.request("GET", url)
                properties = data["PropertyTable"]["Properties"]
                exact = [p for p in properties if p.get("InChIKey") == key and p.get("SMILES")]
                structures = {p["SMILES"] for p in exact}
                if len(structures) != 1:
                    raise ValueError("PubChem returned no unique SMILES for the exact InChIKey")
                memo[key] = dict(smiles=next(iter(structures)), source_url=url, cid=exact[0].get("CID"))
            except Exception as exc:
                memo[key] = dict(error=f"{type(exc).__name__}: {exc}", source_url=url)
        hit["structure_lookup"] = memo[key]
        if "smiles" in memo[key]:
            hit["smiles"] = memo[key]["smiles"]
        else:
            hit.setdefault("limitations", []).append("SMILES lookup failed; retain the matched identifier")
