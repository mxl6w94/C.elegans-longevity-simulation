# Rebuild notes: context and conversation record

Written 12 November 2026. This folder holds everything needed to pick the rebuild back up, by you or by an AI assistant in a new session.

**Before pushing to GitHub:** the repo is public. Read through this folder first and decide what you want published. Nothing here has been committed.

## What is in this folder

| File | What it is |
|---|---|
| `MATH_FROM_ZERO.html` | The step-by-step math explanation. Open it in a browser (double-click). |
| `CONTEXT_AND_CONVERSATION.md` | This file: where things stand, what was found, what was said. |
| `experiments/exp1.py`, `exp1.out` | Test script and output: model facts, ties, which limits bind, FBA vs pFBA. |
| `experiments/exp2.py`, `exp2.out` | Test script and output: per-mutant table, "no evidence" control, shuffle test. |

The experiment scripts read the repo and change nothing in it. They need `cobra`, `pandas`, `scipy` and `statsmodels`, and take the repo path as their one argument. `exp1.py` takes several minutes because it computes flux ranges on one processor.

This is a written record, not a word-for-word transcript. Your messages are quoted as you typed them; the assistants' replies are summarized. Claude Code keeps raw session transcripts under `C:\Users\micha\.claude\projects\C--windows-system32\`.

## Where things stand

1. Done: independent review of the old simulator (findings below).
2. Done: math explanation written (`MATH_FROM_ZERO.html`).
3. Done (2026-11-30): the four design decisions (see "Decisions made" below).
4. Done (2026-11-30): new method built in `rebuild/` (package `wormstate`). See `rebuild/README.md`; results in `rebuild/results/REPORT.md`.
5. Next: fill `rebuild/data/phenotype_observations.csv` from papers (Step 7), try to get Chen 2013 Table S1 survival counts (Step 8), switch the web app to the new results, then retire `core/`.
6. Later: GitHub.

`core/` and `web/` are still unchanged; the web app still shows the old results.

## What the project is

- Data: GEO series GSE52340 (Chen et al. 2013, *Cell Reports*, PubMed 24332851). 47 NimbleGen microarrays (platform GPL17925): wild type 9, *rsks-1* 9, *daf-2* 9, *daf-2 rsks-1* 10, *daf-16; daf-2 rsks-1* 10.
- All samples are biological replicates on one protocol: grown at 15 °C to late L4, then 25 °C with FUDR for 48 hours. So they are sterile day-2 adults, all the same age.
- GEO labels: wild type "normal lifespan"; *rsks-1*, *daf-2* and the double "long-lived"; the triple "short-lived".
- Model: iCEL1314 (Yilmaz & Walhout 2016): 2,230 reactions, 1,533 metabolites, 1,314 genes. 787 genes are measured on the array.
- Old pipeline (`core/src/fluxworm/`): Welch t-test and Benjamini–Hochberg per gene → gene score = clip(2^log2FC, 0.1, 10) → reaction score by GPR (AND = min, OR = max, unmeasured gene = 1.0) → new bound = reference capacity × score, where reference capacity = largest |flux| from wild-type FVA at 90% of optimum → FBA maximizing biomass (BIO0010) → "aging proxy" Z → Gompertz curve.
- Web app (`web/app.py`): shows median and mean "lifespan", growth % and survival curves from the stored results. It only offers the five genotypes that have data.

## Review findings

All measured on the stored results or with the scripts in `experiments/`.

| # | Finding | Evidence |
|---|---|---|
| 1 | The predicted lifespan gain is about 0.07%; real double mutants live several times longer. | Proxy median 20.708 (wild type) vs 20.723 (double mutant), from `core/results/survival_curves_illustrative.csv`. |
| 2 | The lifespan formula was tuned to the known answer. | `survival_model.py` docstring: the `(2 − ratio)` sign was chosen after the first version ranked mutants the wrong way. |
| 3 | The lipid-flux number that drives the survival curves is solver noise. | Same constraints give ratio 1.000 (stored run) or 0.933 (fresh solve). Wild-type optimum leaves 311 reactions free to vary. pFBA does not make it unique. |
| 4 | The whole growth effect comes from two reactions. | *daf-2* growth ratio 0.99883. Only RC00893 (cysteine dioxygenase, score 0.60) and RC02665 (3-hydroxyanthranilate 3,4-dioxygenase, score 0.30) sit at their new bound. |
| 5 | Every gene-linked reaction is clamped, with or without evidence. | 1,011 of 1,094 GPR reactions have tightened bounds even when every gene score is 1; 294 are set to 1e-6. |
| 6 | Downregulation is masked and upregulation cannot act. | *rsks-1*: 15 genes down, 25 up → 0 reactions down, 50 up → identical to wild type. |
| 7 | Real gene changes spare growth far more than random ones. | 200 shuffles of *daf-2*'s scores across measured genes: median growth ratio 0.37 (range 0.10–0.60) vs 0.9988 real. Same pattern for the double mutant. Not yet explained. |
| 8 | The statistics are not underpowered. | 336–538 of 787 genes have q < 0.05; the 1.5-fold cutoff is what narrows the list to 40–179. |
| 9 | Maximizing growth is poorly justified for these samples. | Sterile adults. Growth is limited only by bacterial uptake (EXC0050, −0.1) and maintenance ATP (RCC0005, 1). The model also has biomass variants BIO0100–BIO0107. |
| 10 | "Lipid" reactions were picked by keyword. | 45 reactions whose names contain "fatty acid" or "lipid"; the model file has no pathway annotations. |

