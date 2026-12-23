# Cancer Resistance Gene Database

A local SQLite database and read only web catalogue for a curated list of cancer resistance associated genes. The project imports the Excel source, validates gene identifiers against public annotation services, collects PubMed records as review candidates, and exports a searchable static site.

## Current site

The `site/` folder is a static GitHub Pages site. It lets readers search gene symbols, IDs, cancer/disease terms, and resistance mechanism notes; filter by annotation status; expand gene annotations; and download the visible rows as CSV. Its JSON snapshot contains 393 genes from the source workbook.

The site is a read only snapshot. It does not write review decisions or query external APIs in a visitor's browser. Refresh the local database, export the static files, and publish a new deployment to update the site.

## Project contents

| Path | Purpose |
|---|---|
| `gene_database.py` | CLI for workbook import, API annotation refresh, PubMed collection, and exports |
| `schema.sql` | SQLite schema and indexes |
| `data/cancer_resistance.sqlite` | Current local database seeded with the workbook's 393 rows |
| `data/source/` | Source workbook copy used for reproducible imports |
| `site/index.html`, `site/app.js` | Static catalogue interface |
| `site/genes.json`, `site/metadata.json` | Static data snapshot served by the site |
| `reports/` | Generated Excel review exports |
| `docs/DATA_DICTIONARY.md` | Table and column meanings |
| `docs/PIPELINE.md` | Collection, validation, provenance, and review methods |
| `.github/workflows/pages.yml` | GitHub Pages build and deployment workflow |

## Data sources and responsibilities

| Service | What this project requests | Main use |
|---|---|---|
| [HGNC REST](https://www.genenames.org/help/rest/) | Approved human symbol, HGNC ID, gene name, Entrez and Ensembl cross references, location | Main symbol and cross-reference authority; alias resolution |
| [NCBI Gene E-utilities](https://eutilities.github.io/site/Reference_Guide/a_reference/) | Gene summary by Entrez ID; PubMed search and article XML | Cross-check IDs/names and identify literature candidates |
| [Ensembl REST](https://rest.ensembl.org/documentation/) | Lookup by stable Ensembl ID; optionally gene-span genomic sequence | GRCh38 chromosome coordinates, length, optional GC calculation |
| [MyGene.info v3](https://docs.mygene.info/en/latest/) | Annotation by Entrez Gene ID | Additional cross-check and convenient combined annotation |

HGNC, NCBI Gene, Ensembl, and MyGene provide gene identity/annotation context. They do not establish that a gene causes resistance in a cancer or to a treatment. The workbook's resistance notes are imported as supplied. PubMed results are saved as candidate papers and require human reading and review before evidence is marked included.

## Start locally

Use Python 3.10 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Initialize the database and import the source workbook:

```bash
python gene_database.py init
python gene_database.py import-xlsx \
  --input data/source/cancer_resistance_genes_merged_393.xlsx \
  --sheet "Final Genes"
```

The importer uses HGNC/NCBI IDs as stable keys when present and refreshes the source fields on a later import. Source column values are retained as JSON in each gene row.

## Smoke run and full collection

Use a small run first. It checks annotation calls for the first five genes, searches PubMed candidates for those genes, and creates a review export:

```bash
python gene_database.py sync-annotations --limit 5
python gene_database.py collect-pubmed --limit 5 --days 365
python gene_database.py export-xlsx
python gene_database.py export-static
```

The commands without `--limit` process the full list:

```bash
python gene_database.py sync-annotations
python gene_database.py collect-pubmed --days 365
python gene_database.py export-xlsx
python gene_database.py export-static
```

`sync-annotations` leaves the existing GC values alone by default. Add `--include-gc` to retrieve each gene's Ensembl genomic span and recompute GC fraction. This can add time and large responses for long genes. Use `--refresh` to bypass cached API responses. A rerun uses stored cache entries by default.

## Review PubMed evidence

The PubMed search combines the gene symbol with cancer and resistance/chemotherapy terms. It saves PMIDs, title, abstract, journal, year, DOI when available, PubMed URL, and the exact query. Each gene/PMID pair is unique, so repeat collection updates the existing candidate instead of duplicating it.

Open `reports/cancer_resistance_database.xlsx`. In the `Evidence` sheet, set `evidence_status` to one of:

- `candidate` — found by automated search and not yet reviewed
- `needs_review` — a reviewer wants another look
- `included` — a reviewer read the source and accepts it for the project's evidence criteria
- `excluded` — a reviewer read the source and excludes it

Use `reviewer_notes` to record a concise reason or a pointer to the relevant passage. Import edited decisions with:

```bash
python gene_database.py import-review-xlsx \
  --input reports/cancer_resistance_database.xlsx
```

Automated retrieval is not evidence assessment. A search result should not be described as confirmed resistance evidence until the paper and its context have been reviewed. Also check whether a report is about acquired or intrinsic resistance, a specific drug, a cancer context, and a gene alteration/expression direction.

## API contact and rate behavior

NCBI E-utilities accept `tool` and `email` parameters; include a working contact email with `--email` or `NCBI_EMAIL`. An API key is optional at the collection scale here. If needed, set `NCBI_API_KEY` in the environment; avoid committing credentials. Requests are throttled per host, retried for transient failures, and cached in SQLite. The client honors `Retry-After` when the server sends it. HGNC asks users to stay below 10 REST requests per second; this client uses a slower rate.

Examples:

```bash
export NCBI_EMAIL="researcher@example.org"
export NCBI_API_KEY="your-key-if-you-have-one"
python gene_database.py sync-annotations
python gene_database.py collect-pubmed --days 45
```

## Vercel alternative

The `site/` folder can also be deployed as a static Vercel project. Vercel Functions do not provide a persistent writable filesystem for SQLite. A Vercel-hosted version with shared edits or server-side API updates would need hosted Postgres and a backend API.

## Scientific provenance and limitations

- The input workbook is a merged, curated dataset; the pipeline does not independently review the original cancer/resistance claims.
- Ensembl coordinates are stored with their assembly name in `annotation_snapshots`; coordinate comparisons are meaningful only when assemblies match.
- Gene length is `end - start + 1` for the Ensembl gene span and includes introns. It is not transcript or coding sequence length.
- GC is calculated from the Ensembl gene genomic span and ignores ambiguous bases in the denominator.
- Database annotations can change upstream. Retrieval timestamps and raw JSON snapshots are retained so changes can be traced.
- A missing or mismatched API record is written to the validation notes; it should be reviewed before changing a source value.
- Do not use this educational/research catalogue as clinical guidance or as a clinical decision system.

## Citation and licensing

Follow the terms and citation guidance of each source service when redistributing its data. The project does not currently assign a license to the merged workbook or the combined database. Before redistributing the source workbook or derived annotations, confirm the rights and licenses for the component source files and data providers. Cite primary articles by PMID/DOI when documenting a resistance claim.

## More detail

- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Pipeline and methods](docs/PIPELINE.md)
- [GitHub Pages deployment](docs/GITHUB_PAGES.md)
