"""Tests that the code reproduces the hand-worked examples in
rebuild_notes/MATH_FROM_ZERO.html (Part 8 rules, Part 10 Gompertz, Part 11
toy examples). Run:  python -m pytest rebuild/tests -q
"""

import ast
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from cobra import Metabolite, Model, Reaction

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wormstate import expression as E, lifespan as L, network as N  # noqa: E402


# ---------------------------------------------------------- GPR rules ----
def gpr(text):
    return ast.parse(text, mode="eval").body


def test_and_takes_smallest_measured_part():
    assert E.evaluate_gpr(gpr("a and b"), {"a": 4, "b": 9}) == (4, True)


def test_or_adds_measured_parts():
    assert E.evaluate_gpr(gpr("a or b"), {"a": 4, "b": 9}) == (13, True)


def test_unmeasured_gene_left_out_and_flagged():  # Decision 1
    assert E.evaluate_gpr(gpr("a and b"), {"a": 4}) == (4, False)
    assert E.evaluate_gpr(gpr("a or b"), {"a": 4}) == (4, False)
    assert E.evaluate_gpr(gpr("a and b"), {"a": 4}, and_rule="skip") == (None, False)


def test_nothing_measured_gives_no_level():
    assert E.evaluate_gpr(gpr("a or b"), {}) == (None, False)


def test_unclear_gene_change_keeps_wild_type_amount():
    wt = pd.Series({"a": 100.0, "b": 100.0})
    de = pd.DataFrame({"log2fc": [-1.0, -1.0], "clear_change": [True, False]}, index=["a", "b"])
    assert E.mutant_amounts(wt, de).tolist() == [50.0, 100.0]


# ------------------------------------------------- toy worm (Part 11) ----
def toy_worm():
    """v1 food -> A ; v2: A -> B (build body) ; v3: A -> C (stay alive)
    v4: B -> out ; v5: C -> out.  Food <= 10, staying alive >= 2."""
    m = Model("toy")
    A, B, Cm = Metabolite("A"), Metabolite("B"), Metabolite("C")
    rx = {i: Reaction(f"v{i}") for i in range(1, 6)}
    rx[1].add_metabolites({A: 1}); rx[1].bounds = (0, 10)
    rx[2].add_metabolites({A: -1, B: 1}); rx[2].bounds = (0, 1000)
    rx[3].add_metabolites({A: -1, Cm: 1}); rx[3].bounds = (0, 1000)
    rx[4].add_metabolites({B: -1}); rx[4].bounds = (0, 1000)
    rx[5].add_metabolites({Cm: -1}); rx[5].bounds = (2, 1000)
    m.add_reactions(list(rx.values()))
    m.objective = "v4"
    ref = pd.DataFrame({"wt_typical": {"v1": 10.0, "v2": 8.0, "v3": 2.0, "v4": 8.0, "v5": 2.0}})
    return m, ref


def fit(targets_by_ratio):
    m, ref = toy_worm()
    ratios = pd.Series(targets_by_ratio)
    targets, scales = N.targets_for(ratios, ref)
    p = N.FitProblem(None, "toy", ref, scales, env=m)
    res = N.fit_mutant(p, targets)
    return p, res


def test_toy_example_1_targets_agree():
    p, res = fit({"v2": 0.5, "v3": 1.0})
    assert res["best_miss"] == pytest.approx(0, abs=1e-9)
    f = res["typical"]
    assert f["v2"] == pytest.approx(4, abs=1e-3) and f["v3"] == pytest.approx(2, abs=1e-3) and f["v1"] == pytest.approx(6, abs=1e-3)


def test_toy_example_2_targets_fight_and_give_a_range():
    # doc: plain gaps give total miss 4 (ordinary units) for any v2 in [4, 8];
    # as fractions of the wild-type flow (8) that is 4/8 = 0.5
    p, res = fit({"v2": 0.5, "v4": 1.0})
    assert res["best_miss"] == pytest.approx(0.5)
    rng = p.ranges(processes=1)
    lo, hi = rng.loc["v2", "mut_min"], rng.loc["v2", "mut_max"]
    assert lo == pytest.approx(4, abs=0.05) and hi == pytest.approx(8, abs=0.05)


def test_wild_type_refit_to_itself_has_zero_miss():
    p, res = fit({"v2": 1.0, "v3": 1.0})
    assert res["best_miss"] == pytest.approx(0, abs=1e-9)


def test_separation():
    wt_typ = pd.Series({"x": 7.0, "y": 4.0})
    lo, hi = pd.Series({"x": 6.0, "y": 0.0}), pd.Series({"x": 8.0, "y": 8.0})
    mut = pd.DataFrame({"mut_min": {"x": 2.0, "y": 1.0}, "mut_max": {"x": 3.0, "y": 7.0}})
    s = N.separation(wt_typ, lo, hi, mut)
    assert s["x"] == "down" and s["y"] == "overlap"  # doc Step 5 examples


# --------------------------------------------------- Gompertz (Part 10) ----
def test_gompertz_table_from_doc():
    assert L.gompertz_survival(20, 0.01, 0.1) == pytest.approx(0.528, abs=1e-3)
    assert L.gompertz_survival(10, 0.01, 0.1) == pytest.approx(0.842, abs=1e-3)


def test_gompertz_fit_recovers_known_curve():
    B, Cr, n0 = 0.01, 0.1, 100000
    days = np.arange(2, 62, 2.0)
    s = L.gompertz_survival(np.concatenate([[0], days]), B, Cr) * n0
    at_risk, died = s[:-1], s[:-1] - s[1:]
    f = L.fit_gompertz(days, at_risk, died)
    assert f["B"] == pytest.approx(B, rel=0.02) and f["C"] == pytest.approx(Cr, rel=0.02)
    assert f["median_days"] == pytest.approx(20.7, abs=0.1)  # doc: median 20.7
