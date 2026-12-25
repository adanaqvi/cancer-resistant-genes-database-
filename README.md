# Cancer Resistance Gene Database

A local SQLite database and read only web catalogue for a curated list of cancer resistance associated genes. The project imports the Excel source, validates gene identifiers against public annotation services, collects PubMed records as review candidates, and exports a searchable static site.

## Current site

The `site/` folder is a static GitHub Pages site. It lets readers search gene symbols, IDs, cancer/disease terms, resistance mechanism notes, and curated evidence; filter by annotation status; sort by source order, symbol, or information completeness; expand gene annotations and source-specific evidence; and download visible rows as CSV. The snapshot contains 1,370 gene identities and 1,526 curated source records across 1,269 genes. These include 937 source-level platinum records from Huang et al. and 589 gene records from GEAR's cancer-drug (ATC L) enrichment sheet. The source sets overlap.

The site is a read only snapshot. It does not write review decisions or query external APIs in a visitor's browser. Refresh the local database, export the static files, and publish a new deployment to update the site.

## Project contents

| Path | Purpose |
|---|---|
| `gene_database.py` | CLI for workbook import, API annotation refresh, PubMed collection, and exports |
| `schema.sql` | SQLite schema and indexes |
| `data/cancer_resistance.sqlite` | Current local database with the original workbook and both curated expansion sources |
| `data/source/cancer_resistance_genes_merged_393.xlsx` | Original 393-gene workbook |
| `data/source/platinum_resistance_genes_huang_2021.xlsx` | CC BY 4.0 supplementary Table S1 used for the expansion |
| `data/source/gear_supplementary_table_i_2017.xls` | Original GEAR Supplementary Table I downloaded from PMC |
| `data/source/gear_supplementary_table_i_2017.xlsx` | Converted workbook used by the GEAR importer |
| `site/index.html`, `site/app.js` | Static catalogue interface |
| `site/genes.json`, `site/gear-enrichment.json`, `site/metadata.json` | Static data snapshot and shared GEAR term metrics served by the site |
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

The curated platinum-resistance dataset is Huang et al. 2021, [Oncogene](https://doi.org/10.1038/s41388-021-02055-2), Supplementary Table S1. It contributes 937 human gene/protein records with source-specific mechanisms, expression directions, evidence types, notes, scores, and PMIDs. Its claims concern platinum treatment and the cancer/model described by the cited evidence; they do not imply a universal effect for each gene. The supplement is distributed with the article's [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).

The second expansion uses Wang et al.'s [GEAR database article](https://doi.org/10.1038/srep44085) and [Supplementary Table I](https://pmc.ncbi.nlm.nih.gov/articles/PMC5353689/bin/srep44085-s1.xls), distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The importer reads worksheet `L`, the ATC category for antineoplastic and immunomodulating agents. It adds 589 gene records for symbols listed in one or more functional-enrichment terms; 283 are new rows after matching the current or approved symbol. The article describes 635 genes associated with cancer drugs overall, while this particular supplement is an aggregate enrichment table. It does not identify the individual drug associated with each gene, so the site shows this category-level scope and does not present it as a drug-specific claim.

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

Import the curated platinum-resistance supplement as a separate source-linked record set:

```bash
python gene_database.py import-curated-xlsx \
  --input data/source/platinum_resistance_genes_huang_2021.xlsx \
  --sheet "Supplemental Table S1"
python gene_database.py export-static
```

The importer links records to existing genes by NCBI Gene ID first, then by an unambiguous matching symbol; unmatched IDs create new gene rows. It preserves each source record's mechanisms, expression directions, evidence type, score, notes, alternate identifiers, and PMID list. Source claims stay in `curated_gene_records` and do not overwrite the original workbook's cancer or mechanism text. The import can be rerun safely to refresh the same source records.

Import the GEAR cancer-drug enrichment sheet:

```bash
python gene_database.py import-gear-xlsx \
  --input data/source/gear_supplementary_table_i_2017.xlsx \
  --sheet L
python gene_database.py export-static
```

GEAR records are deduplicated by gene symbol (including exact approved-symbol matches) and kept separately from gene-level annotations. Each record retains every enrichment term and its reported statistics in `raw_values_json`. A GEAR record means the symbol appears in the aggregate ATC L enrichment table; it does not establish an association with a particular drug.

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

- The original input workbook is a merged, curated dataset; the pipeline does not independently review those cancer/resistance claims.
- Huang et al.'s platinum dataset is preserved as source-level records. Its paper describes manual curation of more than 900 genes/proteins and more than 800 publications. PMID links and the article citation remain attached to those records; the importer does not reinterpret or validate the claims.
- The GEAR enrichment records are an aggregate category-level source. The supplementary sheet contains term-level gene lists but no individual drug-gene mapping; see the source card and stored term metrics before interpreting a gene record.
- Ensembl coordinates are stored with their assembly name in `annotation_snapshots`; coordinate comparisons are meaningful only when assemblies match.
- Gene length is `end - start + 1` for the Ensembl gene span and includes introns. It is not transcript or coding sequence length.
- GC is calculated from the Ensembl gene genomic span and ignores ambiguous bases in the denominator.
- Database annotations can change upstream. Retrieval timestamps and raw JSON snapshots are retained so changes can be traced.
- A missing or mismatched API record is written to the validation notes; it should be reviewed before changing a source value.
- Do not use this educational/research catalogue as clinical guidance or as a clinical decision system.

## Citation and licensing

Huang et al.'s article and supplementary Table S1, and Wang et al.'s GEAR article and Supplementary Table I, are included with attribution under CC BY 4.0. Cite the latter as Wang YY, Chen WH, Xiao PP, et al. *GEAR: A database of Genomic Elements Associated with drug Resistance*. Scientific Reports. 2017;7:44085. doi: [10.1038/srep44085](https://doi.org/10.1038/srep44085). Other API-derived annotations and the original merged workbook retain their provider/source terms; the project does not assign a blanket license to the combined database. Cite the supporting PMID/DOI when documenting a resistance claim.

## More detail

- [Data dictionary](docs/DATA_DICTIONARY.md)
- [Pipeline and methods](docs/PIPELINE.md)
- [GitHub Pages deployment](docs/GITHUB_PAGES.md)
