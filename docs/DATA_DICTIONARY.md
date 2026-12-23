# Data dictionary

The production source of truth is `data/cancer_resistance.sqlite`. The static site uses a flattened export of the `genes` table. Excel exports are for review and sharing, not a separate authoritative database.

## `genes`

One row per imported human gene identity.

| Column | Meaning |
|---|---|
| `gene_id` | Internal integer key used by this database |
| `source_key` | Stable import/upsert key, usually `HGNC:<number>`, then `NCBI:<number>`, then normalized symbol |
| `serial_no` | Workbook serial number |
| `symbol` | Input symbol from the source workbook |
| `gene_full_name` | Gene name from the workbook, replaced with HGNC's current name on successful annotation refresh |
| `hgnc_id` | HGNC stable gene identifier |
| `ncbi_gene_id` | NCBI/Entrez Gene identifier |
| `cytoband` | Chromosome band as given by HGNC or NCBI |
| `approved_symbol` | Current HGNC approved gene symbol |
| `ensembl_gene_id` | Ensembl stable gene identifier from HGNC |
| `chromosome` | Ensembl sequence-region name |
| `genomic_start`, `genomic_end` | Ensembl gene-span coordinates, 1-based inclusive as returned by lookup |
| `gene_length_bp` | Gene-span length, calculated as end minus start plus one |
| `gc_content_pct` | GC percent for the Ensembl genomic span if recomputed, otherwise imported workbook value |
| `cancer_type` | Cancer/disease text from the workbook; not automatically evaluated |
| `resistance_mechanism` | Mechanism text from the workbook; not automatically evaluated |
| `source_file` | Workbook provenance field |
| `original_serial_no` | Source record serial number |
| `source_values_json` | Original imported row values keyed by source header |
| `validation_status` | `IMPORTED`, `OK`, `UPDATED`, `REVIEW`, or `NOT_FOUND` |
| `validation_notes` | Notes about symbol resolution, source mismatches, or API failures |
| `imported_at`, `updated_at` | UTC timestamps for local database changes |

## `annotation_snapshots`

Append-only record of fetched source objects.

| Column | Meaning |
|---|---|
| `snapshot_id` | Internal snapshot key |
| `gene_id` | Related gene |
| `source` | `HGNC`, `NCBI Gene`, `MyGene.info`, `Ensembl`, or `Ensembl sequence` |
| `fetched_at` | UTC retrieval timestamp |
| `assembly` | Ensembl assembly when known, usually GRCh38 |
| `status` | Snapshot fetch status |
| `notes` | Resolution method or related note |
| `payload_json` | Stored source JSON or a short sequence summary; full DNA sequence is not stored |

## `papers`

One row per PubMed ID. Fields include title, DOI, journal, publication year/date, abstract, PubMed link, and last fetch time. PMIDs are primary keys.

## `evidence`

One candidate evidence link per gene and PMID.

| Column | Meaning |
|---|---|
| `evidence_id` | Stable review-row ID used to round-trip decisions from Excel |
| `gene_id`, `pmid` | Linked gene and paper |
| `search_query` | PubMed search expression that found the paper |
| `evidence_status` | `candidate`, `needs_review`, `included`, or `excluded` |
| `reviewer_notes` | Human-entered reason or excerpt/location pointer |
| `first_seen_at`, `last_seen_at` | First and latest candidate collection timestamps |

## `api_cache`

Cached API responses keyed by source and normalized request, excluding the NCBI API key. HTTP error responses are cached too to avoid rapid repeat requests; `--refresh` forces a new request.

## `update_runs`

Run history for annotation and PubMed collection: task, start/end time, status, attempted/updated/error counts, and run details.

## Static site fields

`site/genes.json` exports the `genes` fields used by the page: gene ID and serial, symbols/names, HGNC/NCBI/Ensembl IDs, cytoband and coordinates, length and GC, cancer/mechanism text, and validation status/notes. `site/metadata.json` stores record count, generation time, source, and assembly note.
