"""Load the model and the GSE52340 microarray data.

The microarray file (GEO "series matrix") holds two things:
  * sample descriptions ("!Sample_..." lines), including each sample's genotype
  * a probe x sample table of log2 brightness values

Probe IDs look like "F35H10.4P00123": WormBase sequence name + "P" + probe
number. iCEL1314 stores each gene's sequence name as a KEGG cross-reference
("CELE_F35H10.4"), so probes map to model genes with no outside download.
"""

from __future__ import annotations

import csv
import gzip
import logging
import re
import warnings
from io import StringIO

import cobra
import pandas as pd

from . import config as C

_PROBE_RE = re.compile(r"^(?P<seq>.+)P\d+$")


def load_model() -> cobra.Model:
    logging.getLogger("cobra").setLevel(logging.ERROR)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return cobra.io.read_sbml_model(str(C.PATHS["model_xml"]))


def _sample_genotypes(path) -> pd.Series:
    acc, geno = None, None
    with gzip.open(path, "rt", encoding="latin-1") as f:
        for line in f:
            if line.startswith("!Sample_geo_accession"):
                acc = next(csv.reader([line], delimiter="\t"))[1:]
            elif line.startswith("!Sample_characteristics_ch1") and '"genotype:' in line:
                geno = [v.split(":", 1)[1].strip() for v in next(csv.reader([line], delimiter="\t"))[1:]]
            elif line.startswith("!series_matrix_table_begin"):
                break
    s = pd.Series(geno, index=acc, name="genotype")
    counts = s.value_counts().to_dict()
    if counts != C.EXPECTED_COUNTS:
        raise ValueError(f"Sample counts {counts} differ from expected {C.EXPECTED_COUNTS}")
    return s


def _probe_matrix(path) -> pd.DataFrame:
    lines, inside = [], False
    with gzip.open(path, "rt", encoding="latin-1") as f:
        for line in f:
            if line.startswith("!series_matrix_table_begin"):
                inside = True
            elif line.startswith("!series_matrix_table_end"):
                break
            elif inside:
                lines.append(line)
    return pd.read_csv(StringIO("".join(lines)), sep="\t", index_col=0)


def load_expression(model: cobra.Model) -> tuple[pd.DataFrame, pd.Series]:
    """Return (gene x sample log2 matrix for measured model genes, sample genotypes).

    Genes with several probes get the mean of their probes (log2 scale).
    """
    genotypes = _sample_genotypes(C.PATHS["series_matrix"])
    probes = _probe_matrix(C.PATHS["series_matrix"])[genotypes.index]

    seq_to_gene: dict[str, str] = {}
    for g in model.genes:
        k = g.annotation.get("kegg.genes")
        if isinstance(k, list):
            k = k[0]
        if k:
            seq_to_gene.setdefault(k.removeprefix("CELE_"), g.id)

    seq = probes.index.to_series().str.extract(_PROBE_RE)["seq"]
    gene = seq.map(seq_to_gene)
    m = probes.loc[gene.notna().values].copy()
    m["gene"] = gene[gene.notna()].values
    expr = m.groupby("gene").mean(numeric_only=True)
    return expr, genotypes
