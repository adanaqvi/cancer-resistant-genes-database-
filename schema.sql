PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS genes (
    gene_id INTEGER PRIMARY KEY,
    source_key TEXT NOT NULL UNIQUE,
    serial_no TEXT,
    symbol TEXT NOT NULL,
    gene_full_name TEXT,
    hgnc_id TEXT,
    ncbi_gene_id TEXT,
    cytoband TEXT,
    approved_symbol TEXT,
    ensembl_gene_id TEXT,
    chromosome TEXT,
    genomic_start INTEGER,
    genomic_end INTEGER,
    gene_length_bp INTEGER,
    gc_content_pct REAL,
    cancer_type TEXT,
    resistance_mechanism TEXT,
    source_file TEXT,
    original_serial_no TEXT,
    source_values_json TEXT NOT NULL DEFAULT '{}',
    validation_status TEXT DEFAULT 'IMPORTED',
    validation_notes TEXT DEFAULT '',
    imported_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_genes_symbol ON genes(symbol COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_genes_entrez ON genes(ncbi_gene_id);
CREATE INDEX IF NOT EXISTS idx_genes_hgnc ON genes(hgnc_id);

-- Curated literature datasets are kept separately from the one-row-per-gene
-- identity table so that source-specific claims, scope, and evidence survive
-- when a gene appears in more than one dataset.
CREATE TABLE IF NOT EXISTS curated_sources (
    source_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    citation TEXT NOT NULL,
    doi TEXT,
    article_url TEXT NOT NULL,
    supplementary_url TEXT,
    license TEXT,
    license_url TEXT,
    source_file TEXT,
    imported_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS curated_gene_records (
    record_id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES curated_sources(source_id) ON DELETE CASCADE,
    gene_id INTEGER NOT NULL REFERENCES genes(gene_id) ON DELETE CASCADE,
    source_record_key TEXT NOT NULL,
    source_row_number INTEGER,
    source_gene_symbol TEXT NOT NULL,
    ncbi_gene_id TEXT,
    uniprot_id TEXT,
    uniprot_symbol TEXT,
    alternate_ids TEXT,
    protein_name TEXT,
    function_text TEXT,
    mechanism_text TEXT,
    pmids_text TEXT,
    notes_text TEXT,
    expression_in_resistant TEXT,
    expression_promoting_resistance TEXT,
    expression_after_treatment TEXT,
    druggable TEXT,
    supporting_data_source TEXT,
    source_score REAL,
    raw_values_json TEXT NOT NULL DEFAULT '{}',
    imported_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_id, source_record_key)
);

CREATE INDEX IF NOT EXISTS idx_curated_records_gene ON curated_gene_records(gene_id);
CREATE INDEX IF NOT EXISTS idx_curated_records_symbol ON curated_gene_records(source_gene_symbol COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_curated_records_ncbi ON curated_gene_records(ncbi_gene_id);

CREATE TABLE IF NOT EXISTS annotation_snapshots (
    snapshot_id INTEGER PRIMARY KEY,
    gene_id INTEGER NOT NULL REFERENCES genes(gene_id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    assembly TEXT,
    status TEXT NOT NULL,
    notes TEXT DEFAULT '',
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_annotation_gene_source
    ON annotation_snapshots(gene_id, source, fetched_at);

CREATE TABLE IF NOT EXISTS papers (
    pmid TEXT PRIMARY KEY,
    title TEXT,
    doi TEXT,
    journal TEXT,
    publication_year INTEGER,
    publication_date TEXT,
    abstract TEXT,
    pubmed_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id INTEGER PRIMARY KEY,
    gene_id INTEGER NOT NULL REFERENCES genes(gene_id) ON DELETE CASCADE,
    pmid TEXT NOT NULL REFERENCES papers(pmid) ON DELETE CASCADE,
    search_query TEXT NOT NULL,
    evidence_status TEXT NOT NULL DEFAULT 'candidate'
        CHECK (evidence_status IN ('candidate', 'needs_review', 'included', 'excluded')),
    reviewer_notes TEXT DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    UNIQUE(gene_id, pmid)
);

CREATE INDEX IF NOT EXISTS idx_evidence_gene_status ON evidence(gene_id, evidence_status);

CREATE TABLE IF NOT EXISTS api_cache (
    source TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    PRIMARY KEY(source, cache_key)
);

CREATE TABLE IF NOT EXISTS update_runs (
    run_id INTEGER PRIMARY KEY,
    task TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    attempted INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    details TEXT DEFAULT ''
);
