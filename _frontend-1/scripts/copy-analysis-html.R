# Purpose: Copy redirect target HTML files into _site/ so that meta-refresh stubs resolve
# Registered as: post-render
# Why needed: REDIRECTED pages point to standalone HTML reports that live outside
#   content/. The self-containment rule applies to content/ as a source
#   tree; the rendered _site/ needs these HTML targets placed alongside the stubs.
#   Also injects the site analytics script from _quarto.yml into standalone HTML
#   targets so direct and redirected report visits are tracked.

# Determine project root (this script runs from _frontend-1/)
project_root <- normalizePath(file.path(getwd(), ".."), winslash = "/")
site_dir <- file.path(getwd(), "_site")
missing_sources <- character(0)

# Extract Umami analytics <script> tag from _quarto.yml (single source of truth)
read_analytics_tag <- function(quarto_yml_path) {
  if (!file.exists(quarto_yml_path)) return(NULL)
  lines <- readLines(quarto_yml_path, warn = FALSE, encoding = "UTF-8")
  idx <- grep("<script[^>]*data-website-id=.*</script>", lines, perl = TRUE)
  if (length(idx) == 0L) return(NULL)
  trimws(lines[[idx[[1L]]]])
}

analytics_tag <- read_analytics_tag(file.path(getwd(), "_quarto.yml"))
if (!is.null(analytics_tag)) {
  message("Analytics tag detected in _quarto.yml; will inject into standalone HTML targets.")
} else {
  message("No analytics tag detected in _quarto.yml; skipping analytics injection.")
}

# Inject analytics tag before </head> in a copied standalone HTML file (idempotent)
inject_analytics <- function(html_path, tag) {
  if (is.null(tag) || !nzchar(tag) || !file.exists(html_path)) return(invisible(FALSE))
  fsize <- file.info(html_path)$size
  if (is.na(fsize) || fsize <= 0) return(invisible(FALSE))
  raw_text <- readChar(html_path, fsize, useBytes = TRUE)
  if (grepl("data-website-id=", raw_text, fixed = TRUE, useBytes = TRUE)) {
    return(invisible(FALSE))
  }
  if (!grepl("</head>", raw_text, fixed = TRUE, useBytes = TRUE)) {
    warning("Could not find </head> for analytics injection in: ", html_path)
    return(invisible(FALSE))
  }
  updated <- sub("</head>", paste0(tag, "\n</head>"), raw_text, fixed = TRUE, useBytes = TRUE)
  writeBin(charToRaw(updated), html_path)
  invisible(TRUE)
}

# Helper: copy HTML to _site at the correct relative path
copy_html <- function(source_rel, dest_subdir, dest_filename) {
  src <- file.path(project_root, source_rel)
  dest_dir <- file.path(site_dir, "content", dest_subdir)
  if (!dir.exists(dest_dir)) dir.create(dest_dir, recursive = TRUE)
  dest <- file.path(dest_dir, dest_filename)
  if (file.exists(src)) {
    file.copy(src, dest, overwrite = TRUE)
    injected <- inject_analytics(dest, analytics_tag)
    message("Copied: ", src, " -> ", dest, if (isTRUE(injected)) " (+analytics)" else "")
  } else {
    missing_sources <<- c(missing_sources, source_rel)
    message("MISSING: ", src)
  }
}

# Data Primer
copy_html(
  "analysis/data-primer-1/univariate-distributions.html",
  "data-primer",
  "univariate-distributions.html"
)

# Outcome reports
copy_html("analysis/eda-5/eda-5.html", "outcome", "eda-5.html")
copy_html("analysis/eda-71/eda-71.html", "outcome", "eda-71.html")
copy_html("analysis/eda-72/eda-72.html", "outcome", "eda-72.html")

# Predictor reports
copy_html("analysis/eda-61/eda-61.html", "predictors", "eda-61.html")
copy_html("analysis/eda-62/eda-62.html", "predictors", "eda-62.html")
copy_html("analysis/eda-63/eda-63.html", "predictors", "eda-63.html")
copy_html("analysis/eda-64/eda-64.html", "predictors", "eda-64.html")
copy_html("analysis/eda-65/eda-65.html", "predictors", "eda-65.html")

# Model reports
copy_html("analysis/model-00/model-00.html", "model", "model-00.html")
copy_html("analysis/model-0/model-0.html", "model", "model-0.html")
copy_html("analysis/model-1/model-1.html", "model", "model-1.html")
copy_html("analysis/model-2/model-2.html", "model", "model-2.html")
copy_html("analysis/model-3/model-3.html", "model", "model-3.html")

# Analysis (interpretation layer)
copy_html("analysis/eda-81/eda-81.html", "analysis", "eda-81.html")
copy_html("analysis/eda-82/eda-82.html", "analysis", "eda-82.html")

# Helper: copy a self-referencing HTML bundle (slides + libs + images) into _site
copy_bundle <- function(source_rel, dest_subdir, members) {
  src_dir <- file.path(project_root, source_rel)
  dest_dir <- file.path(site_dir, "content", dest_subdir)
  if (!dir.exists(src_dir)) {
    missing_sources <<- c(missing_sources, source_rel)
    message("MISSING bundle directory: ", src_dir)
    return(invisible(NULL))
  }
  if (!dir.exists(dest_dir)) dir.create(dest_dir, recursive = TRUE)
  for (member in members) {
    member_path <- file.path(src_dir, member)
    if (!file.exists(member_path)) {
      missing_sources <<- c(missing_sources, file.path(source_rel, member))
      message("MISSING bundle member: ", member_path)
      next
    }
    file.copy(
      member_path,
      dest_dir,
      overwrite = TRUE,
      recursive = dir.exists(member_path)
    )
    dest_member <- file.path(dest_dir, member)
    injected <- FALSE
    if (!dir.exists(dest_member) && grepl("\\.html$", dest_member, ignore.case = TRUE)) {
      injected <- inject_analytics(dest_member, analytics_tag)
    }
    message("Copied: ", member_path, " -> ", dest_dir, if (isTRUE(injected)) " (+analytics)" else "")
  }
}

# Docs (talks) - revealjs deck with its own libs and images
copy_bundle(
  "analysis/talks/minding-the-agents",
  "docs/minding-the-agents",
  c("slides.html", "slides_files", "images")
)

if (length(missing_sources) > 0L) {
  stop(
    "Post-render hook failed: ", length(missing_sources),
    " required analysis report asset(s) missing:\n  - ",
    paste(missing_sources, collapse = "\n  - "),
    call. = FALSE
  )
}

message("Post-render hook complete: all redirect targets copied to _site/")
