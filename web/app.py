"""C. elegans metabolism explorer (Sprint 4).

Shows the rebuilt model's results (rebuild/results) for the five worm types in
GSE52340:
  US-9  which reactions the model finds changed, and whether the gene changes
        fit the chemistry map better than random (shuffle test)
  US-3  published lifespans, shown as lab measurements (the model does not
        predict lifespan)
  US-5  gene search: how a measured gene changed in each mutant
"""

import re
from pathlib import Path

import pandas as pd
from flask import Flask, jsonify, render_template, request

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "rebuild" / "results"
DATA = ROOT / "rebuild" / "data"
SETTING = "adult_biomass"  # main setting of the rebuilt model (see rebuild/README.md)

WILD_TYPE = "wild type"
MUTANTS = ["rsks-1", "daf-2", "daf-2 rsks-1", "daf-16; daf-2 rsks-1"]

# Options shown on the page, in order, with a plain-language hint for each.
OPTIONS = [
    (WILD_TYPE, "Wild type", "A normal worm with no changed genes. Every other worm is compared with this one."),
    ("daf-2", "daf-2", "Senses insulin-like signals. Worms with a weakened daf-2 are known to live longer."),
    ("rsks-1", "rsks-1", "Helps set how fast the worm grows based on food. Changing it slows growth."),
    ("daf-16", "daf-16", "Turns on the worm's protective genes. Worms need it for daf-2's life-extending effect."),
]

# Gene combinations the dataset covers, mapped to the pipeline's genotype names.
GENOTYPES = {
    frozenset(): WILD_TYPE,
    frozenset({"rsks-1"}): "rsks-1",
    frozenset({"daf-2"}): "daf-2",
    frozenset({"daf-2", "rsks-1"}): "daf-2 rsks-1",
    frozenset({"daf-16", "daf-2", "rsks-1"}): "daf-16; daf-2 rsks-1",
}

DISPLAY_NAMES = {
    WILD_TYPE: "Wild type (normal worm)",
    "rsks-1": "rsks-1",
    "daf-2": "daf-2",
    "daf-2 rsks-1": "daf-2 + rsks-1",
    "daf-16; daf-2 rsks-1": "daf-16 + daf-2 + rsks-1",
}

COLORS = {
    WILD_TYPE: "--g-wild-type",
    "rsks-1": "--g-rsks-1",
    "daf-2": "--g-daf-2",
    "daf-2 rsks-1": "--g-daf-2-rsks-1",
    "daf-16; daf-2 rsks-1": "--g-triple",
}

ERROR_NOTHING = "Select at least one gene, or choose Wild type."
ERROR_WT_MIXED = "Wild type means no genes are changed, so it can't be combined with other genes."
ERROR_UNKNOWN = ("That combination isn't in the dataset. You can choose wild type, daf-2, rsks-1, "
                 "daf-2 with rsks-1, or all three genes.")
ERROR_SEARCH = "Search with letters, numbers, dots or dashes only, up to 40 characters."

SEARCH_RE = re.compile(r"^[A-Za-z0-9.\-]{1,40}$")
MAX_SEARCH_RESULTS = 25
TOP_REACTIONS = 12
P_CUTOFF = 0.05

app = Flask(__name__)
app.json.sort_keys = False
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # reject request bodies over 1 MB with 413

# Sent on every response. The CSP allows only this site's own scripts and styles,
# which is why the page has no inline <script>, <style> or style="" attributes.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # Added after the Sprint 4 OWASP ZAP scan (alerts 10063 and 90004):
    # the page needs no camera, microphone, location or payment access, and
    # every resource it loads is from this site, so cross-origin use is closed.
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
}


