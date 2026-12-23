# Pipeline and methods

## Data flow

```mermaid
flowchart LR
  W[Excel workbook] --> I[Import and preserve source values]
  I --> DB[(SQLite)]
  DB --> H[HGNC symbol resolution]
  H --> N[NCBI Gene cross-check]
  H --> M[MyGene cross-check]
  H --> E[Ensembl GRCh38 lookup]
  DB --> P[PubMed candidate search]
  P --> R[Human review in Excel]
  R --> DB
  DB --> X[Excel reports]
  DB --> S[Static JSON snapshot]
  S --> G[GitHub Pages]
```

## Import

The importer locates the row headed `Gene Symbol`, then maps columns by their labels. It preserves all source values in `source_values_json`. It uses HGNC ID as its preferred stable key, then NCBI Gene ID, then a normalized symbol. Re-importing updates source notes and labels on existing keys. It does not delete a gene row that disappears from a later workbook; removals require an explicit curation decision.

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
2. Review new evidence candidates in Excel and import review decisions.
3. Run `python gene_database.py export-static`.
4. Commit `site/genes.json` and `site/metadata.json` to the GitHub repository.
5. GitHub Actions publishes the `site/` directory when the configured source branch is updated.

The database file remains a local source of truth unless a managed database service is added. The GitHub Pages site does not expose API keys and is read only.
