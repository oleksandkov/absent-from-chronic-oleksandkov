# Absent from Chronic — RAG File-Map Graph

> Auto-generated from `file-map.yml` by `rag-service/render_map.py`. Do not edit manually.
>
> **Legend:** Dark bold box = `priority: high` · Light box = `priority: normal` · Muted box = `priority: low` · Dashed box = `include_in_rag: false` · Arrows = `related` (1-hop RAG graph).

```mermaid
flowchart LR
  subgraph G_1_overview["1. Overview & Proposal"]
    direction TB
    index["01. index (high)"]:::high
    project_proposal["02. project-proposal (high)"]:::high
  end
  subgraph G_2_data_primer["2. Data Primer"]
    direction TB
    variable_inclusion["03. variable-inclusion (normal)"]:::normal
    univariate_distributions["04. univariate-distributions (normal)"]:::normal
  end
  subgraph G_3_predictors["3. Predictors (Andersen Domains & Missingness)"]
    direction TB
    eda_61["05. eda-61 (normal)"]:::normal
    eda_62["06. eda-62 (normal)"]:::normal
    eda_63["07. eda-63 (normal)"]:::normal
    eda_64["08. eda-64 (normal)"]:::normal
    eda_65["09. eda-65 (normal)"]:::normal
  end
  subgraph G_4_outcome["4. Outcome Exploration"]
    direction TB
    eda_5["10. eda-5 (normal)"]:::normal
    eda_71["11. eda-71 (normal)"]:::normal
    eda_72["12. eda-72 (low)"]:::low
  end
  subgraph G_5_modeling["5. Statistical Models"]
    direction TB
    model_00["13. model-00 (normal)"]:::normal
    model_0["14. model-0 (low)"]:::low
    model_1["15. model-1 (high)"]:::high
    model_2["16. model-2 (high)"]:::high
    model_3["17. model-3 (high)"]:::high
  end
  subgraph G_6_synthesis["6. Interpretation & Synthesis"]
    direction TB
    eda_81["18. eda-81 (high)"]:::high
    eda_82["19. eda-82 (high)"]:::high
  end
  subgraph G_7_pipeline["7. Data Pipeline & Manifests"]
    direction TB
    pipeline_guide["20. pipeline-guide (normal)"]:::normal
    cache_manifest["21. cache-manifest (normal)"]:::normal
    input_manifest["22. input-manifest (low)"]:::low
  end
  subgraph G_8_docs["8. Documentation & Slides"]
    direction TB
    site_map["23. site-map (low)"]:::low
    minding_the_agents["24. minding-the-agents (low)"]:::low
  end

  index --> project_proposal
  index --> site_map
  index --> eda_81
  project_proposal --> index
  project_proposal --> variable_inclusion
  project_proposal --> model_1
  variable_inclusion --> project_proposal
  variable_inclusion --> univariate_distributions
  variable_inclusion --> cache_manifest
  variable_inclusion --> eda_61
  univariate_distributions --> variable_inclusion
  univariate_distributions --> cache_manifest
  univariate_distributions --> eda_65
  eda_61 --> variable_inclusion
  eda_61 --> model_2
  eda_61 --> eda_65
  eda_62 --> model_0
  eda_62 --> eda_72
  eda_62 --> model_3
  eda_63 --> variable_inclusion
  eda_63 --> model_1
  eda_63 --> eda_65
  eda_64 --> model_1
  eda_64 --> eda_81
  eda_64 --> eda_65
  eda_65 --> univariate_distributions
  eda_65 --> model_1
  eda_65 --> cache_manifest
  eda_5 --> eda_71
  eda_5 --> eda_72
  eda_5 --> cache_manifest
  eda_71 --> eda_5
  eda_71 --> eda_72
  eda_71 --> model_00
  eda_71 --> model_1
  eda_72 --> eda_71
  eda_72 --> eda_62
  eda_72 --> model_00
  model_00 --> eda_81
  model_00 --> model_1
  model_00 --> project_proposal
  model_0 --> eda_62
  model_0 --> model_1
  model_1 --> model_00
  model_1 --> model_0
  model_1 --> model_2
  model_1 --> model_3
  model_1 --> eda_81
  model_1 --> eda_82
  model_2 --> model_1
  model_2 --> eda_61
  model_2 --> eda_82
  model_3 --> model_1
  model_3 --> eda_62
  model_3 --> eda_82
  eda_81 --> model_00
  eda_81 --> model_1
  eda_81 --> eda_82
  eda_81 --> eda_64
  eda_82 --> model_1
  eda_82 --> model_2
  eda_82 --> model_3
  eda_82 --> eda_81
  pipeline_guide --> cache_manifest
  pipeline_guide --> input_manifest
  pipeline_guide --> variable_inclusion
  cache_manifest --> pipeline_guide
  cache_manifest --> input_manifest
  cache_manifest --> variable_inclusion
  cache_manifest --> eda_5
  input_manifest --> pipeline_guide
  input_manifest --> cache_manifest
  site_map --> index
  site_map --> project_proposal
  minding_the_agents --> pipeline_guide
  minding_the_agents --> site_map

  classDef high fill:#2c3e50,stroke:#1a252f,stroke-width:3px,color:#ffffff,font-weight:bold;
  classDef normal fill:#f8f9fa,stroke:#2c3e50,stroke-width:1.5px,color:#212529;
  classDef low fill:#f1f3f5,stroke:#adb5bd,stroke-width:1px,color:#6c757d;
  classDef excluded fill:#ffffff,stroke:#adb5bd,stroke-width:1.5px,stroke-dasharray:5 5,color:#868e96;
```

