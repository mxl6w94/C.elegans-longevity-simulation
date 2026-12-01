"""Steps 3-6: reference worm, closest-match fit, ranges, shuffle test.

Plain-words map of the math (see rebuild_notes/MATH_FROM_ZERO.html, Part 11):

  Step 3  Wild-type reference. For each setting (DECISION 2) find the normal
          worm's flows: one typical value (pFBA: least total flow among the
          best solutions) and a range per reaction (FVA).
  Step 4  Mutant fit. target_i = ratio_i x wild-type typical flow_i.
          Find flows v with  S.v = 0  and the model's real limits, that make
             total miss = sum_i |v_i - target_i| / |wild-type flow_i|
          as small as possible (DECISION 3: plain gaps, as fractions).
          Ties: every v whose total miss is within a 1% slack of the best
          is an equally good answer. Their spread is the mutant's range.
          Typical mutant value: among the tied answers, the one that changes
          the least from the wild-type flows (smallest sum |v - wt|).
  Step 5  A reaction "shifts" only if the mutant range and the wild-type
          range do not overlap.
  Step 6  Shuffle test: give the real gene changes to random measured genes,
          refit, and see whether the real result stands out.
"""

from __future__ import annotations

import logging
import warnings

import numpy as np
import pandas as pd
from cobra.flux_analysis import flux_variability_analysis, pfba
from optlang.symbolics import Zero

from . import config as C


# ---------------------------------------------------------------- Step 3 --
def environment(model, setting: str):
    """The worm's conditions for a setting. Used for both wild type and mutants."""
    m = model.copy()
    if setting == "adult_biomass":
        for rid in C.ASSEMBLY_RECIPES:
            if rid != C.ADULT_RECIPE:
                m.reactions.get_by_id(rid).bounds = (0.0, 0.0)
        m.objective = C.BIOMASS_DRAIN
        m.objective_direction = "max"
    elif setting == "no_growth":
        m.reactions.get_by_id(C.BIOMASS_DRAIN).bounds = (0.0, 0.0)
        m.objective = C.BIOMASS_DRAIN  # fixed at 0: no growth goal
    else:
        raise ValueError(setting)
    return m


def reference(model, setting: str, processes: int = C.N_WORKERS) -> tuple[pd.DataFrame, float]:
    """Wild-type typical flows (pFBA) and ranges (FVA at the optimum).

    In no_growth the normal worm eats its full food allowance (fixed at the
    model's limit), so it cannot trivially "solve" the problem by eating
    nothing.
    """
    m = environment(model, setting)
    if setting == "no_growth":
        food = m.reactions.get_by_id(C.FOOD_UPTAKE)
        food.bounds = (food.lower_bound, food.lower_bound)
    opt = m.slim_optimize(error_value=np.nan)
    if not np.isfinite(opt):
        raise RuntimeError(f"Wild-type reference infeasible in setting {setting}")
    typ = pfba(m).fluxes
    fva = flux_variability_analysis(m, fraction_of_optimum=1.0 - 1e-6, processes=processes)
    ref = pd.DataFrame({"wt_typical": typ, "wt_min": fva["minimum"], "wt_max": fva["maximum"]})
    return ref, opt


def targets_for(ratios: pd.Series, ref: pd.DataFrame) -> tuple[dict, dict]:
    """Targets and scales for reactions that have a ratio and real wild-type flow."""
    wt = ref.wt_typical
    use = ratios.dropna().index.intersection(wt.index[wt.abs() >= C.MIN_REFERENCE_FLUX])
    targets = {r: float(ratios[r] * wt[r]) for r in use}
    if C.MISS_NORM == "relative":
        scales = {r: float(abs(wt[r])) for r in use}
    else:
        scales = {r: 1.0 for r in use}
    return targets, scales


