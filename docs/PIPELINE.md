# Pipeline and methods

## Data flow

```mermaid
flowchart LR
  W[Excel workbook] --> I[Import and preserve source values]
  I --> DB[(SQLite)]
  C[Huang et al. Table S1] --> CI[Import source-linked platinum records]
  CI --> DB
  Q[GEAR Table I, worksheet L] --> GI[Import category-level enrichment records]
  GI --> DB
  DB --> H[HGNC symbol resolution]
  H --> N[NCBI Gene cross-check]
  H --> M[MyGene cross-check]
  H --> E[Ensembl GRCh38 lookup]
  DB --> P[PubMed candidate search]
  P --> R[Human review in Excel]
  R --> DB
  DB --> X[Excel reports]
  DB --> S[Static JSON snapshot with evidence records]
  S --> G[GitHub Pages]
```

## Import

The importer locates the row headed `Gene Symbol`, then maps columns by their labels. It preserves all source values in `source_values_json`. It uses HGNC ID as its preferred stable key, then NCBI Gene ID, then a normalized symbol. Re-importing updates source notes and labels on existing keys. It does not delete a gene row that disappears from a later workbook; removals require an explicit curation decision.

## Curated platinum-resistance import

Run `python gene_database.py import-curated-xlsx` with the official Huang et al. 2021 Supplementary Table S1 workbook. The importer locates the header row by `HUGO Gene symbol`, preserves all source columns in `raw_values_json`, and attaches each row to a gene by exact NCBI Gene ID first, then by one unambiguous symbol match. Unmatched genes are inserted as imported identities using the source NCBI ID where available. Existing gene-level workbook fields are not overwritten. Reimporting upserts on the dataset and source row key.

The source record retains the mechanism/pathway, PMID list, source notes, expression directions, evidence type, druggability flag, and score. Static export places these records under each gene in `site/genes.json`; the page searches and displays them and includes them in CSV downloads. A source association denotes inclusion in the authors' curated platinum-resistance dataset, not a universal or independently verified resistance effect.

## GEAR cancer-drug enrichment import

Run `python gene_database.py import-gear-xlsx --input data/source/gear_supplementary_table_i_2017.xlsx --sheet L` with the converted copy of Wang et al.'s Supplementary Table I. Worksheet `L` is the ATC category for antineoplastic and immunomodulating agents. The importer splits the `Genes` field and creates one source record per distinct symbol, with all corresponding enrichment terms and statistics retained in `raw_values_json`.

The current import contains 589 distinct gene records and adds 283 gene identities after exact or approved-symbol matching. The source article reports 635 genes associated with cancer drugs overall, but the imported supplement is a category-level functional-enrichment table. Its rows do not identify the individual drug associated with a gene. The site marks that scope, and the source does not overwrite gene-level cancer or mechanism fields. The article and supplement are CC BY 4.0; the source card links to the article, original file, and license.

## Annotation refresh

1. Resolve the workbook symbol against HGNC by exact approved symbol.
2. If no direct match exists, try previous symbol and then alias searches; ambiguous aliases are flagged.
3. Use the HGNC record as the source for approved symbol, HGNC ID, Entrez ID, Ensembl ID, name, and cytoband.
4. Fetch the NCBI Gene summary by Entrez ID and compare the reported name.
5. Fetch MyGene.info by Entrez ID, require human taxonomy when supplied, and compare symbol.
6. Look up the Ensembl stable ID and save chromosome, start, end, assembly, and derived gene span length.
7. Compare source coordinates with the returned Ensembl location and put material discrepancies in review notes.
8. Optionally retrieve the full genomic span and compute GC percentage over A/C/G/T bases.
9. Store each response in `annotation_snapshots`, then update the current flattened fields in `genes`.

`HGNC` is treated as the main nomenclature source. NCBI and MyGene are comparison sources. Ensembl is the coordinate source. The script does not overwrite the user's input symbol with the approved one; both values are retained.

## Literature collection

For each input symbol, the script searches PubMed title/abstract text for the symbol plus resistance/chemotherapy terms and a cancer term. It fetches metadata and abstracts for returned PMIDs in batches. The exact query is saved on each `evidence` row. Repeated runs preserve review status and notes while refreshing the last-seen date.

Automated search can miss papers, retrieve false positives, and fail to disambiguate short/overlapping symbols. A candidate link describes search retrieval only. A reviewer should inspect the full paper, cancer context, treatment, assay/model, intervention, and direction of the gene alteration before accepting a claim.

## Error handling and caching

- API requests have timeouts and bounded exponential retry for network failures, 429 responses, and 5xx responses.
- HTTP 429 waits for `Retry-After` when supplied.
- Per-host request spacing prevents tight request loops.
- Successful responses and server-side HTTP errors are cached in SQLite, excluding the API key from the cache key.
- API/network exceptions become `REVIEW` or run errors, depending on the step; cached responses can be bypassed with `--refresh`.
- `update_runs` records summaries, not secrets.

## Updating the website

1. Run `sync-annotations` and `collect-pubmed` on a machine with Python, dependencies, and network access.
2. Import or refresh curated records with `python gene_database.py import-curated-xlsx` and `python gene_database.py import-gear-xlsx`.
3. Review new evidence candidates in Excel and import review decisions.
4. Run `python gene_database.py export-static`.
5. Commit the source workbooks and updated `data/cancer_resistance.sqlite`, `site/genes.json`, `site/gear-enrichment.json`, and `site/metadata.json` to the GitHub repository.
6. GitHub Actions publishes the `site/` directory when the configured source branch is updated.

The database file remains a local source of truth unless a managed database service is added. The GitHub Pages site does not expose API keys and is read only.