## Validation Summary

- **Pages:** 24 (24 included in RAG, 0 excluded)
- **Groups:** 8 | **Directed `related` links:** 76
- **Duplicate IDs:** None
- **Broken `related` links:** None
- **Orphan pages (0 links):** None

## Page Inventory (Reading Order)

| # | Page ID | Group | Priority | Related | Description |
|---:|---|---|---|---|---|
| 1 | [`index`](/content/index.html) | Overview & Proposal | high | `project-proposal`, `site-map`, `eda-81` | Introduces the CCHS work absenteeism study, the 63,843-worker sample, the primary LOP outcome, and all site sections. |
| 2 | [`project-proposal`](/content/docs/project-proposal.html) | Overview & Proposal | high | `index`, `variable-inclusion`, `model-1` | States the authoritative PI statistical analysis plan (§1–§6), inclusion criteria, variable list, and target deliverable tables. |
| 3 | [`variable-inclusion`](/content/data-primer/variable-inclusion.html) | Data Primer | normal | `project-proposal`, `univariate-distributions`, `cache-manifest`, `eda-61` | Maps every §2.2 proposal variable to its CCHS PUMF column name and documents the CONSORT sample exclusion flowchart. |
| 4 | [`univariate-distributions`](/content/data-primer/univariate-distributions.html) | Data Primer | normal | `variable-inclusion`, `cache-manifest`, `eda-65` | Shows univariate distributions, frequencies, and summary statistics for all 70 variables in the analytic dataset. |
| 5 | [`eda-61`](/content/predictors/eda-61.html) | Predictors (Andersen Domains & Missingness) | normal | `variable-inclusion`, `model-2`, `eda-65` | Profiles prevalence and co-occurrence across the 17 PUMF chronic condition indicators (primary exposure block). |
| 6 | [`eda-62`](/content/predictors/eda-62.html) | Predictors (Andersen Domains & Missingness) | normal | `model-0`, `eda-72`, `model-3` | Profiles socio-demographic predictors: age, sex, marital status, education, immigration, visible minority, and household structure. |
| 7 | [`eda-63`](/content/predictors/eda-63.html) | Predictors (Andersen Domains & Missingness) | normal | `variable-inclusion`, `model-1`, `eda-65` | Profiles income, province, family doctor access, employment type, work schedule, occupation, and health behaviours. |
| 8 | [`eda-64`](/content/predictors/eda-64.html) | Predictors (Andersen Domains & Missingness) | normal | `model-1`, `eda-81`, `eda-65` | Profiles self-perceived general and mental health, health change, ADL functional limitations, injury status, and work stress. |
| 9 | [`eda-65`](/content/predictors/eda-65.html) | Predictors (Andersen Domains & Missingness) | normal | `univariate-distributions`, `model-1`, `cache-manifest` | Quantifies missing data patterns across all predictors and runs Little's MCAR test to guide §5.1 missingness handling. |
| 10 | [`eda-5`](/content/outcome/eda-5.html) | Outcome Exploration | normal | `eda-71`, `eda-72`, `cache-manifest` | Decomposes Loss of Productivity (LOP) absent days by cause and quantifies zero inflation and the chronic-condition share. |
| 11 | [`eda-71`](/content/outcome/eda-71.html) | Outcome Exploration | normal | `eda-5`, `eda-72`, `model-00`, `model-1` | Compares days-absent distribution shapes across chronic and non-chronic subgroups to justify Negative Binomial count modeling. |
| 12 | [`eda-72`](/content/outcome/eda-72.html) | Outcome Exploration | low | `eda-71`, `eda-62`, `model-00` | Compares No-Days vs. Chronic-Days groups and examines chronic-day intensity and rescaling choices on the predisposing block. |
| 13 | [`model-00`](/content/model/model-00.html) | Statistical Models | normal | `eda-81`, `model-1`, `project-proposal` | Fits unadjusted bivariate models (§5.3, Table 2), compares analytic bases, checks survey-cycle effects, and runs sensitivity checks. |
| 14 | [`model-0`](/content/model/model-0.html) | Statistical Models | low | `eda-62`, `model-1` | Tests §5.4 LASSO variable selection and Negative Binomial refitting on the predisposing domain before running the full set. |
| 15 | [`model-1`](/content/model/model-1.html) | Statistical Models | high | `model-00`, `model-0`, `model-2`, `model-3`, `eda-81`, `eda-82` | Runs full-set LASSO selection (§5.4) across four 2x2 specifications and refits primary Negative Binomial models (§5.5, Table 3). |
| 16 | [`model-2`](/content/model/model-2.html) | Statistical Models | high | `model-1`, `eda-61`, `eda-82` | Repeats the model-1 LASSO and Negative Binomial pipeline separately inside each of the 17 PUMF chronic-condition subgroups (§5.7–§5.8, Table 4). |
| 17 | [`model-3`](/content/model/model-3.html) | Statistical Models | high | `model-1`, `eda-62`, `eda-82` | Repeats the model-1 pipeline separately for female and male strata (§5.9, Table 5) and compares them on a shared union model. |
| 18 | [`eda-81`](/content/analysis/eda-81.html) | Interpretation & Synthesis | high | `model-00`, `model-1`, `eda-82`, `eda-64` | Explains lambda.min vs. lambda.1se and the perceived-health toggle, aligning bivariate, LASSO selection, and adjusted estimates. |
| 19 | [`eda-82`](/content/analysis/eda-82.html) | Interpretation & Synthesis | high | `model-1`, `model-2`, `model-3`, `eda-81` | Synthesizes findings across model-1 (pooled), model-2 (condition-specific), and model-3 (sex-stratified), and outlines next steps. |
| 20 | [`pipeline-guide`](/content/pipeline/pipeline-guide.html) | Data Pipeline & Manifests | normal | `cache-manifest`, `input-manifest`, `variable-inclusion` | Documents the Ferry -> Ellis -> Test R data pipeline that pools both CCHS cycles and constructs outcome variables. |
| 21 | [`cache-manifest`](/content/pipeline/cache-manifest.html) | Data Pipeline & Manifests | normal | `pipeline-guide`, `input-manifest`, `variable-inclusion`, `eda-5` | Records the exact schema, column list, and summary statistics of the 63,843-row, 70-column analytic Parquet dataset. |
| 22 | [`input-manifest`](/content/pipeline/input-manifest.html) | Data Pipeline & Manifests | low | `pipeline-guide`, `cache-manifest` | Inventories the raw 2010–2011 and 2013–2014 CCHS SPSS files, survey modules, and cross-cycle variable name differences. |
| 23 | [`site-map`](/content/site-map.html) | Documentation & Slides | low | `index`, `project-proposal` | Maps site navigation, Quarto content production protocols (VERBATIM, REDIRECT, ADAPTED, COMPOSED), and proposal coverage. |
| 24 | [`minding-the-agents`](/content/docs/minding-the-agents/slides.html) | Documentation & Slides | low | `pipeline-guide`, `site-map` | RevealJS slide deck presenting the AI-assisted reproducible research workflow used to build this study. |
