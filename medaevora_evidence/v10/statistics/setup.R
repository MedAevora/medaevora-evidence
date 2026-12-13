# Run with --vanilla. Never upgrade the user's default R library.
args <- commandArgs(trailingOnly=TRUE)
root <- args[1]
lib <- file.path(root, paste(R.version$platform, R.version$major, sub("\\..*$", "", R.version$minor), sep="-"))
packages <- c("jsonlite","metafor","meta","netmeta","lme4","renv")
if(args[2]=="install"){
  dir.create(lib,recursive=TRUE,showWarnings=FALSE)
  .libPaths(c(lib, .libPaths()))
  options(repos=c(CRAN="https://cloud.r-project.org"),timeout=240)
  kind <- if (.Platform$pkgType=="source") "source" else "binary"
  missing <- packages[!vapply(packages,requireNamespace,logical(1),quietly=TRUE)]
  if(length(missing)) install.packages(missing,lib=lib,type=kind)
  for(p in packages) loadNamespace(p)
  renv::snapshot(project=lib, library=.libPaths(), packages=packages,
                 lockfile=file.path(lib,"renv.lock"),prompt=FALSE,force=TRUE)
}
.libPaths(c(lib,.libPaths()))
cat("R=",R.version.string,"\n",sep="")
for(p in packages) cat(p,"=",if(requireNamespace(p,quietly=TRUE)) as.character(packageVersion(p)) else "missing","\n",sep="")
