# Rebuilt model (`wormstate`), 2026-11-30

This folder replaces the old `core/` pipeline's science. It follows the method in
`rebuild_notes/MATH_FROM_ZERO.html` Part 11, with the four decisions made on
2026-11-30. The old `core/` and `web/` folders are untouched; the web app still reads
the old results until it is switched over.

**What it claims:** where each mutant's metabolism probably shifts, how sure we are
(ranges), and whether that beats random gene changes (shuffle test).
**What it does not claim:** lifespan. Lifespans are published measurements.

## Run it

```
python rebuild/run.py                 # full run, ~1 hour with 12 workers
python rebuild/run.py --shuffles 20   # quicker, weaker shuffle test
python -m pytest rebuild/tests -q     # checks the code against the toy examples in the math doc
```

Needs `cobra`, `pandas`, `scipy`, `statsmodels`, `numpy` (the solver is GLPK, bundled with cobra).
Then read `rebuild/results/REPORT.md`.

## The eight steps and where they live

| Step | What | Code |
|---|---|---|
| 1 | Clear gene changes: log2FC, Welch t, BH q; ≥1.5-fold and q<0.05 | `wormstate/expression.py` |
| 2 | Reaction ratios from real amounts: AND = smallest, OR = sum, unmeasured genes left out, unclear changes count as no change | `wormstate/expression.py` |
| 3 | Wild-type reference: typical value (pFBA) and ranges (FVA), in two settings | `wormstate/network.py` `reference` |
| 4 | Mutant flows by closest match to targets (target = ratio × wild-type flow), miss measured as a fraction of the wild-type flow | `wormstate/network.py` `FitProblem` |
| 5 | Ranges among tied best fits; a reaction shifts only if mutant and wild-type ranges don't overlap; KEGG pathway groups | `network.py` `separation`, `pathways.py` |
| 6 | Shuffle test: real gene changes dealt to random measured genes, 200×, refit | `network.py` `shuffle_test` |
| 7 | Predictions for measurable traits written down before comparing | `run.py`, `results/phenotype_predictions.csv` |
| 8 | Lifespan from published data; Gompertz fit if survival counts are supplied; labelled pattern | `wormstate/lifespan.py` |

## Decisions (made 2026-11-30)

1. **AND rule with an unmeasured gene:** use the measured parts; the reaction is flagged `certainty = partial`.
2. **Wild-type goal:** both settings are run and compared in `results/goal_comparison.csv`:
   `adult_biomass` (maximize body building with recipe BIO0106: no DNA, storage or collagen) and
   `no_growth` (no body building; the worm eats its full food allowance and stays alive).
3. **Miss:** plain gaps, `|flow − target| / |wild-type flow|`, summed. Ties are kept and shown as ranges.
4. **Lifespan:** published data, plus a model-vs-lifespan pattern labelled "pattern in N points, not a prediction".

## Choices made while building (each one is open to question)

- **Fair comparison for Step 5.** Wild type is put through the *same* closest-match fit with every
  ratio = 1, and its ranges come from that. Comparing against the full wild-type optimum range
  instead made nothing ever separate: that range is very wide (many reactions can swing 0–1000 at
  the same growth). That stricter comparison is still reported as `robust_shift`.
- **Measured but unclear = unchanged.** A measured gene that fails the cutoffs keeps its wild-type
  amount, so its reaction's target equals its wild-type flow. Unmeasured genes give no target at all.
- **Reactions with ~zero wild-type flow get no target** (below 1e-5): ratio × 0 is 0, so the data
  can't speak to them, and dividing by ~0 makes the solver unstable. An upregulated gene therefore
  cannot switch on a reaction that is off in the reference. This is a known limit.
- **Typical mutant value** = among tied best fits, the one closest to wild type (least total change).
- **Tie slack:** a fit within 1% (+1e-6) of the best total miss counts as tied.
- **Pathway score** = net relative change in total flow through the pathway's reactions (typical
  values). A pathway is *claimed* only if its shuffle q < 0.05 **and** at least one of its
  reactions shifts (ranges separate) in the same direction.
- **Pathways** come from KEGG (`data/kegg/`, downloaded 2026-11-30 from rest.kegg.jp) via the
  model's KEGG reaction IDs (1,038 of 2,230 reactions). Global overview maps are excluded.
- **Solver time limit:** GLPK sometimes stalls; each LP gets 60 s and one retry with presolve. A
  shuffle that still fails is counted (`n_shuffles_failed`), not hidden.

## Data you can add

- `data/phenotype_observations.csv`: for Step 7. One row per (genotype, readout) with the
  direction measured in real worms (`up` / `down` / `no clear change`) and a citation.
  Readouts: `food_uptake`, `oxygen_uptake`, `co2_release`, `growth_flux`,
  `fat_storage_TAG_synthesis`, `glycogen_synthesis`, `trehalose_synthesis`.
  Fill it from papers *without looking at the predictions first*, then rerun.
- `data/survival_counts.csv`: for Step 8 Gompertz fits. Columns `genotype, day, at_risk, died`.
  Chen et al. 2013 Table S1 (PMC3904953 supplement) may contain these; it could not be downloaded
  automatically (CAPTCHA).
- `data/published_lifespan.csv` holds the only lifespan numbers printed in the Chen 2013 text:
  mean lifespan +20% (rsks-1), +169% (daf-2), +454% (daf-2 rsks-1) vs N2. The triple mutant's
  suppression has no printed number. Note the lifespan assays and the microarrays may differ
  in conditions (the arrays used FUDR; the paper's lifespan methods text does not mention it).
