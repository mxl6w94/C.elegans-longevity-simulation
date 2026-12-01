"""All settings for the rebuilt pipeline, in one place.

Every number here is a choice someone could question, so each one carries
a short reason. The four design decisions from
rebuild_notes/CONTEXT_AND_CONVERSATION.md (made 2026-11-30) are marked
DECISION 1-4.
"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REBUILD_DIR = PROJECT_ROOT / "rebuild"

PATHS = {
    "model_xml": PROJECT_ROOT / "fluxworm_iCEL_models" / "iCEL1314.xml",
    "series_matrix": PROJECT_ROOT / "master_data_set" / "GSE52340_series_matrix.txt.gz",
    "kegg_links": REBUILD_DIR / "data" / "kegg" / "link_reaction_pathway.tsv",
    "kegg_names": REBUILD_DIR / "data" / "kegg" / "list_pathway.tsv",
    "published_lifespan": REBUILD_DIR / "data" / "published_lifespan.csv",
    "survival_counts": REBUILD_DIR / "data" / "survival_counts.csv",  # optional, from Chen 2013 Table S1
    "phenotype_observations": REBUILD_DIR / "data" / "phenotype_observations.csv",
    "results": REBUILD_DIR / "results",
}

REFERENCE_GENOTYPE = "wild type"
MUTANTS = ["rsks-1", "daf-2", "daf-2 rsks-1", "daf-16; daf-2 rsks-1"]
EXPECTED_COUNTS = {"wild type": 9, "rsks-1": 9, "daf-2": 9, "daf-2 rsks-1": 10, "daf-16; daf-2 rsks-1": 10}

# Step 1: which gene changes count as "clear". Same as the old pipeline.
LOG2FC_THRESHOLD = 0.585  # log2(1.5): at least 1.5-fold up or down
QVALUE_THRESHOLD = 0.05   # at most ~5% false alarms among accepted genes

# Step 2, DECISION 1: an AND rule with an unmeasured part uses the measured
# parts only, and the reaction is flagged certainty="partial".
AND_WITH_UNMEASURED = "use_measured"  # alternative: "skip"

# Step 3, DECISION 2: two reference goals, both run, then compared.
#   adult_biomass: maximize body building with the adult-style recipe BIO0106
#                  (no DNA, no storage, no collagen); other recipes closed.
#   no_growth:     no body building at all (BIO0010 = 0); the worm eats its
#                  full food allowance and must stay alive (maintenance ATP).
SETTINGS = ["adult_biomass", "no_growth"]
BIOMASS_DRAIN = "BIO0010"
ASSEMBLY_RECIPES = ["BIO0100", "BIO0101", "BIO0102", "BIO0103", "BIO0104", "BIO0105", "BIO0106", "BIO0107"]
ADULT_RECIPE = "BIO0106"
FOOD_UPTAKE = "EXC0050"   # bacterial uptake, the model's only food limit (-0.1)
MAINTENANCE_ATP = "RCC0005"

# Step 4, DECISION 3: miss = |flow - target| / |wild-type flow| (plain gap,
# measured as a fraction of the normal flow), summed. Ties are kept and
# reported as ranges.
MISS_NORM = "relative"   # alternative: "absolute"
MISS_POWER = 1           # 1 = plain gaps. (2 = squared; not implemented, by decision)
# Reactions whose wild-type typical flow is below this get no target: a ratio
# times ~0 is ~0, so the expression data cannot say anything about them, and
# dividing by ~0 would make the solver unstable.
MIN_REFERENCE_FLUX = 1e-5
# How much worse than the best total miss a flow pattern may be and still
# count as "tied". 1% relative plus a tiny absolute amount for rounding.
MISS_SLACK_REL = 0.01
MISS_SLACK_ABS = 1e-6

# Step 5: a reaction "shifts" only if mutant and wild-type ranges do not
# overlap by more than this tolerance (relative to the wild-type flow).
SEPARATION_TOL_REL = 1e-3
SEPARATION_TOL_ABS = 1e-6
# A pathway is scored only if it has at least this many reactions active in
# the wild-type reference.
MIN_PATHWAY_SIZE = 3
# KEGG "global" overview maps hold almost everything, so they say nothing.
KEGG_GLOBAL_MAPS = {"map01100", "map01110", "map01120", "map01200", "map01210", "map01212",
                    "map01220", "map01230", "map01232", "map01240", "map01250", "map01310", "map01320"}

# Step 6: shuffle test.
N_SHUFFLES = 200
SHUFFLE_SEED = 0
CLAIM_Q = 0.05

# Per-LP time limit (seconds). GLPK occasionally stalls on a hard case;
# it is retried once with presolve, and a shuffle that still fails is
# recorded as failed (counted in the report), never silently dropped.
LP_TIMEOUT_S = 60
# Every range behind a claimed shift is re-solved one LP at a time with this
# longer limit, on both the mutant and the wild-type side.
VERIFY_TIMEOUT_S = 600

# Parallel workers for FVA and shuffles.
N_WORKERS = 12
