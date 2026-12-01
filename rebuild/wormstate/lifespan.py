"""Step 8: lifespan from published data, never from the model.

Two inputs, both in rebuild/data/:

published_lifespan.csv  Percent change in MEAN lifespan vs wild type, as
    printed in Chen et al. 2013 (PMC3904953 author manuscript). These are
    the only lifespan numbers we could read; no days, no n.

survival_counts.csv     OPTIONAL. Per-interval survival counts (Chen 2013
    Table S1 or Figure 1A raw data, if you obtain it). Columns:
        genotype, day, at_risk, died
    where at_risk = alive at the start of the interval ending at `day`
    (censored/lost worms already removed). If present, a Gompertz curve
    is fitted per genotype, giving real B and C in real days.

DECISION 4: besides showing the data, we show whether any model output lines
up with lifespan across genotypes, always labelled as a pattern in a handful
of points, not a prediction.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize, stats

from . import config as C

PATTERN_LABEL = "PATTERN IN {n} POINTS - NOT A PREDICTION"


def published() -> pd.DataFrame:
    df = pd.read_csv(C.PATHS["published_lifespan"])
    df["relative_mean_lifespan"] = 1 + df.mean_lifespan_change_pct / 100
    return df.set_index("genotype")


def gompertz_survival(t, B, Cr):
    return np.exp(-(B / Cr) * (np.exp(Cr * t) - 1))


def fit_gompertz(day: np.ndarray, at_risk: np.ndarray, died: np.ndarray) -> dict:
    """Maximum-likelihood Gompertz fit to interval survival counts."""
    order = np.argsort(day)
    day, at_risk, died = day[order], at_risk[order], died[order]
    start = np.concatenate([[0.0], day[:-1]])

    def nll(params):
        B, Cr = np.exp(params)
        cum = lambda t: (B / Cr) * (np.exp(Cr * t) - 1)
        h = np.clip(cum(day) - cum(start), 1e-300, None)  # interval hazard
        p_die = -np.expm1(-h)
        return -(np.sum(died * np.log(np.clip(p_die, 1e-300, None))) - np.sum((at_risk - died) * h))

    res = optimize.minimize(nll, x0=np.log([0.01, 0.1]), method="Nelder-Mead")
    B, Cr = np.exp(res.x)
    median = np.log(1 + Cr * np.log(2) / B) / Cr
    return {"B": B, "C": Cr, "median_days": median, "converged": bool(res.success)}


def fit_all_survival() -> pd.DataFrame | None:
    path = C.PATHS["survival_counts"]
    if not path.exists():
        return None
    df = pd.read_csv(path)
    rows = {g: fit_gompertz(d.day.to_numpy(float), d.at_risk.to_numpy(float), d.died.to_numpy(float))
            for g, d in df.groupby("genotype")}
    return pd.DataFrame.from_dict(rows, orient="index")


def pattern(model_metrics: pd.DataFrame, lifespan: pd.Series) -> pd.DataFrame:
    """Spearman rank correlation of each model metric with lifespan, labelled."""
    common = model_metrics.index.intersection(lifespan.dropna().index)
    rows = []
    for col in model_metrics.columns:
        x, y = model_metrics.loc[common, col].astype(float), lifespan[common].astype(float)
        ok = x.notna() & y.notna()
        if ok.sum() < 3 or x[ok].nunique() < 2:
            continue
        rho, p = stats.spearmanr(x[ok], y[ok])
        rows.append({"model_metric": col, "n_genotypes": int(ok.sum()), "spearman_rho": rho, "p_value": p,
                     "label": PATTERN_LABEL.format(n=int(ok.sum()))})
    return pd.DataFrame(rows)
