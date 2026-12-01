"""Steps 1 and 2: which genes changed, and what that means for each reaction.

Step 1 (kept from the old pipeline): per gene, log2 fold change, Welch
t-test, Benjamini-Hochberg q-value. A gene is a "clear change" when it
passes both cutoffs.

Step 2 (new): reaction levels are computed from real amounts, not scores.
  * gene amount = 2 ** (mean log2 brightness in that genotype)
  * a gene that did NOT clearly change keeps its wild-type amount in the
    mutant, so only clear changes can move a reaction
  * AND (all parts needed)  -> smallest measured part
  * OR  (separate machines) -> sum of measured parts
  * unmeasured genes are left out, never treated as "unchanged"
  * reaction ratio = mutant level / wild-type level
  * certainty: "full" (all genes measured), "partial" (some unmeasured;
    DECISION 1), "none" (no gene measured -> no ratio, no target)
"""

from __future__ import annotations

import ast

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from . import config as C


def differential_expression(expr: pd.DataFrame, genotypes: pd.Series, mutant: str) -> pd.DataFrame:
    wt = expr.loc[:, genotypes == C.REFERENCE_GENOTYPE]
    mu = expr.loc[:, genotypes == mutant]
    lfc = mu.mean(axis=1) - wt.mean(axis=1)
    t, p = stats.ttest_ind(mu, wt, axis=1, equal_var=False)
    q = multipletests(p, method="fdr_bh")[1]
    out = pd.DataFrame({"log2fc": lfc, "t": t, "p": p, "q": q}, index=expr.index)
    out["clear_change"] = (out.log2fc.abs() >= C.LOG2FC_THRESHOLD) & (out.q < C.QVALUE_THRESHOLD)
    return out


def wild_type_amounts(expr: pd.DataFrame, genotypes: pd.Series) -> pd.Series:
    return 2.0 ** expr.loc[:, genotypes == C.REFERENCE_GENOTYPE].mean(axis=1)


def mutant_amounts(wt_amounts: pd.Series, de: pd.DataFrame) -> pd.Series:
    """Wild-type amount, times the fold change only where the change is clear."""
    factor = np.where(de.clear_change, 2.0 ** de.log2fc, 1.0)
    return wt_amounts * pd.Series(factor, index=de.index)


def evaluate_gpr(node, amounts: dict[str, float], and_rule: str = C.AND_WITH_UNMEASURED):
    """Return (level or None, all_measured: bool) for a GPR syntax tree."""
    if isinstance(node, ast.Name):
        v = amounts.get(node.id)
        return v, v is not None
    if isinstance(node, ast.BoolOp):
        parts = [evaluate_gpr(v, amounts, and_rule) for v in node.values]
        vals = [p[0] for p in parts if p[0] is not None]
        full = all(p[1] for p in parts)
        if not vals:
            return None, False
        if isinstance(node.op, ast.And):
            if and_rule == "skip" and not full:
                return None, False
            return min(vals), full
        return sum(vals), full
    raise ValueError(f"Unexpected GPR node {ast.dump(node)}")


def gpr_tree(reaction):
    body = getattr(reaction.gpr, "body", None)
    if body is None or (isinstance(body, list) and not body):
        return None
    return body


def reaction_ratios(model, wt_amounts: pd.Series, mut_amounts: pd.Series) -> pd.DataFrame:
    wt_d, mu_d = wt_amounts.to_dict(), mut_amounts.to_dict()
    rows = {}
    for r in model.reactions:
        tree = gpr_tree(r)
        if tree is None:
            continue
        wt_level, full = evaluate_gpr(tree, wt_d)
        mu_level, _ = evaluate_gpr(tree, mu_d)
        n_genes = len(r.genes)
        n_meas = sum(g.id in wt_d for g in r.genes)
        if wt_level is None or wt_level <= 0:
            rows[r.id] = dict(ratio=np.nan, certainty="none", n_genes=n_genes, n_measured=n_meas)
        else:
            rows[r.id] = dict(ratio=mu_level / wt_level, certainty="full" if full else "partial",
                              n_genes=n_genes, n_measured=n_meas)
    return pd.DataFrame.from_dict(rows, orient="index")