# ---------------------------------------------------------------- Step 4 --
class FitProblem:
    """One linear program, reused for many sets of targets.

    The targeted reaction set and scales are fixed per setting (they depend
    only on which genes were measured and on the wild-type flows), so a
    shuffle only changes the constraint bounds that hold the target values.
    """

    def __init__(self, model, setting: str, ref: pd.DataFrame, scales: dict, env=None):
        self.setting = setting
        self.m = env if env is not None else environment(model, setting)
        m, prob = self.m, self.m.problem
        self.rids = list(scales)
        self.scales = dict(scales)
        self.miss_up, self.miss_dn, miss_vars = {}, {}, []
        for rid in self.rids:
            v = m.reactions.get_by_id(rid).flux_expression
            s = scales[rid]
            e = prob.Variable(f"miss_{rid}", lb=0)
            up = prob.Constraint(e - v / s, lb=0, name=f"missup_{rid}")  # e >= (v - t)/s
            dn = prob.Constraint(e + v / s, lb=0, name=f"missdn_{rid}")  # e >= (t - v)/s
            self.miss_up[rid], self.miss_dn[rid] = up, dn
            miss_vars.append(e)
            m.add_cons_vars([e, up, dn])
        self.miss_vars = miss_vars
        # tie-break: least change from the wild-type typical flows
        wt = ref.wt_typical
        dev_vars = []
        for r in m.reactions:
            d = prob.Variable(f"dev_{r.id}", lb=0)
            w = float(wt[r.id])
            c1 = prob.Constraint(d - r.flux_expression, lb=-w, name=f"devup_{r.id}")
            c2 = prob.Constraint(d + r.flux_expression, lb=w, name=f"devdn_{r.id}")
            dev_vars.append(d)
            m.add_cons_vars([d, c1, c2])
        self.dev_vars = dev_vars
        self.cap = prob.Constraint(Zero, ub=None, name="miss_cap")
        m.add_cons_vars([self.cap])
        m.solver.update()
        self.cap.set_linear_coefficients({e: 1 for e in miss_vars})

    def _objective(self, coefs: dict, direction: str):
        self.m.objective = self.m.problem.Objective(Zero, direction=direction)
        self.m.solver.objective.set_linear_coefficients(coefs)

    def set_targets(self, targets: dict):
        for rid in self.rids:
            t = targets[rid] / self.scales[rid]
            self.miss_up[rid].lb = -t
            self.miss_dn[rid].lb = t

    def _solve(self) -> float:
        """Solve with a time limit; retry once with GLPK's presolver if stuck."""
        cfg = self.m.solver.configuration
        cfg.timeout = C.LP_TIMEOUT_S
        val = self.m.slim_optimize(error_value=np.nan)
        if not np.isfinite(val):
            cfg.presolve = True
            try:
                val = self.m.slim_optimize(error_value=np.nan)
            finally:
                cfg.presolve = False
        return val

    def min_miss(self) -> float:
        self.cap.ub = None
        self._objective({e: 1 for e in self.miss_vars}, "min")
        val = self._solve()
        if not np.isfinite(val):
            raise RuntimeError("closest-match fit failed (infeasible or timed out)")
        self.best_miss = val
        self.cap.ub = val * (1 + C.MISS_SLACK_REL) + C.MISS_SLACK_ABS
        return val

    def typical(self) -> pd.Series:
        self._objective({d: 1 for d in self.dev_vars}, "min")
        if not np.isfinite(self._solve()):
            raise RuntimeError("typical-value step failed (timed out)")
        return pd.Series({r.id: r.flux for r in self.m.reactions})

    def max_growth(self) -> float:
        if self.setting != "adult_biomass":
            return np.nan
        rxn = self.m.reactions.get_by_id(C.BIOMASS_DRAIN)
        self._objective({rxn.forward_variable: 1, rxn.reverse_variable: -1}, "max")
        return self._solve()

    def exact_range(self, rid: str, timeout: int = C.VERIFY_TIMEOUT_S) -> tuple[float, float]:
        """Re-solve one reaction's min and max with a long time limit.

        cobra's FVA only warns when an LP hits the time limit and keeps the
        unfinished value, which makes a range look narrower than it is. Any
        range used for a claim is re-checked here; NaN means "could not be
        solved to optimality" and the reaction is then never claimed.
        """
        rxn = self.m.reactions.get_by_id(rid)
        cfg = self.m.solver.configuration
        out = []
        for direction in ("min", "max"):
            self._objective({rxn.forward_variable: 1, rxn.reverse_variable: -1}, direction)
            cfg.timeout = timeout
            val = self.m.slim_optimize(error_value=np.nan)
            if self.m.solver.status != "optimal":
                cfg.presolve = True
                try:
                    val = self.m.slim_optimize(error_value=np.nan)
                finally:
                    cfg.presolve = False
            out.append(val if self.m.solver.status == "optimal" else np.nan)
        cfg.timeout = C.LP_TIMEOUT_S
        return out[0], out[1]

    def ranges(self, processes: int = C.N_WORKERS) -> pd.DataFrame:
        """Mutant range for every reaction among the tied best fits."""
        self._objective({}, "max")
        fva = flux_variability_analysis(self.m, fraction_of_optimum=0.0, processes=processes)
        return fva.rename(columns={"minimum": "mut_min", "maximum": "mut_max"})


