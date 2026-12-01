import sys, warnings, logging, time
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import numpy as np, pandas as pd, cobra
from cobra.flux_analysis import pfba
R = sys.argv[1]; core = R + "/core"
sys.path.insert(0, core + "/src")
from fluxworm.constraints.flux_constraint_builder import gene_scores_from_de, build_reaction_bounds
model = cobra.io.read_sbml_model(R + "/fluxworm_iCEL_models/iCEL1314.xml"); model.objective = "BIO0010"
ref = pd.read_csv(core + "/results/wt_reference_capacities.csv", index_col=0).iloc[:, 0]
wt = model.optimize(); wtp = pfba(model); g0 = wt.objective_value
lip = [r.id for r in model.reactions if any(k in (r.name or "").lower() for k in ["fatty acid","lipid"])]
stored = pd.read_csv(core + "/results/flux_table.csv", index_col=0)
names = {"rsks-1":"rsks-1","daf-2":"daf-2","daf-2 rsks-1":"daf-2_rsks-1","daf-16; daf-2 rsks-1":"daf-16_daf-2_rsks-1"}
def apply(b):
    for rid, lb, ub in zip(b.index, b.new_lb, b.new_ub): model.reactions.get_by_id(rid).bounds = (lb, ub)
rows = {}
for g, fn in names.items():
    de = pd.read_csv(core + f"/results/de_{fn}_vs_wt.csv", index_col=0)
    b = build_reaction_bounds(model, gene_scores_from_de(de, 0.1, 10.0), reference_capacities=ref)
    sc = b.score.dropna()
    tight = ((b.new_ub < b.original_ub) | (b.new_lb > b.original_lb)).sum()
    with model:
        apply(b); s = model.optimize(); sp = pfba(model)
    # neutral clamp only: all scores = 1
    rows[g] = dict(rxn_scored=len(sc), rxn_down=(sc<1).sum(), rxn_up=(sc>1).sum(), bounds_changed_total=tight,
        growth_ratio=s.objective_value/g0,
        lipid_ratio_stored=stored.loc[lip, g].abs().sum()/stored.loc[lip,"wild type"].abs().sum(),
        lipid_ratio_freshFBA=s.fluxes[lip].abs().sum()/wt.fluxes[lip].abs().sum(),
        lipid_ratio_pFBA=sp.fluxes[lip].abs().sum()/wtp.fluxes[lip].abs().sum(),
        changed_FBA=((s.fluxes-wt.fluxes).abs()>1e-9).sum(), changed_pFBA=((sp.fluxes-wtp.fluxes).abs()>1e-9).sum())
bn = build_reaction_bounds(model, {}, reference_capacities=ref)
with model:
    apply(bn); s = model.optimize(); sp = pfba(model)
rows["NO-EVIDENCE clamp only"] = dict(rxn_scored=bn.score.notna().sum(), rxn_down=0, rxn_up=0,
    bounds_changed_total=((bn.new_ub < bn.original_ub) | (bn.new_lb > bn.original_lb)).sum(), growth_ratio=s.objective_value/g0,
    lipid_ratio_stored=np.nan, lipid_ratio_freshFBA=s.fluxes[lip].abs().sum()/wt.fluxes[lip].abs().sum(),
    lipid_ratio_pFBA=sp.fluxes[lip].abs().sum()/wtp.fluxes[lip].abs().sum(),
    changed_FBA=((s.fluxes-wt.fluxes).abs()>1e-9).sum(), changed_pFBA=((sp.fluxes-wtp.fluxes).abs()>1e-9).sum())
pd.set_option("display.width",250); pd.set_option("display.max_columns",20)
print(pd.DataFrame(rows).round(5).to_string())
# Null test: shuffle which genes carry daf-2's evidenced scores (among the 787 array-mapped model genes)
rng = np.random.default_rng(0)
for g in ["daf-2", "daf-2 rsks-1"]:
    de = pd.read_csv(core + f"/results/de_{names[g]}_vs_wt.csv", index_col=0)
    real = gene_scores_from_de(de, 0.1, 10.0); vals = np.array(list(real.values())); genes = de.index.to_numpy()
    out = []; t0 = time.time()
    for i in range(200):
        pick = rng.choice(genes, size=len(vals), replace=False)
        b = build_reaction_bounds(model, dict(zip(pick, vals)), reference_capacities=ref)
        with model:
            apply(b); out.append(model.slim_optimize() / g0)
    out = np.array(out)
    with model:
        apply(build_reaction_bounds(model, real, reference_capacities=ref)); realg = model.slim_optimize()/g0
    print(f"NULL {g}: real growth ratio={realg:.5f} | random-gene: median={np.nanmedian(out):.5f} min={np.nanmin(out):.5f} 5%={np.nanpercentile(out,5):.5f} 95%={np.nanpercentile(out,95):.5f} | frac random <= real: {(out<=realg).mean():.3f} | frac random ==1: {(out>0.999999).mean():.3f} | {time.time()-t0:.0f}s")
