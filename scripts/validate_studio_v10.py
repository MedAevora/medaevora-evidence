"""Exercise each route on aggregate examples shipped with metadat. No patient data or network."""

import sys
import json
import subprocess
import tempfile
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from medaevora_evidence.v10.statistics import engine, analysis
from medaevora_evidence.v10.figures import render, catalog

SCRIPT = r"""
a=commandArgs(trailingOnly=TRUE)
.libPaths(c(file.path(a[1],paste(R.version$platform,R.version$major,sub("\\..*$","",R.version$minor),sep="-")),.libPaths()))
suppressWarnings(suppressPackageStartupMessages(library(metafor)))
suppressWarnings(suppressPackageStartupMessages(library(meta)))
savecase=function(id,name,rows,ref=NULL)list(id=id,name=name,rows=rows,reference=ref)
d=dat.bcg
A=savecase("A","dat.bcg",with(d,data.frame(study_id=trial,events_t=tpos,n_t=tpos+tneg,events_c=cpos,n_c=cpos+cneg)),
 exp(coef(rma(measure="RR",ai=tpos,bi=tneg,ci=cpos,di=cneg,data=d,method="REML"))[[1]]))
A$sensitivity=exp(coef(rma(measure="RR",ai=tpos,bi=tneg,ci=cpos,di=cneg,
                          data=subset(d,trial!=1),method="REML"))[[1]])
B=savecase("B","dat.hasselblad1998",with(dat.hasselblad1998,data.frame(study_id=study,arm=trt,n=ni,events=xi)))
d=na.omit(subset(dat.kearon1998,patients=="symptomatic"))
C=savecase("C","dat.kearon1998 (complete symptomatic)",with(d,data.frame(study_id=id,tp=tp,fn=np-tp,tn=tn,fp=nn-tn,threshold="study-defined")))
# Same likelihood, complementary end point (FPR), independent optimizer and design.
z=rbind(data.frame(study=d$id,group="tpr",yes=d$tp,n=d$np),
        data.frame(study=d$id,group="fpr",yes=d$nn-d$tn,n=d$nn))
fit=lme4::glmer(cbind(yes,n-yes)~0+group+(0+group|study), data=z, family=binomial,
                 control=lme4::glmerControl(optimizer="nloptwrap"))
b=lme4::fixef(fit)
C$complement=unname(plogis(c(b["grouptpr"],-b["groupfpr"])))
d=na.omit(dat.crisafulli2020[,c("cases","total")])
D=savecase("D","dat.crisafulli2020",data.frame(study_id=seq_len(nrow(d)),events=d$cases,n=d$total),
 plogis(coef(rma.glmm(measure="PLO",xi=cases,ni=total,data=d,method="ML"))[[1]]))
d=subset(dat.hackshaw1998,design=="case-control")
E=savecase("E","dat.hackshaw1998 (case-control)",with(d,data.frame(study_id=study,estimate=yi,se=sqrt(vi),scale="log")),
 exp(coef(rma(yi,vi,data=d))[[1]]))
d=subset(dat.linde2015,treatment1=="TCA" & treatment2=="SSRI" & !is.na(loss.ae1+loss.ae2))
F=savecase("F","dat.linde2015 (TCA vs SSRI discontinuation due to AE)",with(d,data.frame(study_id=id,events_t=loss.ae1,n_t=n1,events_c=loss.ae2,n_c=n2)),
 exp(metabin(loss.ae1,n1,loss.ae2,n2,data=d,method="MH",sm="OR",MH.exact=TRUE)$TE.common))
d=subset(dat.riley2003,outcome=="OS")
G=savecase("G","dat.riley2003 (OS)",with(d,data.frame(study_id=study,estimate=yi,se=sqrt(vi),scale="log")),
 exp(coef(rma(yi,vi,data=d))[[1]]))
jsonlite::write_json(list(A,B,C,D,E,F,G),a[2],digits=NA,auto_unbox=TRUE,null="null")
"""


def check_network(rows, random_result):
    # Independent common-effect check: weighted log risk vs study intercepts and treatment indicators.
    # Avoid imposing a zero correction in this second calculation.
    drop = {r["study_id"] for r in rows if r["events"] in (0, r["n"])}
    clean = [r for r in rows if r["study_id"] not in drop]
    studies = sorted({r["study_id"] for r in clean})
    arms = sorted({r["arm"] for r in clean})
    design = np.array(
        [
            [int(r["study_id"] == s) for s in studies]
            + [int(r["arm"] == t) for t in arms[1:]]
            for r in clean
        ]
    )
    y = np.log([r["events"] / r["n"] for r in clean])
    weights = np.array([1 / (1 / r["events"] - 1 / r["n"]) for r in clean])
    coef = np.linalg.solve((design.T * weights) @ design, (design.T * weights) @ y)
    expected = dict(zip(arms, np.r_[0, coef[len(studies) :]]))
    common = analysis.analyze({"route": "B", "model": "common"}, clean)
    for cell in common["league"]:
        np.testing.assert_allclose(
            np.log(cell["estimate"]),
            expected[cell["row"]] - expected[cell["col"]],
            atol=1e-6,
        )
    matrix = {(r["row"], r["col"]): r["estimate"] for r in random_result["league"]}
    for (a, b), v in matrix.items():
        np.testing.assert_allclose(v * matrix[b, a], 1, atol=1e-8)
    print(
        "B common-effect cross-check",
        len(studies),
        "studies,",
        len(common["league"]),
        "matrix entries",
    )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cases.json"
        subprocess.run(
            [engine.rscript(), "--vanilla", "-", str(engine.LIB), str(path)],
            input=SCRIPT,
            text=True,
            check=True,
        )
        cases = json.loads(path.read_text())
    for c in cases:
        spec = {"route": c["id"], "zero": "0.5_all_cells"}
        if c["id"] == "A":
            spec["sensitivity"] = [
                dict(
                    name="Exclude trial 1",
                    reason="Reproducibility check",
                    exclude=["1"],
                )
            ]
        result = analysis.analyze(spec, c["rows"])
        if c["id"] == "A":
            scenario = result["scenarios"][0]
            assert scenario["k"] == 12
            np.testing.assert_allclose(
                scenario["estimates"][0]["estimate"], c["sensitivity"], rtol=1e-4
            )
            print(
                "A sensitivity cross-check",
                scenario["estimates"][0]["estimate"],
                c["sensitivity"],
            )
        if c["id"] == "B":
            check_network(c["rows"], result)
        if c["id"] == "C":
            pair = [pt["estimate"] for pt in result["summary"]]
            np.testing.assert_allclose(pair, c["complement"], rtol=1e-4)
            print("C complement re-fit", pair, c["complement"])
        if c["reference"] is not None:
            assert abs(result["estimate"] / c["reference"] - 1) < 1e-4, (
                c["name"],
                result["estimate"],
                c["reference"],
            )
        for fig in catalog(result):
            assert b"<svg" in render(result, fig)
        print(
            c["id"],
            c["name"],
            result["k"],
            result["method"],
            result.get("estimate", "-"),
            c["reference"],
            catalog(result),
            flush=True,
        )


if __name__ == "__main__":
    main()
