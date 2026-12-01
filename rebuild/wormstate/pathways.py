"""Pathway groups from KEGG, replacing the old keyword search for "lipid".

iCEL1314 reactions carry KEGG reaction IDs (1,038 of 2,230). KEGG's own
reaction -> pathway table (downloaded 2026-11-30 from rest.kegg.jp, saved in
rebuild/data/kegg/) assigns them to reference pathway maps. Global overview
maps ("Metabolic pathways" etc.) are dropped because they contain almost
everything. Reactions without a KEGG ID (mostly transport and exchange) are
in no pathway.
"""

from __future__ import annotations

import pandas as pd

from . import config as C


def pathway_members(model) -> tuple[dict[str, list[str]], dict[str, str]]:
    links = pd.read_csv(C.PATHS["kegg_links"], sep="\t", header=None, names=["rn", "path"])
    links = links[links.path.str.startswith("path:map")]
    links["rn"] = links.rn.str.removeprefix("rn:")
    links["path"] = links.path.str.removeprefix("path:")
    links = links[~links.path.isin(C.KEGG_GLOBAL_MAPS)]
    by_rn = links.groupby("rn").path.apply(list).to_dict()

    names = pd.read_csv(C.PATHS["kegg_names"], sep="\t", header=None, names=["path", "name"])
    names = dict(zip(names.path, names.name))

    members: dict[str, list[str]] = {}
    for r in model.reactions:
        k = r.annotation.get("kegg.reaction")
        for kid in ([k] if isinstance(k, str) else (k or [])):
            for p in by_rn.get(kid, []):
                members.setdefault(p, []).append(r.id)
    members = {p: sorted(set(v)) for p, v in members.items()}
    return members, names
