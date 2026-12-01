import sys, warnings, logging
warnings.filterwarnings("ignore"); logging.disable(logging.CRITICAL)
import numpy as np, pandas as pd, cobra
from cobra.flux_analysis import pfba, flux_variability_analysis
R = sys.argv[1]
core = R + "/core"
model = cobra.io.read_sbml_model(R + "/fluxworm_iCEL_models/iCEL1314.xml")
model.objective = "BIO0010"
print("rxns", len(model.reactions), "genes", len(model.genes), "mets", len(model.metabolites))
print("compartments", model.compartments)
bio = model.reactions.BIO0010
print("BIOMASS:", bio.name, "| n mets", len(bio.metabolites)); print(bio.build_reaction_string(use_metabolite_names=True)[:900])
ex = [r for r in model.reactions if len(r.metabolites) == 1]
print("boundary rxns", len(ex))
bcount = pd.Series([r.bounds for r in model.reactions]).value_counts().head(8); print(bcount)
wt = model.optimize(); print("WT obj", wt.objective_value)
# uptake actually used & at bound
print("--- boundary reactions at a finite non-default bound in WT solution")
for r in ex:
    v = wt.fluxes[r.id]
    if abs(v) > 1e-9 and (abs(v - r.lower_bound) < 1e-9 or abs(v - r.upper_bound) < 1e-9):
        print(f"  {r.id:12s} {r.name[:40]:40s} flux={v:.5g} bounds={r.bounds}")
print("--- all reactions (non-boundary) at bound with nonzero flux:")
n=0
for r in model.reactions:
    v = wt.fluxes[r.id]
    if r not in ex and abs(v) > 1e-9 and (abs(v - r.lower_bound) < 1e-9 or abs(v - r.upper_bound) < 1e-9):
        n+=1
        if n<=15: print(f"  {r.id:12s} {r.name[:50]:50s} flux={v:.5g} bounds={r.bounds}")
print("  total", n)
print("other candidate objectives:", [(r.id, r.name) for r in model.reactions if r.id.startswith("BIO") or "maint" in r.name.lower() or "atp demand" in r.name.lower()][:20])
# degeneracy of WT optimum
fva1 = flux_variability_analysis(model, fraction_of_optimum=1.0, processes=1)
rng = (fva1.maximum - fva1.minimum)
print("WT FVA@100%: reactions with range>1e-9:", (rng > 1e-9).sum(), " range>=1 :", (rng >= 1).sum(), " range>=999:", (rng >= 999).sum())
ref = pd.read_csv(core + "/results/wt_reference_capacities.csv", index_col=0).iloc[:, 0]
print("ref capacity quantiles:", ref.quantile([.1,.25,.5,.75,.9,.99]).round(6).to_dict(), " n>=999:", (ref>=999).sum(), " n==eps:", (ref<=1e-6).sum())
wtp = pfba(model)
tags = pd.Series({r.id: any(k in (r.name or "").lower() for k in ["fatty acid","lipid"]) for r in model.reactions})
print("lipid-tagged reactions:", tags.sum())
flux_tab = pd.read_csv(core + "/results/flux_table.csv", index_col=0)
print("stored WT lipid sum", flux_tab.loc[tags[tags].index, "wild type"].abs().sum(), " pFBA WT lipid sum", wtp.fluxes[tags[tags].index].abs().sum(), " fresh FBA WT lipid sum", wt.fluxes[tags[tags].index].abs().sum())
print("WT FBA vs pFBA: rxns differing >1e-9:", ((wt.fluxes - wtp.fluxes).abs() > 1e-9).sum(), " stored-WT vs fresh-WT:", ((flux_tab["wild type"] - wt.fluxes).abs() > 1e-9).sum())
names = {"rsks-1":"rsks-1","daf-2":"daf-2","daf-2 rsks-1":"daf-2_rsks-1","daf-16; daf-2 rsks-1":"daf-16_daf-2_rsks-1"}
rows=[]
for g, fn in names.items():
    b = pd.read_csv(core + f"/results/constraints_{fn}.csv", index_col=0)
    sc = b.score.dropna()
    with model:
        for rid, row in b.iterrows():
            model.reactions.get_by_id(rid).bounds = (row.new_lb, row.new_ub)
        s = model.optimize(); sp = pfba(model)
        binding = [rid for rid in b.index[b.score.notna() & (b.score != 1)] if abs(s.fluxes[rid]) > 1e-12 and (abs(s.fluxes[rid]-b.new_lb[rid])<1e-10 or abs(s.fluxes[rid]-b.new_ub[rid])<1e-10)]
    lip = tags[tags].index
    # would WT flux violate new bounds?
    viol = ((wt.fluxes < b.new_lb - 1e-10) | (wt.fluxes > b.new_ub + 1e-10)).sum()
    violp = ((wtp.fluxes < b.new_lb - 1e-10) | (wtp.fluxes > b.new_ub + 1e-10)).sum()
    rows.append(dict(genotype=g, scored=len(sc), down=(sc<1).sum(), up=(sc>1).sum(), growth_ratio=s.objective_value/wt.objective_value,
        WTflux_violates=viol, WTpfba_violates=violp, binding_in_mut=len(binding),
        changed_FBA=((s.fluxes-wt.fluxes).abs()>1e-9).sum(), changed_pFBA=((sp.fluxes-wtp.fluxes).abs()>1e-9).sum(),
        lipid_ratio_FBA=s.fluxes[lip].abs().sum()/wt.fluxes[lip].abs().sum(), lipid_ratio_pFBA=sp.fluxes[lip].abs().sum()/wtp.fluxes[lip].abs().sum(),
        total_flux_ratio_pFBA=sp.fluxes.abs().sum()/wtp.fluxes.abs().sum()))
    if g=="daf-2": print("daf-2 binding reactions:", [(rid, model.reactions.get_by_id(rid).name[:40], round(b.score[rid],3)) for rid in binding][:12])
pd.set_option("display.width",250); print(pd.DataFrame(rows).set_index("genotype").T)