@app.after_request
def add_security_headers(response):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    # ZAP alert 10049: pages and API answers had no caching rule, so a shared cache
    # could keep an old copy after the results are updated. Static files are left
    # to the browser's normal revalidation.
    if not request.path.startswith("/static/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


ERROR_PAGES = {
    400: "Bad request.",
    404: "Page not found.",
    405: "Method not allowed.",
    413: "Request too large. The limit is 1 MB.",
    500: "Something went wrong on the server.",
}


def plain_error(code):
    return ERROR_PAGES[code], code, {"Content-Type": "text/plain; charset=utf-8"}


for _code in ERROR_PAGES:
    app.register_error_handler(_code, lambda e, c=_code: plain_error(c))


# ------------------------------------------------------------------ data --
def _fn(genotype):
    return genotype.replace("; ", "_").replace(" ", "_")


summary = pd.read_csv(RESULTS / SETTING / "summary.csv", index_col="genotype")
fits = {g: pd.read_csv(RESULTS / SETTING / f"fit_{_fn(g)}.csv", index_col=0) for g in MUTANTS}
genes = {g: pd.read_csv(RESULTS / f"genes_{_fn(g)}.csv", index_col="gene") for g in MUTANTS}
gene_names = pd.read_csv(RESULTS / "gene_names.csv", index_col="gene")["name"]
lifespan = pd.read_csv(DATA / "published_lifespan.csv", index_col="genotype")
N_SHUFFLES = len(pd.read_csv(RESULTS / SETTING / "shuffles_daf-2.csv"))
MEASURED = sorted(genes[MUTANTS[0]].index, key=lambda g: str(gene_names.get(g, g)).lower())


def _fmt(x):
    # Solver round-off (|x| < 1e-6) is shown as 0, not as e.g. 3.62e-25.
    return "0" if abs(x) < 1e-6 else f"{x:.3g}"


def fmt_range(lo, hi):
    return f"{_fmt(lo)} to {_fmt(hi)}"


def changed_reactions(genotype):
    """Reactions whose mutant range does not overlap the normal range (verified)."""
    t = fits[genotype]
    t = t[t["shift"] != "overlap"].copy()
    if t.empty:
        return []
    mid_w = (t.wt_min + t.wt_max) / 2
    mid_m = (t.mut_min + t.mut_max) / 2
    # Rank by the absolute size of the change in flow. (Ranking by relative change
    # put reactions whose normal flow is ~0 at the top, which is misleading.)
    t["size"] = (mid_m - mid_w).abs()
    t = t.sort_values("size", ascending=False).head(TOP_REACTIONS)
    return [{
        "id": rid,
        "name": r["name"] if isinstance(r["name"], str) else rid,
        "direction": r["shift"],
        "normal": fmt_range(r.wt_min, r.wt_max),
        "mutant": fmt_range(r.mut_min, r.mut_max),
    } for rid, r in t.iterrows()]


def published(genotype):
    row = lifespan.loc[genotype]
    pct = row.mean_lifespan_change_pct
    return {
        "pct": None if pd.isna(pct) else float(pct),
        "times": None if pd.isna(pct) else 1 + float(pct) / 100,
        "source": row.source,
        "quote": row.quote,
    }


def model_result(genotype):
    if genotype == WILD_TYPE:
        return None
    s = summary.loc[genotype]
    p = float(s.p_miss_lower_than_random)
    return {
        "miss": float(s.best_total_miss),
        "random_miss": float(s.shuffle_median_miss),
        "p": p,
        "beats_random": p < P_CUTOFF,
        "n_up": int(s.n_shift_up),
        "n_down": int(s.n_shift_down),
        "reactions": changed_reactions(genotype),
    }


def search_genes(query):
    """Measured genes whose name or WormBase ID contains the query (case-insensitive)."""
    q = query.lower()
    hits = [g for g in MEASURED if q in str(gene_names.get(g, "")).lower() or q in g.lower()]
    out = []
    for g in hits[:MAX_SEARCH_RESULTS]:
        per = []
        for m in MUTANTS:
            r = genes[m].loc[g]
            per.append({"genotype": DISPLAY_NAMES[m], "fold": float(2 ** r.log2fc),
                        "q": float(r.q), "clear": bool(r.clear_change)})
        out.append({"id": g, "name": str(gene_names.get(g, g)), "changes": per})
    return out, len(hits)


def resolve_genotype(picked):
    """Return (genotype, error) for the set of options the user ticked."""
    if not picked:
        return None, ERROR_NOTHING
    if WILD_TYPE in picked and len(picked) > 1:
        return None, ERROR_WT_MIXED
    genotype = GENOTYPES.get(frozenset(picked - {WILD_TYPE}))
    if genotype is None:
        return None, ERROR_UNKNOWN
    return genotype, None


# ---------------------------------------------------------------- routes --
@app.route("/", methods=["GET", "POST"])
def index():
    """Read-only page. The form uses GET because nothing on the server changes
    (this also removes the need for a CSRF token). POST is still accepted so the
    1 MB request-body limit keeps applying."""
    args = request.form if request.method == "POST" else request.args
    result = error = None
    picked = set(args.getlist("genes"))
    if "genes" in args or "show" in args:
        genotype, error = resolve_genotype(picked)
        if genotype:
            result = {
                "genotype": genotype,
                "name": DISPLAY_NAMES[genotype],
                "color_var": COLORS[genotype],
                "is_wild_type": genotype == WILD_TYPE,
                "model": model_result(genotype),
                "lifespan": published(genotype),
            }

    query = args.get("q", "").strip()
    search = search_error = None
    if "q" in args:
        if not SEARCH_RE.match(query):
            search_error = ERROR_SEARCH
        else:
            hits, total = search_genes(query)
            search = {"query": query, "hits": hits, "total": total}

    return render_template("index.html", options=OPTIONS, picked=picked, result=result, error=error,
                           search=search, search_error=search_error, query=query,
                           n_shuffles=N_SHUFFLES, p_cutoff=P_CUTOFF, n_measured=len(MEASURED))


@app.route("/api/lifespan")
def api_lifespan():
    """Published mean lifespans (Chen et al. 2013), relative to wild type."""
    order = [WILD_TYPE] + MUTANTS
    return jsonify({"genotypes": [{"genotype": g, "name": DISPLAY_NAMES[g], "color_var": COLORS[g],
                                   **published(g)} for g in order]})


@app.route("/api/genes")
def api_genes():
    q = request.args.get("q", "").strip()
    if not SEARCH_RE.match(q):
        return jsonify({"error": ERROR_SEARCH}), 400
    hits, total = search_genes(q)
    return jsonify({"query": q, "total": total, "hits": hits})
