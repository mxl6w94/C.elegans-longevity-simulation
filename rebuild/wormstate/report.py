"""Write results/REPORT.md: the run's results in plain words."""

from __future__ import annotations

import pandas as pd

from . import config as C


def _md(df: pd.DataFrame, floatfmt="{:.4g}") -> str:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda x: "" if pd.isna(x) else floatfmt.format(x))
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(v) for v in r.values) + " |")
    return "\n".join(lines)


def write(res_dir, results, lsp, surv, stamp, n_shuffles):
    o = [f"# Rebuilt pipeline results\n\nRun: {stamp}. Shuffles per genotype: {n_shuffles}.\n",
         "This model predicts **where metabolism probably shifts**, with ranges and shuffle tests. "
         "It does **not** predict lifespan. Lifespans below are published measurements.\n",
         "## Decisions used (2026-11-30)\n",
         "1. AND rule with an unmeasured gene: use the measured parts, flag `certainty = partial`.",
         "2. Wild-type goal: both `adult_biomass` (maximize BIO0106 recipe) and `no_growth` (no body building, full food), compared below.",
         "3. Miss: plain gaps, as fractions of the wild-type flow; ties reported as ranges.",
         "4. Lifespan: published data, plus a model-vs-lifespan pattern labelled as not a prediction.\n"]

    for setting, r in results.items():
        s = r["summary"].reset_index()
        o.append(f"## Setting: `{setting}`\n")
        o.append("How to read: *best_total_miss* = how far the closest balanced flow pattern is from the gene-based "
                 "targets (0 = perfect). *p_miss_lower_than_random* small = the real gene changes fit the network "
                 "better than the same changes dealt to random genes. *n_shift_up/down* = reactions whose mutant range "
                 "does not overlap wild type's (same fit method). *n_robust_shift* = still separate from the whole "
                 "wild-type optimum range.\n")
        o.append(_md(s) + "\n")
        pw = r["pw"]
        cl = pw[pw.claim]
        o.append(f"**Pathway claims** (shuffle q < {C.CLAIM_Q} and at least one reaction shifted the same way): {len(cl)}\n")
        if len(cl):
            o.append(_md(cl[["genotype", "pathway", "name", "n_reactions", "score", "p_shuffle", "q_shuffle",
                             "n_shift_up", "n_shift_down"]]) + "\n")
        top = pw.sort_values("p_shuffle").groupby("genotype").head(3)
        o.append("Strongest pathway signals per genotype (claimed or not):\n")
        o.append(_md(top[["genotype", "name", "score", "p_shuffle", "q_shuffle", "n_shift_up", "n_shift_down", "claim"]]) + "\n")

    gc = res_dir / "goal_comparison.csv"
    if gc.exists():
        o.append("## Does the wild-type goal matter? (Decision 2)\n")
        o.append(_md(pd.read_csv(gc)) + "\n")
        o.append("If the two settings agree on shifted reactions and pathway scores, the goal choice does not drive "
                 "the answer. If they disagree, any claim must say which setting it holds in.\n")

    o.append("## Predictions for real-worm checks (Step 7)\n")
    o.append("Written down at run time, before comparing. Fill `rebuild/data/phenotype_observations.csv` with "
             "measured directions and a citation for each, rerun, and `phenotype_comparison.csv` appears.\n")
    pred = pd.read_csv(res_dir / "phenotype_predictions.csv")
    o.append(_md(pred.drop(columns=["written_at"])) + "\n")

    o.append("## Lifespan: published data (Step 8)\n")
    o.append(_md(lsp.reset_index()[["genotype", "mean_lifespan_change_pct", "relative_mean_lifespan", "source"]]) + "\n")
    if surv is None:
        o.append("No survival counts file yet, so no Gompertz fit. Chen 2013 Table S1 (PMC3904953 supplement) "
                 "likely holds them; see rebuild/README.md for the file format.\n")
    else:
        o.append(_md(surv.reset_index()) + "\n")
    pat = pd.read_csv(res_dir / "lifespan_pattern_NOT_A_PREDICTION.csv")
    o.append("### Model output vs lifespan: a pattern in a few points, NOT a prediction\n")
    o.append("With 4 genotypes, a perfect rank order happens by chance about 1 time in 12 (two-sided). "
             "Read these as descriptions only.\n")
    o.append((_md(pat) if len(pat) else "No metric varied enough to compute.") + "\n")
    (res_dir / "REPORT.md").write_text("\n".join(o), encoding="utf-8")
