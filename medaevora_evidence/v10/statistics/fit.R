# One vetted model per request. JSON input only; no user supplied R expressions.
a <- commandArgs(trailingOnly=TRUE)
.libPaths(c(file.path(a[1], paste(R.version$platform,R.version$major,sub("\\..*$","",R.version$minor),sep="-")), .libPaths()))
suppressWarnings(suppressPackageStartupMessages(library(jsonlite)))
x <- read_json(a[2], simplifyVector=TRUE)
d <- x$rows
metric <- x$metric
messages <- character(0)
fit <- function() {
  if (x$route=="B") {
    suppressWarnings(suppressPackageStartupMessages(library(netmeta)))
    pw <- if (metric=="MD") pairwise(treat=arm,mean=mean,sd=sd,n=n,studlab=study_id,data=d,sm=metric) else
      pairwise(treat=arm,event=events,n=n,studlab=study_id,data=d,sm=metric,incr=0.5,method.incr="only0")
    if(any(!is.finite(pw$TE) | !is.finite(pw$seTE) | pw$seTE<=0))
      stop("Network contains non-estimable contrasts. Resolve sparse arms before fitting.")
    m <- netmeta(pw,sm=metric,reference.group=x$reference,small.values=if(x$lower)"good" else "bad",
                 method.tau="REML", random=TRUE,common=TRUE)
    re <- m$df.Q>0 && x$model!="common"
    sel <- if(re) "random" else "common"
    mat <- function(name) m[[paste0(name,".",sel)]]
    tr <- if(metric=="MD") identity else exp
    est <- mat("TE")
    if(any(!is.finite(est))) stop("Network estimation failed")
    rank <- netrank(m,method="P-score")[[paste0("ranking.",sel)]]
    nodes <- rownames(est)
    pairs <- expand.grid(row=nodes,col=nodes,stringsAsFactors=FALSE)
    pairs$estimate <- as.vector(tr(est))
    pairs$lo <- as.vector(tr(mat("lower")))
    pairs$hi <- as.vector(tr(mat("upper")))
    df <- m$df.Q.inconsistency
    splits <- data.frame()
    if(isTRUE(df>0)) {
      b <- netsplit(m)
      dr <- b[[paste0("direct.",sel)]]
      ind <- b[[paste0("indirect.",sel)]]
      cmp <- b[[paste0("compare.",sel)]]
      splits <- data.frame(label=dr$comparison,direct=tr(dr$TE),indirect=tr(ind$TE),
                            dlo=tr(dr$lower),dhi=tr(dr$upper),ilo=tr(ind$lower),ihi=tr(ind$upper),p=cmp$p)
      splits <- splits[is.finite(splits$p),,drop=FALSE]
    }
    return(list(method=paste("netmeta",if(re)"REML" else "common effect"),league=pairs,
      ranks=data.frame(label=nodes,score=rank[nodes]),splits=splits,
      df=df,p=if(isTRUE(df>0)) m$pval.Q.inconsistency else NULL,
      tau2=if(re) m$tau2 else NULL,i2=if(m$df.Q>0) 100*m$I2 else NULL))
  }
  if(metric=="DTA") {
    suppressWarnings(suppressPackageStartupMessages(library(lme4)))
    # Joint binomial likelihood, correlated random logit sensitivity and specificity.
    z <- data.frame(id=rep(d$study_id,2),kind=factor(rep(c("se","sp"),each=nrow(d)),levels=c("se","sp")),
                    hit=c(d$tp,d$tn), miss=c(d$fn,d$fp))
    m <- glmer(cbind(hit,miss)~0+kind+(0+kind|id),data=z,family=binomial,
               control=glmerControl(optimizer="bobyqa",optCtrl=list(maxfun=100000)))
    if(isSingular(m) || length(m@optinfo$conv$lme4$messages) || m@optinfo$conv$opt!=0)
      stop("Singular or non-convergent bivariate model. Do not pool.")
    b <- fixef(m)
    cv <- as.matrix(vcov(m))
    re <- as.matrix(VarCorr(m)$id)
    se <- sqrt(diag(cv))
    return(list(method="Bivariate binomial GLMM",mean=unname(b),cov=cv,between=re,
      summary=data.frame(label=c("Sensitivity","Specificity"),estimate=plogis(b),
                         lo=plogis(b-qnorm(.975)*se),hi=plogis(b+qnorm(.975)*se))))
  }
  suppressWarnings(suppressPackageStartupMessages(library(meta)))
  if(metric=="RR" && x$model=="MH_RR_DL") {
    m <- metabin(events_t,n_t,events_c,n_c,studlab=study_id,data=d,sm="RR",
                 method="MH",method.tau="DL",method.random.ci="classic",
                 incr=0.5,method.incr="only0",allstudies=FALSE)
    return(list(method="MH RR · DL random effects",estimate=exp(m$TE.random),
                lo=exp(m$lower.random),hi=exp(m$upper.random),i2=100*m$I2,tau2=m$tau2,
                used=sum(is.finite(m$TE) & is.finite(m$seTE))))
  }
  m <- switch(metric,
    PROP=metaprop(events,n,studlab=study_id,data=d,sm="PLOGIT",method="GLMM",method.tau="ML"),
    RATE=metarate(events,person_time,studlab=study_id,data=d,sm="IRLN",method="GLMM",method.tau="ML"),
    IRR_RAW=metainc(events_t,time_t,events_c,time_c,studlab=study_id,data=d,sm="IRR",method="GLMM",method.tau="ML"),
    OR=if(x$model=="GLMM") metabin(events_t,n_t,events_c,n_c,studlab=study_id,data=d,sm="OR",method="GLMM",method.tau="ML"),
    NULL)
  if(is.null(m)) stop("Unsupported GLMM metric")
  tr <- if(metric=="PROP") plogis else exp
  if(!all(is.finite(c(m$TE.random,m$lower.random,m$upper.random)))) stop("Model estimation failed")
  list(method=paste("GLMM ML",metric),estimate=tr(m$TE.random),lo=tr(m$lower.random),hi=tr(m$upper.random),
       i2=100*m$I2,tau2=m$tau2,used=m$k)
}
result <- withCallingHandlers(fit(),warning=function(w){
    messages <<- c(messages,conditionMessage(w));invokeRestart("muffleWarning")
})
if(any(grepl("failed to converge|did not converge|non-positive-definite|not positive definite",messages,ignore.case=TRUE)))
    stop("Invalid model convergence")
result$warnings <- as.list(unique(messages))
result$versions <- as.list(vapply(intersect(loadedNamespaces(),c("meta","netmeta","metafor","lme4","jsonlite")),
                                   function(p) as.character(packageVersion(p)),character(1)))
result$versions$R <- R.version.string
write_json(result,a[3],na="null",null="null",auto_unbox=TRUE,digits=NA)