def fit_mutant(problem: FitProblem, targets: dict) -> dict:
    problem.set_targets(targets)
    best = problem.min_miss()
    typ = problem.typical()
    growth = problem.max_growth()
    return {"best_miss": best, "typical": typ, "max_growth": growth}


# ---------------------------------------------------------------- Step 5 --
def separation(wt_typ: pd.Series, wt_lo: pd.Series, wt_hi: pd.Series, mut: pd.DataFrame) -> pd.Series:
    """'up' / 'down' if mutant and wild-type ranges do not overlap, else 'overlap'.

    The fair comparison (used for claims) puts wild type through the SAME
    closest-match fit with every ratio = 1, so both sides are found the same
    way and only the expression data differ. Comparing against the full
    wild-type optimum range instead is a stricter "robust" check.
    """
    tol = np.maximum(C.SEPARATION_TOL_ABS, C.SEPARATION_TOL_REL * wt_typ.abs())
    up = mut.mut_min > wt_hi + tol
    down = mut.mut_max < wt_lo - tol
    out = pd.Series("overlap", index=wt_typ.index)
    out[up] = "up"
    out[down] = "down"
    return out


def pathway_scores(fluxes: pd.Series, ref: pd.DataFrame, members: dict[str, list[str]]) -> pd.Series:
    """Net relative change in throughput of each pathway (typical values).

    score = (sum |mutant flow| - sum |wild-type flow|) / sum |wild-type flow|
    over the pathway's reactions. +0.2 means 20% more total flow.
    """
    a, w = fluxes.abs(), ref.wt_typical.abs()
    out = {}
    for p, rids in members.items():
        den = w[rids].sum()
        out[p] = (a[rids].sum() - den) / den if den > 0 else np.nan
    return pd.Series(out)


# ---------------------------------------------------------------- Step 6 --
_W: dict = {}


def _worker_init(setting, ref, scales, wt_amounts, members):
    logging.disable(logging.CRITICAL)
    warnings.filterwarnings("ignore")
    from . import data
    model = data.load_model()
    _W.update(model=model, ref=ref, members=members, wt_amounts=wt_amounts,
              problem=FitProblem(model, setting, ref, scales))


def _worker_shuffles(de: pd.DataFrame, seeds: list[int]) -> list[dict]:
    from . import expression as E
    out = []
    for seed in seeds:
        rng = np.random.default_rng(seed)
        perm = rng.permutation(len(de))
        sh = pd.DataFrame(de[["log2fc", "clear_change"]].to_numpy()[perm], index=de.index,
                          columns=["log2fc", "clear_change"])
        sh["log2fc"] = sh.log2fc.astype(float)
        sh["clear_change"] = sh.clear_change.astype(bool)
        ratios = E.reaction_ratios(_W["model"], _W["wt_amounts"], E.mutant_amounts(_W["wt_amounts"], sh)).ratio
        targets, _ = targets_for(ratios, _W["ref"])
        try:
            r = fit_mutant(_W["problem"], targets)
        except RuntimeError:
            out.append({"seed": seed, "best_miss": np.nan, "max_growth": np.nan, "failed": True})
            continue
        out.append({"seed": seed, "best_miss": r["best_miss"], "max_growth": r["max_growth"], "failed": False,
                    **pathway_scores(r["typical"], _W["ref"], _W["members"]).add_prefix("pw:").to_dict()})
    return out


def shuffle_test(setting, ref, scales, wt_amounts, members, de_by_mutant: dict, n: int,
                 processes: int = C.N_WORKERS) -> dict[str, pd.DataFrame]:
    from concurrent.futures import ProcessPoolExecutor
    results = {mu: [] for mu in de_by_mutant}
    with ProcessPoolExecutor(processes, initializer=_worker_init,
                             initargs=(setting, ref, scales, wt_amounts, members)) as ex:
        futs = []
        for k, (mu, de) in enumerate(de_by_mutant.items()):
            seeds = [C.SHUFFLE_SEED * 100000 + k * 10000 + i for i in range(n)]
            chunks = [seeds[i::processes] for i in range(processes)]
            futs += [(mu, ex.submit(_worker_shuffles, de, ch)) for ch in chunks if ch]
        for mu, f in futs:
            results[mu] += f.result()
    return {mu: pd.DataFrame(v).set_index("seed").sort_index() for mu, v in results.items()}
