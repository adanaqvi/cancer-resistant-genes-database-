# Data dictionary

The production source of truth is `data/cancer_resistance.sqlite`. The static site exports the `genes` table plus nested source-linked records from `curated_gene_records`. Excel exports are for review and sharing, not a separate authoritative database.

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

## `curated_sources`

One row per imported literature dataset. It records a stable source key, dataset title, citation, DOI, article and supplement links, license, source workbook filename, and import timestamps.

## `curated_gene_records`

One row per gene record in a curated dataset. Huang et al. Table S1 contributes 937 rows, and GEAR ATC L enrichment contributes 589 rows. These records remain separate from `genes` so source-specific evidence does not overwrite other source annotations. A gene may have records in both sources.

| Column | Meaning |
|---|---|
| `source_id` | Foreign key to the dataset citation and license in `curated_sources` |
| `gene_id` | Related normalized gene identity in `genes` |
| `source_record_key`, `source_row_number` | Stable source table row key and worksheet row number |
| `source_gene_symbol`, `ncbi_gene_id`, `uniprot_id`, `uniprot_symbol`, `alternate_ids` | Source-provided gene identifiers |
| `protein_name`, `function_text` | Source-provided protein name/function; GEAR uses the function field for a count summary |
| `mechanism_text` | Source-provided mechanism or pathway when available (Huang Table S1 is platinum-specific) |
| `pmids_text`, `notes_text` | Source PMID list and source-specific context/curation notes |
| `expression_in_resistant`, `expression_promoting_resistance`, `expression_after_treatment` | Platinum-related expression directions when supplied by Huang et al.; blank for GEAR |
| `druggable`, `supporting_data_source`, `source_score` | Source annotations when supplied; blank where a source does not provide them |
| `raw_values_json` | Full source context. Huang records store the source row; GEAR records store all matching ATC L enrichment terms and their statistics for that gene |
| `imported_at`, `updated_at` | UTC timestamps |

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

`site/genes.json` exports gene IDs and annotations plus a `curated_records` array for each gene. GEAR records carry compact worksheet-row references so the gene snapshot stays small. `site/gear-enrichment.json` stores each shared enrichment term once and maps gene IDs to the matching source rows; the GEAR card displays the ATC L category and term-level metrics and states that the sheet does not give individual drug-gene links. `site/metadata.json` stores gene and curated record counts, dataset citations and license, generation time, source, and assembly note.
