"""Run the rebuilt pipeline end to end.

    python rebuild/run.py                 # full run (~1 hour on 12 workers)
    python rebuild/run.py --shuffles 20   # quicker, weaker shuffle test

Writes everything to rebuild/results/. Read results/REPORT.md first.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wormstate import config as C  # noqa: E402
from wormstate import data, expression as E, lifespan as L, network as N, pathways as PW  # noqa: E402

# Things measured in real worms that the model can say something about.
# (reaction, sign): sign converts the reaction's flux direction into the readout
# direction (uptakes are negative fluxes, so sign -1).
READOUTS = {
    "food_uptake": (C.FOOD_UPTAKE, -1),
    "oxygen_uptake": ("EX00007", -1),
    "co2_release": ("EX00011", +1),
    "growth_flux": (C.BIOMASS_DRAIN, +1),
}
STORES = {"tag_c": "fat_storage_TAG_synthesis", "glycogen_c": "glycogen_synthesis", "tre_c": "trehalose_synthesis"}
FLIP = {"up": "down", "down": "up", "overlap": "no clear change"}


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def production(model, fluxes: pd.Series, met_id: str) -> float:
    if met_id not in model.metabolites:
        return np.nan
    met = model.metabolites.get_by_id(met_id)
    return float(sum(max(0.0, r.get_coefficient(met) * fluxes[r.id]) for r in met.reactions))


def empirical_p(real: float, null: np.ndarray, side: str) -> float:
    null = null[np.isfinite(null)]
    if side == "less":
        k = np.sum(null <= real)
    elif side == "greater":
        k = np.sum(null >= real)
    else:
        k = np.sum(np.abs(null) >= abs(real))
    return (k + 1) / (len(null) + 1)


# ---- pass-1 cache: plain JSON, never pickle. Loading a pickle can run code
# hidden in the file (Semgrep: pickles-in-pandas), and JSON holds only data.
def _df(x):
    return x.to_json(orient="split") if isinstance(x, (pd.DataFrame, pd.Series)) else x


def save_cache(path, ref, opt, scales, wt_fit, prelim):
    import json
    blob = {
        "ref": _df(ref), "opt": opt, "scales": scales,
        "wt_fit": {k: _df(v) for k, v in wt_fit.items()},
        "prelim": {mu: {"rr": _df(rr), "targets": t, "fit": {k: _df(v) for k, v in f.items()}, "rng": _df(g)}
                   for mu, (rr, t, f, g) in prelim.items()},
    }
    path.write_text(json.dumps(blob), encoding="utf-8")


def load_cache(path):
    import json
    from io import StringIO
    b = json.loads(path.read_text(encoding="utf-8"))
    frame = lambda s: pd.read_json(StringIO(s), orient="split")
    series = lambda s: pd.read_json(StringIO(s), orient="split", typ="series")
    fit = lambda f: {"best_miss": f["best_miss"], "typical": series(f["typical"]), "max_growth": f["max_growth"]}
    ref = frame(b["ref"])
    prelim = {mu: (frame(v["rr"]), v["targets"], fit(v["fit"]), frame(v["rng"])) for mu, v in b["prelim"].items()}
    return ref, b["opt"], b["scales"], fit(b["wt_fit"]), prelim


def run_setting(setting, model, de_all, ratios_all, wt_amounts, members_all, pw_names, n_shuffles, out):
    out.mkdir(parents=True, exist_ok=True)
    cache = out / "_pass1_cache.json"   # slow part saved, so a later crash doesn't redo it
    if cache.exists():
        log(f"[{setting}] Reusing saved reference + mutant ranges from {cache.name}")
        ref, opt, scales, wt_fit, prelim = load_cache(cache)
    else:
        log(f"[{setting}] Step 3: wild-type reference (pFBA + FVA)")
        ref, opt = N.reference(model, setting)
        # targeted set is the same for every genotype (depends only on measured genes + reference)
        _, scales = N.targets_for(next(iter(ratios_all.values())).ratio, ref)
    active = ref.index[ref.wt_typical.abs() >= C.MIN_REFERENCE_FLUX]
    members = {p: r for p, r in members_all.items() if len(set(r) & set(active)) >= C.MIN_PATHWAY_SIZE}
    log(f"[{setting}] {len(scales)} reactions get targets; {len(members)} pathways scored; WT optimum {opt:.5g}")

    problem = N.FitProblem(model, setting, ref, scales)
    wt_targets = {r: float(ref.wt_typical[r]) for r in scales}

    if not cache.exists():
        log(f"[{setting}] Wild type through the same fit (all ratios = 1)")
        wt_fit = N.fit_mutant(problem, wt_targets)
        wt_rng = problem.ranges()
        ref = ref.join(wt_rng.rename(columns={"mut_min": "wtfit_min", "mut_max": "wtfit_max"}))
        ref["wtfit_typical"] = wt_fit["typical"]
        # Pass 1: fit every mutant and get its ranges (fast parallel FVA, 60 s per LP).
        prelim = {}
        for mu, rr in ratios_all.items():
            log(f"[{setting}] Step 4-5: fit + ranges for {mu}")
            targets, _ = N.targets_for(rr.ratio, ref)
            fit = N.fit_mutant(problem, targets)
            prelim[mu] = (rr, targets, fit, problem.ranges())
        save_cache(cache, ref, opt, scales, wt_fit, prelim)
    wt_growth = wt_fit["max_growth"]

    # Pass 2: re-solve, one LP at a time with a long limit, every range that a
    # claim could rest on (candidate shifts + readout reactions), on both sides.
    readout_rids = [rid for rid, _ in READOUTS.values()]
    cand = {}
    for mu, (rr, targets, fit, rng) in prelim.items():
        s1 = N.separation(ref.wtfit_typical, ref.wtfit_min, ref.wtfit_max, rng)
        s2 = N.separation(ref.wtfit_typical, ref.wt_min, ref.wt_max, rng)
        cand[mu] = sorted(set(s1.index[s1 != "overlap"]) | set(s2.index[s2 != "overlap"]) | set(readout_rids))
    all_cand = sorted(set().union(*cand.values()))
    log(f"[{setting}] Verifying {len(all_cand)} wild-type ranges and {sum(map(len, cand.values()))} mutant ranges")
    problem.set_targets(wt_targets)
    problem.min_miss()
    ref["wtfit_verified"] = True
    for rid in all_cand:
        lo, hi = problem.exact_range(rid)
        ref.loc[rid, ["wtfit_min", "wtfit_max"]] = [lo, hi]
        ref.loc[rid, "wtfit_verified"] = bool(np.isfinite(lo) and np.isfinite(hi))
    ref.to_csv(out / "reference_wild_type.csv")

    summary, pw_tables, readout_rows, fits = {}, [], [], {}
    for mu, (rr, targets, fit, rng) in prelim.items():
        problem.set_targets(targets)
        problem.min_miss()
        rng = rng.copy()
        rng["verified"] = False
        for rid in cand[mu]:
            lo, hi = problem.exact_range(rid)
            rng.loc[rid, ["mut_min", "mut_max"]] = [lo, hi]
            rng.loc[rid, "verified"] = bool(np.isfinite(lo) and np.isfinite(hi) and ref.loc[rid, "wtfit_verified"])
        tab = pd.DataFrame({
            "ratio": rr.ratio.reindex(ref.index), "certainty": rr.certainty.reindex(ref.index),
            "target": pd.Series(targets).reindex(ref.index),
            "wt_typical": ref.wtfit_typical, "wt_min": ref.wtfit_min, "wt_max": ref.wtfit_max,
            "mut_typical": fit["typical"], "mut_min": rng.mut_min, "mut_max": rng.mut_max,
            "wt_opt_min": ref.wt_min, "wt_opt_max": ref.wt_max, "range_verified": rng.verified,
        })
        # A NaN range compares False both ways, so it can never count as a shift;
        # and only verified ranges may count.
        tab["shift"] = N.separation(ref.wtfit_typical, ref.wtfit_min, ref.wtfit_max, rng).where(rng.verified, "overlap")
        tab["robust_shift"] = N.separation(ref.wtfit_typical, ref.wt_min, ref.wt_max, rng).where(rng.verified, "overlap")
        tab["name"] = [model.reactions.get_by_id(r).name for r in tab.index]
        tab.to_csv(out / f"fit_{mu.replace('; ', '_').replace(' ', '_')}.csv")
        fits[mu] = (fit, tab)
        log(f"[{setting}] {mu}: {int((tab['shift'] != 'overlap').sum())} verified shifts "
            f"({int(rng.loc[cand[mu], 'verified'].sum())}/{len(cand[mu])} candidate ranges verified)")

        pws = N.pathway_scores(fit["typical"], ref.assign(wt_typical=ref.wtfit_typical), members)
        summary[mu] = {
            "best_total_miss": fit["best_miss"], "n_targets": len(targets),
            "n_targets_changed": int(sum(abs(rr.ratio[r] - 1) > 1e-9 for r in targets)),
            "growth_capacity_vs_wt": fit["max_growth"] / wt_growth if setting == "adult_biomass" else np.nan,
            "n_shift_up": int((tab["shift"] == "up").sum()), "n_shift_down": int((tab["shift"] == "down").sum()),
            "n_robust_shift": int((tab["robust_shift"] != "overlap").sum()),
        }
        for p, s in pws.items():
            rids = members[p]
            pw_tables.append({"genotype": mu, "pathway": p, "name": pw_names.get(p, p), "n_reactions": len(rids),
                              "score": s, "n_shift_up": int((tab.loc[rids, "shift"] == "up").sum()),
                              "n_shift_down": int((tab.loc[rids, "shift"] == "down").sum())})
        for readout, (rid, sign) in READOUTS.items():
            d = tab.loc[rid, "shift"]
            readout_rows.append({"setting": setting, "genotype": mu, "readout": readout,
                                 "predicted_direction": FLIP[d] if sign < 0 else ("no clear change" if d == "overlap" else d),
                                 "mutant_range": f"[{tab.loc[rid, 'mut_min']:.4g}, {tab.loc[rid, 'mut_max']:.4g}]",
                                 "wild_type_range": f"[{tab.loc[rid, 'wt_min']:.4g}, {tab.loc[rid, 'wt_max']:.4g}]",
                                 "basis": "ranges"})
        for met, readout in STORES.items():
            a, b = production(model, fit["typical"], met), production(model, ref.wtfit_typical, met)
            change = (a - b) / b if b else np.nan
            readout_rows.append({"setting": setting, "genotype": mu, "readout": readout,
                                 "predicted_direction": ("up" if change > 0.05 else "down" if change < -0.05 else "no clear change") if np.isfinite(change) else "not computable",
                                 "mutant_range": f"typical {a:.4g}", "wild_type_range": f"typical {b:.4g}",
                                 "basis": "typical value only (weaker: no range)"})

    log(f"[{setting}] Step 6: shuffle test, {n_shuffles} per genotype")
    t0 = time.time()
    null = N.shuffle_test(setting, ref.assign(wt_typical=ref.wtfit_typical), scales, wt_amounts, members,
                          de_all, n_shuffles)
    log(f"[{setting}] shuffles done in {time.time() - t0:.0f}s")
    for mu, nd in null.items():
        nd.to_csv(out / f"shuffles_{mu.replace('; ', '_').replace(' ', '_')}.csv")
        s = summary[mu]
        s["n_shuffles_failed"] = int(nd.failed.sum())
        s["shuffle_median_miss"] = float(np.nanmedian(nd.best_miss))
        s["p_miss_lower_than_random"] = empirical_p(s["best_total_miss"], nd.best_miss.to_numpy(), "less")
        if setting == "adult_biomass":
            g = nd.max_growth.to_numpy() / wt_growth
            s["shuffle_median_growth_capacity"] = float(np.nanmedian(g))
            s["p_growth_higher_than_random"] = empirical_p(s["growth_capacity_vs_wt"], g, "greater")

    pw = pd.DataFrame(pw_tables)
    pw["p_shuffle"] = [empirical_p(r.score, null[r.genotype][f"pw:{r.pathway}"].to_numpy(), "two-sided")
                       for r in pw.itertuples()]
    pw["q_shuffle"] = np.nan
    for mu, idx in pw.groupby("genotype").groups.items():
        ok = pw.loc[idx, "p_shuffle"].notna() & pw.loc[idx, "score"].notna()
        pw.loc[ok[ok].index, "q_shuffle"] = multipletests(pw.loc[ok[ok].index, "p_shuffle"], method="fdr_bh")[1]
    same_dir = ((pw.score > 0) & (pw.n_shift_up > 0)) | ((pw.score < 0) & (pw.n_shift_down > 0))
    pw["claim"] = (pw.q_shuffle < C.CLAIM_Q) & same_dir
    pw.sort_values(["genotype", "q_shuffle", "p_shuffle"]).to_csv(out / "pathways.csv", index=False)

    summ = pd.DataFrame(summary).T
    summ.index.name = "genotype"
    summ.to_csv(out / "summary.csv")
    return summ, pw, pd.DataFrame(readout_rows), fits


def goal_comparison(results) -> pd.DataFrame:
    """DECISION 2: do the two reference goals give the same answers?"""
    a, b = C.SETTINGS
    rows = []
    for mu in C.MUTANTS:
        ta, tb = results[a]["fits"][mu][1], results[b]["fits"][mu][1]
        sa = set(ta.index[ta["shift"] != "overlap"])
        sb = set(tb.index[tb["shift"] != "overlap"])
        both = sa & sb
        agree = sum(ta.loc[r, "shift"] == tb.loc[r, "shift"] for r in both)
        pa, pb = results[a]["pw"], results[b]["pw"]
        ca = set(pa[(pa.genotype == mu) & pa.claim].pathway)
        cb = set(pb[(pb.genotype == mu) & pb.claim].pathway)
        m = pa[pa.genotype == mu].merge(pb[pb.genotype == mu], on="pathway", suffixes=("_a", "_b"))
        rho = m[["score_a", "score_b"]].corr(method="spearman").iloc[0, 1] if len(m) > 2 else np.nan
        rows.append({"genotype": mu, f"shifted_{a}": len(sa), f"shifted_{b}": len(sb), "shifted_in_both": len(both),
                     "same_direction_in_both": agree,
                     "jaccard_shifted": len(both) / len(sa | sb) if sa | sb else np.nan,
                     f"claimed_pathways_{a}": len(ca), f"claimed_pathways_{b}": len(cb),
                     "claimed_in_both": "; ".join(sorted(ca & cb)),
                     "pathway_score_spearman": rho, "pathways_compared": len(m)})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shuffles", type=int, default=C.N_SHUFFLES)
    ap.add_argument("--settings", nargs="+", default=C.SETTINGS)
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)
    res_dir = C.PATHS["results"]
    res_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().isoformat(timespec="seconds")

    log("Loading model and microarray data")
    model = data.load_model()
    expr, genotypes = data.load_expression(model)
    wt_amounts = E.wild_type_amounts(expr, genotypes)

    log("Steps 1-2: differential expression and reaction ratios")
    de_all, ratios_all = {}, {}
    for mu in C.MUTANTS:
        de = E.differential_expression(expr, genotypes, mu)
        de_all[mu] = de
        ratios_all[mu] = E.reaction_ratios(model, wt_amounts, E.mutant_amounts(wt_amounts, de))
        fn = mu.replace("; ", "_").replace(" ", "_")
        de.to_csv(res_dir / f"genes_{fn}.csv")
        ratios_all[mu].to_csv(res_dir / f"reaction_ratios_{fn}.csv")

    pd.Series({g.id: g.name for g in model.genes}, name="name").rename_axis("gene").to_csv(res_dir / "gene_names.csv")
    members, pw_names = PW.pathway_members(model)
    results = {}
    for setting in args.settings:
        summ, pw, readouts, fits = run_setting(setting, model, de_all, ratios_all, wt_amounts, members,
                                               pw_names, args.shuffles, res_dir / setting)
        results[setting] = {"summary": summ, "pw": pw, "readouts": readouts, "fits": fits}

    # Step 7: predictions written down BEFORE comparing with real worms
    pred = pd.concat([r["readouts"] for r in results.values()])
    pred.insert(0, "written_at", stamp)
    pred.to_csv(res_dir / "phenotype_predictions.csv", index=False)
    obs = pd.read_csv(C.PATHS["phenotype_observations"])
    if len(obs):
        cmp_ = pred.merge(obs, on=["genotype", "readout"], how="inner")
        cmp_["match"] = cmp_.predicted_direction == cmp_.observed_direction
        cmp_.to_csv(res_dir / "phenotype_comparison.csv", index=False)

    if len(results) == 2:
        goal_comparison(results).to_csv(res_dir / "goal_comparison.csv", index=False)

    # Step 8: lifespan from published data + labelled pattern
    lsp = L.published()
    surv = L.fit_all_survival()
    if surv is not None:
        surv.to_csv(res_dir / "gompertz_fits_from_published_counts.csv")
    pat = []
    for setting, r in results.items():
        mm = r["summary"][["best_total_miss", "n_shift_up", "n_shift_down", "growth_capacity_vs_wt"]].astype(float)
        mm.loc[C.REFERENCE_GENOTYPE] = [0.0, 0.0, 0.0, 1.0]
        p = L.pattern(mm, lsp.relative_mean_lifespan)
        p.insert(0, "setting", setting)
        pat.append(p)
    pd.concat(pat).to_csv(res_dir / "lifespan_pattern_NOT_A_PREDICTION.csv", index=False)

    from wormstate import report
    report.write(res_dir, results, lsp, surv, stamp, args.shuffles)
    log(f"Done. Read {res_dir / 'REPORT.md'}")


if __name__ == "__main__":
    main()