Corrections to the first assistant's preliminary list: there is no age confound (all samples are one age); switching to limma is low priority; pFBA alone does not fix finding 3; the web app does not let users pick arbitrary genes (that is only in the README's feature list).

Not yet verified: exact lifespan figures from Chen et al. 2013; whether published work links RC02665's enzyme (the kynurenine pathway) to lifespan; a line-by-line comparison of the proposed method with the ΔFBA paper (Ravi & Gunawan 2021).

## The proposed new method

Full explanation with worked examples is in Part 11 of `MATH_FROM_ZERO.html`. In short:

1. Differential expression as before (log2 fold change, Welch t, BH q-value, both cutoffs).
2. Reaction ratios from absolute expression: AND = min, OR = sum, mutant ÷ wild type. Unmeasured genes are left out, not treated as unchanged. Reactions with no measured genes get no ratio and no constraint.
3. Wild-type reference described by flux ranges (FVA) plus a pFBA typical value.
4. Mutant flows found by closest match: satisfy mass balance and real limits while minimizing the total miss from target = wild-type flow × ratio. No growth objective needed for the mutant.
5. Report ranges; only claim shifts where mutant and wild-type ranges separate. Group reactions by proper pathway annotations.
6. Shuffle test for every claim.
7. Compare with independently measured phenotypes (fat storage, oxygen use, body size, pathways reported in the paper), with predictions written down first. Hold out one genotype if possible.
8. Lifespan from published survival data, fitted with Gompertz and shown as data.

### Decisions made (2026-11-30; all four were the recommended options)

1. AND rule with an unmeasured part: use the measured parts, flag "partial".
2. Wild-type goal: run both (adult biomass recipe BIO0106, and no growth goal) and report whether it matters.
3. Miss: plain gaps, as fractions of the wild-type flow; ties as ranges.
4. Lifespan: published data plus a labelled pattern, not a prediction.

Original wording of the questions:

1. AND rule with an unmeasured part: use the measured parts only, or skip the reaction?
2. Goal for the wild-type reference: an adult-appropriate biomass variant, or no growth goal at all?
3. How to measure the miss: plain gaps with ranges, or squared gaps; ordinary units or ratios?
4. Lifespan: stop at showing published data, or also show any pattern between model output and lifespan across the five genotypes, clearly labelled?

## Conversation record

**You:**
> cool. please take a look at the c. elegans simulator github. please examine its mathmatical and biological validity, critique it, and then suggest improvements. after that create a document designed to explain everything about the project to me. assume i know nothing, and im starting at biology. focus on explaing the math and biology, and how we can base our results in reality. i need to be able to explain this to a proffesor of biology. this is a planning step, so take my prompt and make a plan that makes sense to you before we continue. im open to suggestions.

**Claude (Opus 5.5):** Read the repo and the science modules. Listed seven likely problems (circular lifespan proxy, tiny effects, non-unique FBA solutions, upregulation having no effect, the growth objective, statistics, keyword tagging). Proposed three phases: validity review, ranked improvements, explainer document. Asked three questions: document format, whether to implement fixes, and math level.

**You:**
> id like  Fable 5.2 to take a look. an you formulate a prompt and guide for them and save it so they see it when i switch?

**Claude (Opus 5.5):** Saved a handoff brief to assistant memory and gave you a one-line prompt to paste after switching.

**You** (after switching model):
> Read the C. elegans review handoff in memory and do the task it describes: independently review the simulator and critique Opus's plan, then give me your revised plan.

**Claude (Fable 5.2):** Checked the dataset's sample design, then ran two experiments on a scratch copy. Reported the findings in the table above. Disagreed with the first plan on four points and proposed a new order: reframe the claim, fix the method, validate against measurable phenotypes, write the explainer last. Asked about reframing, the date of the professor meeting, document format and math level.

**You:**
> start the math from 0, i want every small detailed explained step by step i want to understand the math pefore we impliment it. have explanations written like im a kid. after i understand it, we will rip up everything and reimplimet the new, more accurate method. save the explanation to a local file on this pc, we will deal with github later. save this conversation and context in the new file. find the local c. elegans project on this pc, and save it in there, along with whatever context you need. thanks for helping me.

**Claude (Fable 5.2):** Created this folder, wrote `MATH_FROM_ZERO.html` and this file, and copied in the experiment scripts and outputs.

### Your decisions so far

- Math starts from zero, explained in small steps, in very plain language.
- You want to understand the math before anything is implemented.
- After that, the old method is replaced with a new one, not patched.
- Files are saved locally; GitHub comes later.

### Still unanswered

- When you meet the professor.
- The four design decisions above.
- Whether the lifespan part is dropped in favor of published data (the proposal assumes yes).

**You** (2026-11-30):
> rebuild the model of the celegans project based on this [CONTEXT_AND_CONVERSATION.md]

**Claude (Opus 5.5):** Asked the four decisions (you chose all four recommended options). Built `rebuild/` from scratch: steps 1-8, tests that check the code against the toy examples in `MATH_FROM_ZERO.html`, KEGG pathway groups, and published lifespan numbers from Chen 2013 (percent changes only; Table S1 could not be downloaded). One change from the plan: wild type is compared using the same fit as the mutants, because the raw wild-type optimum ranges are so wide that nothing could ever separate. See `rebuild/README.md`.
