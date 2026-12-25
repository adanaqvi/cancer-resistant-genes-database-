#!/usr/bin/env python3
"""Build and update a local cancer resistance gene database."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

try:
    import requests
except ImportError:  # Local import/export commands do not require API access.
    requests = None

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill


ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "cancer_resistance.sqlite"
DEFAULT_INPUT = ROOT / "data" / "source" / "cancer_resistance_genes_merged_393.xlsx"
DEFAULT_CURATED_INPUT = ROOT / "data" / "source" / "platinum_resistance_genes_huang_2021.xlsx"
DEFAULT_GEAR_INPUT = ROOT / "data" / "source" / "gear_supplementary_table_i_2017.xlsx"
DEFAULT_EXPORT = ROOT / "reports" / "cancer_resistance_database.xlsx"
HGNC_URL = "https://rest.genenames.org"
ENSEMBL_URL = "https://rest.ensembl.org"
EUTILS_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MYGENE_URL = "https://mygene.info/v3"
COORD_RE = re.compile(r"chr([A-Za-z0-9]+)\s*:\s*([\d,]+)\s*-\s*([\d,]+)", re.I)
STANDARD_CONTIGS = {str(i) for i in range(1, 23)} | {"X", "Y", "MT"}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value).strip()
    return text or None


def numeric(value, kind=float):
    text = clean_text(value)
    if text is None:
        return None
    try:
        number = float(text.replace(",", ""))
        return int(number) if kind is int else number
    except (TypeError, ValueError):
        return None


def parse_coord(value):
    match = COORD_RE.search(clean_text(value) or "")
    if not match:
        return None
    return match.group(1).upper(), int(match.group(2).replace(",", "")), int(match.group(3).replace(",", ""))


def database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    conn.executescript(schema)
    return conn


def init_command(args):
    conn = database(args.db)
    conn.close()
    print("Initialized", args.db)


def header_index(headers, prefix: str, required=True):
    for index, name in enumerate(headers):
        if name and str(name).strip().lower().startswith(prefix.lower()):
            return index
    if required:
        raise ValueError("Required column starting with %r was not found; headers: %s" % (prefix, headers))
    return None


def workbook_rows(path: Path, sheet_name: str):
    if not path.exists():
        raise FileNotFoundError("Workbook not found: %s" % path)
    book = load_workbook(path, read_only=True, data_only=True)
    if sheet_name not in book.sheetnames:
        raise ValueError("Sheet %r not found; available sheets: %s" % (sheet_name, book.sheetnames))
    sheet = book[sheet_name]
    rows = sheet.iter_rows(values_only=True)
    header = None
    data_rows = []
    for row_number, row in enumerate(rows, start=1):
        if row_number <= 15 and any(clean_text(value) == "Gene Symbol" for value in row):
            header = [clean_text(value) for value in row]
            break
    if header is None:
        book.close()
        raise ValueError("Could not find a header row containing 'Gene Symbol' in the first 15 rows")
    # The header is on row 1 in the supplied workbook. Start a fresh iterator and skip through it.
    rows = sheet.iter_rows(values_only=True)
    for row in rows:
        if any(clean_text(value) == "Gene Symbol" for value in row):
            break
    indices = {
        "serial_no": header_index(header, "S.No", required=False),
        "symbol": header_index(header, "Gene Symbol"),
        "gene_full_name": header_index(header, "Gene Full Name", required=False),
        "hgnc_id": header_index(header, "HGNC ID"),
        "ncbi_gene_id": header_index(header, "NCBI Gene ID"),
        "cytoband": header_index(header, "Chromosome Location"),
        "approved_symbol": header_index(header, "HUGO Approved Symbol", required=False),
        "coordinates": header_index(header, "Genomic Coordinates"),
        "gene_length_bp": header_index(header, "Gene Length"),
        "gc_content_pct": header_index(header, "GC Content"),
        "cancer_type": header_index(header, "Cancer Type", required=False),
        "resistance_mechanism": header_index(header, "Resistance Mechanism", required=False),
        "source_file": header_index(header, "Source File", required=False),
        "original_serial_no": header_index(header, "Original S.No", required=False),
    }
    for row in rows:
        symbol = clean_text(row[indices["symbol"]] if indices["symbol"] < len(row) else None)
        if not symbol:
            continue
        record = {}
        for field, index in indices.items():
            record[field] = clean_text(row[index]) if index is not None and index < len(row) else None
        record["gene_length_bp"] = numeric(record["gene_length_bp"], int)
        record["gc_content_pct"] = numeric(record["gc_content_pct"], float)
        record["source_values_json"] = json.dumps(
            {str(header[i]): clean_text(row[i]) for i in range(min(len(header), len(row))) if header[i]},
            ensure_ascii=False,
        )
        record["coord"] = parse_coord(record.pop("coordinates"))
        data_rows.append(record)
    book.close()
    return data_rows


def import_xlsx(args):
    conn = database(args.db)
    rows = workbook_rows(args.input, args.sheet)
    inserted = updated = 0
    for record in rows:
        hgnc_id = record.get("hgnc_id")
        entrez_id = record.get("ncbi_gene_id")
        symbol = record["symbol"]
        source_key = ("HGNC:" + hgnc_id.split(":")[-1]) if hgnc_id else (
            "NCBI:" + entrez_id if entrez_id else "SYMBOL:" + symbol.upper())
        coord = record.get("coord")
        chromosome, start, end = coord if coord else (None, None, None)
        values = (
            source_key, record.get("serial_no"), symbol, record.get("gene_full_name"), hgnc_id,
            entrez_id, record.get("cytoband"), record.get("approved_symbol"), None,
            chromosome, start, end, record.get("gene_length_bp"), record.get("gc_content_pct"),
            record.get("cancer_type"), record.get("resistance_mechanism"), record.get("source_file"),
            record.get("original_serial_no"), record["source_values_json"], now_utc(), now_utc(),
        )
        existing = conn.execute("SELECT gene_id FROM genes WHERE source_key = ?", (source_key,)).fetchone()
        if existing:
            conn.execute(
                """UPDATE genes SET serial_no=?, symbol=?, gene_full_name=?, cancer_type=?,
                   resistance_mechanism=?, source_file=?, original_serial_no=?, source_values_json=?,
                   updated_at=? WHERE gene_id=?""",
                (record.get("serial_no"), symbol, record.get("gene_full_name"), record.get("cancer_type"),
                 record.get("resistance_mechanism"), record.get("source_file"),
                 record.get("original_serial_no"), record["source_values_json"], now_utc(), existing[0]),
            )
            updated += 1
        else:
            conn.execute(
                """INSERT INTO genes (source_key, serial_no, symbol, gene_full_name, hgnc_id,
                   ncbi_gene_id, cytoband, approved_symbol, ensembl_gene_id, chromosome, genomic_start,
                   genomic_end, gene_length_bp, gc_content_pct, cancer_type, resistance_mechanism,
                   source_file, original_serial_no, source_values_json, imported_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                values,
            )
            inserted += 1
    conn.commit()
    conn.close()
    print("Imported %d genes (%d new, %d refreshed source rows)" % (len(rows), inserted, updated))


def curated_workbook_rows(path: Path, sheet_name: str):
    """Read the gene-level rows from Huang et al.'s supplementary Table S1."""
    if not path.exists():
        raise FileNotFoundError("Workbook not found: %s" % path)
    book = load_workbook(path, read_only=True, data_only=True)
    if sheet_name not in book.sheetnames:
        raise ValueError("Sheet %r not found; available sheets: %s" % (sheet_name, book.sheetnames))
    sheet = book[sheet_name]
    header_row_number = None
    header = None
    for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
        values = [clean_text(value) for value in row]
        if "HUGO Gene symbol" in values and "NCBI link" in values:
            header_row_number = row_number
            header = values
            break
        if row_number >= 20:
            break
    if header is None:
        book.close()
        raise ValueError("Could not find the Table S1 header with 'HUGO Gene symbol' and 'NCBI link'")

    def index_for(prefix, required=False):
        for index, name in enumerate(header):
            if name and name.strip().lower().startswith(prefix.lower()):
                return index
        if required:
            raise ValueError("Required Table S1 column starting with %r was not found" % prefix)
        return None

    indices = {
        "source_record_key": index_for("Index"),
        "ncbi_gene_id": index_for("NCBI link"),
        "uniprot_id": index_for("Uniprot link"),
        "source_gene_symbol": index_for("HUGO Gene symbol", True),
        "uniprot_symbol": index_for("Uniprot Gene symbol"),
        "alternate_ids": index_for("Alternate IDs"),
        "protein_name": index_for("Protein name"),
        "function_text": index_for("Function"),
        "mechanism_text": index_for("Putative mechanism associated with Pt-resistance"),
        "pmids_text": index_for("PMID"),
        "notes_text": index_for("Notes"),
        "expression_in_resistant": index_for("Up / down in Pt-resistant cells"),
        "expression_promoting_resistance": index_for("Up / down to promote Pt-resistance"),
        "expression_after_treatment": index_for("Up / down after Pt-treatment"),
        "druggable": index_for("Druggable"),
        "supporting_data_source": index_for("Source of the supporting data"),
        "source_score": index_for("Scores"),
    }
    records = []
    for row_number, row in enumerate(sheet.iter_rows(min_row=header_row_number + 1, values_only=True), start=header_row_number + 1):
        symbol_index = indices["source_gene_symbol"]
        symbol = clean_text(row[symbol_index] if symbol_index < len(row) else None)
        if not symbol:
            continue
        record = {field: clean_text(row[index] if index is not None and index < len(row) else None)
                  for field, index in indices.items() if field != "source_score" and field != "source_record_key"}
        record["source_row_number"] = row_number
        supplied_key = clean_text(row[indices["source_record_key"]] if indices["source_record_key"] is not None and indices["source_record_key"] < len(row) else None)
        record["source_record_key"] = supplied_key or (record["ncbi_gene_id"] or symbol.upper())
        record["source_score"] = numeric(row[indices["source_score"]] if indices["source_score"] is not None and indices["source_score"] < len(row) else None)
        record["raw_values_json"] = json.dumps(
            {str(header[i]): clean_text(row[i]) for i in range(min(len(header), len(row))) if header[i]},
            ensure_ascii=False,
        )
        records.append(record)
    book.close()
    return records


def import_curated_xlsx(args):
    source_id = "huang-2021-platinum-resistance"
    source_title = "A highly annotated database of genes associated with platinum resistance in cancer"
    source_citation = (
        "Huang D, Savage SR, Calinawan AP, et al. A highly annotated database of genes associated "
        "with platinum resistance in cancer. Oncogene. 2021;40:6395–6405."
    )
    source_url = "https://doi.org/10.1038/s41388-021-02055-2"
    supplementary_url = (
        "https://media.springernature.com/original/springer-static/esm/"
        "art%3A10.1038%2Fs41388-021-02055-2/MediaObjects/41388_2021_2055_MOESM1_ESM.xlsx"
    )
    source_file = args.input.name
    records = curated_workbook_rows(args.input, args.sheet)
    conn = database(args.db)
    stamp = now_utc()
    conn.execute(
        """INSERT INTO curated_sources (source_id,title,citation,doi,article_url,supplementary_url,
           license,license_url,source_file,imported_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(source_id) DO UPDATE SET title=excluded.title,citation=excluded.citation,
           doi=excluded.doi,article_url=excluded.article_url,supplementary_url=excluded.supplementary_url,
           license=excluded.license,license_url=excluded.license_url,source_file=excluded.source_file,
           updated_at=excluded.updated_at""",
        (source_id, source_title, source_citation, "10.1038/s41388-021-02055-2", source_url,
         supplementary_url, "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/",
         source_file, stamp, stamp),
    )
    inserted_genes = linked_genes = refreshed_records = 0
    for record in records:
        symbol = record["source_gene_symbol"]
        ncbi_gene_id = record.get("ncbi_gene_id")
        gene = None
        if ncbi_gene_id:
            gene = conn.execute(
                "SELECT gene_id,ncbi_gene_id FROM genes WHERE CAST(ncbi_gene_id AS TEXT)=? LIMIT 1",
                (ncbi_gene_id,),
            ).fetchone()
        if gene is None:
            symbol_matches = conn.execute(
                """SELECT gene_id,ncbi_gene_id FROM genes
                   WHERE upper(trim(symbol))=upper(trim(?)) OR upper(trim(coalesce(approved_symbol,'')))=upper(trim(?))""",
                (symbol, symbol),
            ).fetchall()
            if len(symbol_matches) > 1:
                raise ValueError("Ambiguous gene symbol %r matches multiple database genes" % symbol)
            if symbol_matches:
                candidate = symbol_matches[0]
                existing_id = clean_text(candidate["ncbi_gene_id"])
                if not existing_id or not ncbi_gene_id or existing_id == ncbi_gene_id:
                    gene = candidate

        if gene:
            gene_id = gene["gene_id"]
            if ncbi_gene_id and not clean_text(gene["ncbi_gene_id"]):
                conn.execute(
                    "UPDATE genes SET ncbi_gene_id=?, updated_at=? WHERE gene_id=?",
                    (ncbi_gene_id, stamp, gene_id),
                )
            linked_genes += 1
        else:
            source_key = "NCBI:" + ncbi_gene_id if ncbi_gene_id else "SYMBOL:" + symbol.upper()
            conflict = conn.execute("SELECT gene_id FROM genes WHERE source_key=?", (source_key,)).fetchone()
            if conflict:
                gene_id = conflict["gene_id"]
            else:
                values = (
                    source_key, symbol, ncbi_gene_id, source_file,
                    record.get("source_record_key"), record["raw_values_json"], stamp, stamp,
                )
                cur = conn.execute(
                    """INSERT INTO genes (source_key,symbol,ncbi_gene_id,source_file,original_serial_no,
                       source_values_json,validation_status,validation_notes,imported_at,updated_at)
                       VALUES (?,?,?,?,?,?, 'IMPORTED', '', ?, ?)""",
                    values,
                )
                gene_id = cur.lastrowid
                inserted_genes += 1

        cur = conn.execute(
            """INSERT INTO curated_gene_records (source_id,gene_id,source_record_key,source_row_number,
               source_gene_symbol,ncbi_gene_id,uniprot_id,uniprot_symbol,alternate_ids,protein_name,
               function_text,mechanism_text,pmids_text,notes_text,expression_in_resistant,
               expression_promoting_resistance,expression_after_treatment,druggable,
               supporting_data_source,source_score,raw_values_json,imported_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source_id,source_record_key) DO UPDATE SET gene_id=excluded.gene_id,
               source_row_number=excluded.source_row_number,source_gene_symbol=excluded.source_gene_symbol,
               ncbi_gene_id=excluded.ncbi_gene_id,uniprot_id=excluded.uniprot_id,
               uniprot_symbol=excluded.uniprot_symbol,alternate_ids=excluded.alternate_ids,
               protein_name=excluded.protein_name,function_text=excluded.function_text,
               mechanism_text=excluded.mechanism_text,pmids_text=excluded.pmids_text,
               notes_text=excluded.notes_text,expression_in_resistant=excluded.expression_in_resistant,
               expression_promoting_resistance=excluded.expression_promoting_resistance,
               expression_after_treatment=excluded.expression_after_treatment,druggable=excluded.druggable,
               supporting_data_source=excluded.supporting_data_source,source_score=excluded.source_score,
               raw_values_json=excluded.raw_values_json,updated_at=excluded.updated_at""",
            (source_id, gene_id, record["source_record_key"], record["source_row_number"],
             record["source_gene_symbol"], record.get("ncbi_gene_id"), record.get("uniprot_id"),
             record.get("uniprot_symbol"), record.get("alternate_ids"), record.get("protein_name"),
             record.get("function_text"), record.get("mechanism_text"), record.get("pmids_text"),
             record.get("notes_text"), record.get("expression_in_resistant"),
             record.get("expression_promoting_resistance"), record.get("expression_after_treatment"),
             record.get("druggable"), record.get("supporting_data_source"), record.get("source_score"),
             record["raw_values_json"], stamp, stamp),
        )
        refreshed_records += int(cur.rowcount > 0)
    source_keys = list(dict.fromkeys(record["source_record_key"] for record in records))
    if source_keys:
        placeholders = ",".join("?" for _ in source_keys)
        conn.execute(
            "DELETE FROM curated_gene_records WHERE source_id=? AND source_record_key NOT IN (%s)" % placeholders,
            [source_id, *source_keys],
        )
    else:
        conn.execute("DELETE FROM curated_gene_records WHERE source_id=?", (source_id,))
    conn.commit()
    conn.close()
    print("Imported %d curated records (%d new genes, %d linked to existing genes) from %s" %
          (refreshed_records, inserted_genes, linked_genes, args.input))


def gear_enrichment_rows(path: Path, sheet_name: str):
    """Collect gene names and their ATC L functional-enrichment rows from GEAR Table I."""
    if not path.exists():
        raise FileNotFoundError("Workbook not found: %s" % path)
    book = load_workbook(path, read_only=True, data_only=True)
    if sheet_name not in book.sheetnames:
        raise ValueError("Sheet %r not found; available sheets: %s" % (sheet_name, book.sheetnames))
    sheet = book[sheet_name]
    iterator = sheet.iter_rows(values_only=True)
    header = [clean_text(value) for value in next(iterator, ())]
    required = {"Category", "Term", "Genes"}
    missing = required.difference(value for value in header if value)
    if missing:
        book.close()
        raise ValueError("GEAR sheet is missing required columns: %s" % ", ".join(sorted(missing)))
    indices = {name: header.index(name) for name in header if name}
    records = {}
    for row_number, row in enumerate(iterator, start=2):
        get = lambda name: row[indices[name]] if name in indices and indices[name] < len(row) else None
        symbols = [item.strip() for item in (clean_text(get("Genes")) or "").split(",") if item.strip()]
        if not symbols:
            continue
        term = {
            "source_row_number": row_number,
            "term_category": clean_text(get("Category")),
            "term": clean_text(get("Term")),
            "gene_count": numeric(get("Count"), int),
            "percent": numeric(get("%")),
            "p_value": numeric(get("PValue")),
            "fold_enrichment": numeric(get("Fold Enrichment")),
            "bonferroni": numeric(get("Bonferroni")),
            "benjamini": numeric(get("Benjamini")),
            "fdr": numeric(get("FDR")),
            "list_total": numeric(get("List Total"), int),
            "population_hits": numeric(get("Pop Hits"), int),
            "population_total": numeric(get("Pop Total"), int),
        }
        for symbol in symbols:
            key = symbol.upper()
            record = records.setdefault(key, {
                "source_gene_symbol": symbol,
                "source_record_key": "GENE:" + key,
                "source_row_number": row_number,
                "terms": [],
            })
            record["terms"].append(term)
    book.close()
    return list(records.values())


def import_gear_xlsx(args):
    """Import GEAR's aggregate cancer-drug enrichment list as source-linked context."""
    source_id = "gear-2017-cancer-atc-l-enrichment"
    source_title = "GEAR: cancer-drug (ATC L) resistance gene enrichment"
    source_citation = (
        "Wang YY, Chen WH, Xiao PP, et al. GEAR: A database of Genomic Elements Associated with drug Resistance. "
        "Scientific Reports. 2017;7:44085. doi:10.1038/srep44085."
    )
    source_url = "https://doi.org/10.1038/srep44085"
    supplementary_url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC5353689/bin/srep44085-s1.xls"
    source_file = args.input.name
    records = gear_enrichment_rows(args.input, args.sheet)
    conn = database(args.db)
    stamp = now_utc()
    conn.execute(
        """INSERT INTO curated_sources (source_id,title,citation,doi,article_url,supplementary_url,
           license,license_url,source_file,imported_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(source_id) DO UPDATE SET title=excluded.title,citation=excluded.citation,
           doi=excluded.doi,article_url=excluded.article_url,supplementary_url=excluded.supplementary_url,
           license=excluded.license,license_url=excluded.license_url,source_file=excluded.source_file,
           updated_at=excluded.updated_at""",
        (source_id, source_title, source_citation, "10.1038/srep44085", source_url,
         supplementary_url, "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/",
         source_file, stamp, stamp),
    )
    inserted_genes = linked_genes = 0
    for record in records:
        symbol = record["source_gene_symbol"]
        gene_matches = conn.execute(
            """SELECT gene_id,ncbi_gene_id FROM genes
               WHERE upper(trim(symbol))=upper(trim(?))
                  OR upper(trim(coalesce(approved_symbol,'')))=upper(trim(?))""",
            (symbol, symbol),
        ).fetchall()
        if len(gene_matches) > 1:
            raise ValueError("Ambiguous gene symbol %r matches multiple database genes" % symbol)
        if gene_matches:
            gene_id = gene_matches[0]["gene_id"]
            linked_genes += 1
        else:
            source_key = "GEAR:SYMBOL:" + symbol.upper()
            values = {
                "source_id": source_id,
                "source_gene_symbol": symbol,
                "supporting_data_source": "GEAR Supplementary Table I, worksheet L (ATC category)",
            }
            cur = conn.execute(
                """INSERT INTO genes (source_key,symbol,source_file,original_serial_no,source_values_json,
                   validation_status,validation_notes,imported_at,updated_at)
                   VALUES (?,?,?,?,?,'IMPORTED','',?,?)""",
                (source_key, symbol, source_file, symbol,
                 json.dumps(values, ensure_ascii=False, sort_keys=True), stamp, stamp),
            )
            gene_id = cur.lastrowid
            inserted_genes += 1

        raw_values = {
            "source_category_code": "L",
            "source_category": "Antineoplastic and immunomodulating agents",
            "gene_symbol": symbol,
            "interpretation_note": (
                "This is an aggregate ATC L gene-set enrichment table. It does not identify an individual "
                "drug-gene association or establish a universal resistance effect."
            ),
            "enrichment_terms": record["terms"],
        }
        raw_json = json.dumps(raw_values, ensure_ascii=False, separators=(",", ":"))
        function_text = "Appears in %d enriched term(s) for GEAR's ATC L cancer-drug gene set." % len(record["terms"])
        notes = (
            "Listed in GEAR's functional enrichment results for the aggregate ATC L gene set "
            "(antineoplastic and immunomodulating agents). This source table does not specify which "
            "individual drug a gene is associated with."
        )
        conn.execute(
            """INSERT INTO curated_gene_records (source_id,gene_id,source_record_key,source_row_number,
               source_gene_symbol,function_text,notes_text,supporting_data_source,raw_values_json,
               imported_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source_id,source_record_key) DO UPDATE SET gene_id=excluded.gene_id,
               source_row_number=excluded.source_row_number,source_gene_symbol=excluded.source_gene_symbol,
               function_text=excluded.function_text,notes_text=excluded.notes_text,
               supporting_data_source=excluded.supporting_data_source,raw_values_json=excluded.raw_values_json,
               updated_at=excluded.updated_at""",
            (source_id, gene_id, record["source_record_key"], record["source_row_number"],
             symbol, function_text, notes, "GEAR Supplementary Table I, worksheet L (ATC category)",
             raw_json, stamp, stamp),
        )
    source_keys = [record["source_record_key"] for record in records]
    if source_keys:
        placeholders = ",".join("?" for _ in source_keys)
        conn.execute(
            "DELETE FROM curated_gene_records WHERE source_id=? AND source_record_key NOT IN (%s)" % placeholders,
            [source_id, *source_keys],
        )
    else:
        conn.execute("DELETE FROM curated_gene_records WHERE source_id=?", (source_id,))
    conn.commit()
    conn.close()
    total_terms = sum(len(record["terms"]) for record in records)
    print("Imported %d GEAR gene records across %d enrichment term occurrences (%d new genes, %d linked) from %s" %
          (len(records), total_terms, inserted_genes, linked_genes, args.input))


class ApiClient:
    def __init__(self, conn, email="", api_key="", refresh=False):
        if requests is None:
            raise RuntimeError("API commands need the requests package; install requirements.txt")
        self.conn = conn
        self.email = email
        self.api_key = api_key
        self.refresh = refresh
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "cancer-resistance-gene-database/0.1 " + email
        self.last_request = {}

    def get(self, source, url, params=None, text=False, min_gap=0.12, retries=4):
        params = dict(params or {})
        cache_params = {key: value for key, value in params.items() if key != "api_key"}
        cache_key = json.dumps([url, cache_params, bool(text)], sort_keys=True, separators=(",", ":"))
        if not self.refresh:
            cached = self.conn.execute(
                "SELECT status_code, payload_json FROM api_cache WHERE source=? AND cache_key=?",
                (source, cache_key),
            ).fetchone()
            if cached:
                obj = json.loads(cached["payload_json"])
                if cached["status_code"] == 200:
                    return obj.get("text") if text else obj
                return None
        host = urlparse(url).hostname or ""
        last_problem = "unknown error"
        for attempt in range(retries):
            wait = self.last_request.get(host, 0) + min_gap - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last_request[host] = time.time()
            try:
                response = self.session.get(
                    url, params=params, timeout=90,
                    headers={"Accept": "text/plain" if text else "application/json"},
                )
            except requests.RequestException as exc:
                last_problem = str(exc)
                time.sleep(min(2 ** attempt, 15))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                last_problem = "HTTP %s" % response.status_code
                retry_after = response.headers.get("Retry-After")
                time.sleep(float(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 15))
                continue
            status = response.status_code
            if status == 200:
                try:
                    payload = {"text": response.text} if text else response.json()
                except ValueError:
                    payload = {"text": response.text}
                    text = True
            else:
                payload = {"error": "HTTP %s" % status}
            stored = json.dumps(payload, ensure_ascii=False)
            self.conn.execute(
                """INSERT INTO api_cache(source, cache_key, fetched_at, status_code, payload_json)
                   VALUES(?,?,?,?,?) ON CONFLICT(source, cache_key) DO UPDATE SET
                   fetched_at=excluded.fetched_at, status_code=excluded.status_code,
                   payload_json=excluded.payload_json""",
                (source, cache_key, now_utc(), status, stored),
            )
            self.conn.commit()
            if status == 200:
                return payload.get("text") if text else payload
            return None
        raise RuntimeError("%s request failed after retries: %s" % (source, last_problem))

    def hgnc_fetch(self, field, value):
        url = "%s/fetch/%s/%s" % (HGNC_URL, field, quote(str(value), safe=":"))
        result = self.get("HGNC", url, min_gap=0.12)
        return (result or {}).get("response", {}).get("docs", [])

    def resolve_hgnc(self, symbol):
        for candidate in dict.fromkeys((symbol, symbol.upper())):
            docs = self.hgnc_fetch("symbol", candidate)
            if docs:
                return docs[0], "approved"
        for field, label in (("prev_symbol", "previous"), ("alias_symbol", "alias")):
            url = "%s/search/%s/%s" % (HGNC_URL, field, quote(symbol, safe=""))
            result = self.get("HGNC", url, min_gap=0.12)
            hits = (result or {}).get("response", {}).get("docs", [])
            if len(hits) == 1:
                docs = self.hgnc_fetch("hgnc_id", hits[0].get("hgnc_id", ""))
                if docs:
                    return docs[0], label
            if len(hits) > 1:
                return None, "ambiguous %s symbol" % label
        return None, "not found in HGNC"

    def ncbi_gene_summary(self, entrez_id):
        params = {"db": "gene", "id": str(entrez_id), "retmode": "json", "tool": "cancer-resistance-gene-database"}
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        result = self.get("NCBI", EUTILS_URL + "/esummary.fcgi", params=params,
                          min_gap=0.12 if self.api_key else 0.36)
        return (result or {}).get("result", {}).get(str(entrez_id))

    def mygene(self, entrez_id):
        url = "%s/gene/%s" % (MYGENE_URL, quote(str(entrez_id), safe=""))
        return self.get("MyGene", url,
                        params={"fields": "symbol,name,taxid,entrezgene,ensembl.gene"}, min_gap=0.12)

    def ensembl_lookup(self, ensembl_id):
        url = "%s/lookup/id/%s" % (ENSEMBL_URL, quote(str(ensembl_id), safe=""))
        return self.get("Ensembl", url, params={"content-type": "application/json"}, min_gap=0.1)

    def ensembl_sequence(self, ensembl_id):
        url = "%s/sequence/id/%s" % (ENSEMBL_URL, quote(str(ensembl_id), safe=""))
        return self.get("Ensembl", url,
                        params={"content-type": "text/plain", "type": "genomic"},
                        text=True, min_gap=0.1)

    def pubmed_search(self, query, days, retmax):
        params = {"db": "pubmed", "term": query, "retmode": "json", "retmax": retmax,
                  "tool": "cancer-resistance-gene-database"}
        if days and days > 0:
            params.update({"datetype": "edat", "mindate": (date.today() - timedelta(days=days)).strftime("%Y/%m/%d"),
                           "maxdate": date.today().strftime("%Y/%m/%d")})
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        result = self.get("NCBI", EUTILS_URL + "/esearch.fcgi", params=params,
                          min_gap=0.12 if self.api_key else 0.36)
        return (result or {}).get("esearchresult", {}).get("idlist", [])

    def pubmed_fetch(self, pmids):
        params = {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml",
                  "tool": "cancer-resistance-gene-database"}
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        return self.get("NCBI", EUTILS_URL + "/efetch.fcgi", params=params, text=True,
                        min_gap=0.12 if self.api_key else 0.36)


def save_snapshot(conn, gene_id, source, payload, status="OK", notes="", assembly=None):
    conn.execute(
        """INSERT INTO annotation_snapshots(gene_id, source, fetched_at, assembly, status, notes, payload_json)
           VALUES(?,?,?,?,?,?,?)""",
        (gene_id, source, now_utc(), assembly, status, notes,
         json.dumps(payload if payload is not None else {}, ensure_ascii=False)),
    )


def begin_run(conn, task):
    cursor = conn.execute("INSERT INTO update_runs(task, started_at, status) VALUES(?,?,?)",
                          (task, now_utc(), "running"))
    conn.commit()
    return cursor.lastrowid


def end_run(conn, run_id, status, attempted, updated, errors, details=""):
    conn.execute(
        "UPDATE update_runs SET finished_at=?, status=?, attempted=?, updated=?, errors=?, details=? WHERE run_id=?",
        (now_utc(), status, attempted, updated, errors, details, run_id),
    )
    conn.commit()


def sync_annotations(args):
    conn = database(args.db)
    client = ApiClient(conn, args.email, args.api_key, args.refresh)
    run_id = begin_run(conn, "sync-annotations")
    query = "SELECT * FROM genes ORDER BY serial_no, gene_id"
    genes = conn.execute(query).fetchall()
    if args.limit:
        genes = genes[:args.limit]
    attempted = updated = errors = 0
    try:
        for gene in genes:
            attempted += 1
            notes = []
            changed = False
            symbol = gene["symbol"]
            try:
                doc, how = client.resolve_hgnc(symbol)
                if not doc:
                    conn.execute("UPDATE genes SET validation_status=?, validation_notes=?, updated_at=? WHERE gene_id=?",
                                 ("NOT_FOUND", "HGNC: " + how, now_utc(), gene["gene_id"]))
                    errors += 1
                    conn.commit()
                    continue
                save_snapshot(conn, gene["gene_id"], "HGNC", doc, notes=how)
                approved = clean_text(doc.get("symbol"))
                entrez = clean_text(doc.get("entrez_id"))
                hgnc_id = clean_text(doc.get("hgnc_id"))
                ensembl_id = clean_text(doc.get("ensembl_gene_id"))
                if isinstance(doc.get("ensembl_gene_id"), list):
                    ensembl_id = clean_text(doc["ensembl_gene_id"][0]) if doc["ensembl_gene_id"] else None
                if how != "approved":
                    notes.append("Input symbol resolves as %s; approved symbol is %s" % (how, approved))
                if doc.get("status") and doc["status"] != "Approved":
                    notes.append("HGNC status: %s" % doc["status"])
                if entrez:
                    ncbi = client.ncbi_gene_summary(entrez)
                    if ncbi:
                        save_snapshot(conn, gene["gene_id"], "NCBI Gene", ncbi)
                        ncbi_name = clean_text(ncbi.get("name"))
                        if ncbi_name and approved and ncbi_name.upper() != approved.upper():
                            notes.append("NCBI reports %s; HGNC reports %s" % (ncbi_name, approved))
                    else:
                        notes.append("NCBI summary missing for Gene ID %s" % entrez)
                    mygene = client.mygene(entrez)
                    if mygene:
                        save_snapshot(conn, gene["gene_id"], "MyGene.info", mygene)
                        mygene_symbol = clean_text(mygene.get("symbol"))
                        if mygene.get("taxid") not in (None, 9606, "9606"):
                            notes.append("MyGene taxid is %s, expected human taxid 9606" % mygene.get("taxid"))
                        if mygene_symbol and approved and mygene_symbol.upper() != approved.upper():
                            notes.append("MyGene reports %s; HGNC reports %s" % (mygene_symbol, approved))
                    else:
                        notes.append("MyGene returned no record for Entrez ID %s" % entrez)
                else:
                    notes.append("HGNC record has no Entrez Gene ID")
                cytoband = clean_text(doc.get("location"))
                if not cytoband and entrez:
                    ncbi = client.ncbi_gene_summary(entrez)
                    cytoband = clean_text(ncbi.get("maplocation")) if ncbi else None
                chromosome = start = end = length = gc = None
                assembly = None
                if ensembl_id:
                    lookup = client.ensembl_lookup(ensembl_id)
                    if lookup:
                        assembly = clean_text(lookup.get("assembly_name"))
                        chromosome = clean_text(lookup.get("seq_region_name"))
                        start = numeric(lookup.get("start"), int)
                        end = numeric(lookup.get("end"), int)
                        if start is not None and end is not None:
                            length = end - start + 1
                        save_snapshot(conn, gene["gene_id"], "Ensembl", lookup, assembly=assembly)
                        if assembly and assembly != "GRCh38":
                            notes.append("Ensembl assembly is %s, expected GRCh38" % assembly)
                        if chromosome and chromosome not in STANDARD_CONTIGS:
                            notes.append("Ensembl gene is on non-standard contig %s" % chromosome)
                        old = (gene["chromosome"], gene["genomic_start"], gene["genomic_end"])
                        if old[0] and old[1] and old[2]:
                            shift = max(abs(old[1] - start), abs(old[2] - end)) if start and end else 0
                            if old[0].upper() != str(chromosome).upper() or shift > 100000:
                                notes.append("Workbook coordinates differ substantially from Ensembl")
                        if args.include_gc:
                            sequence = client.ensembl_sequence(ensembl_id)
                            if sequence:
                                sequence = sequence.upper()
                                acgt = sum(sequence.count(base) for base in "ACGT")
                                gc = round(100.0 * (sequence.count("G") + sequence.count("C")) / acgt, 1) if acgt else None
                                save_snapshot(conn, gene["gene_id"], "Ensembl sequence", {"length": len(sequence), "gc_content_pct": gc}, assembly=assembly)
                            else:
                                notes.append("Ensembl sequence unavailable; previous GC content kept")
                    else:
                        notes.append("Ensembl lookup failed for %s" % ensembl_id)
                else:
                    notes.append("HGNC record has no Ensembl gene ID")
                update_values = {
                    "approved_symbol": approved, "hgnc_id": hgnc_id or gene["hgnc_id"],
                    "ncbi_gene_id": entrez or gene["ncbi_gene_id"],
                    "cytoband": cytoband or gene["cytoband"],
                    "ensembl_gene_id": ensembl_id or gene["ensembl_gene_id"],
                    "gene_full_name": clean_text(doc.get("name")) or gene["gene_full_name"],
                    "chromosome": chromosome or gene["chromosome"],
                    "genomic_start": start or gene["genomic_start"], "genomic_end": end or gene["genomic_end"],
                    "gene_length_bp": length or gene["gene_length_bp"],
                    "gc_content_pct": gc if gc is not None else gene["gc_content_pct"],
                }
                changed = any(gene[key] != value for key, value in update_values.items())
                status = "REVIEW" if notes else ("UPDATED" if changed else "OK")
                conn.execute(
                    """UPDATE genes SET approved_symbol=?, hgnc_id=?, ncbi_gene_id=?, cytoband=?,
                       ensembl_gene_id=?, gene_full_name=?, chromosome=?, genomic_start=?, genomic_end=?,
                       gene_length_bp=?, gc_content_pct=?, validation_status=?, validation_notes=?, updated_at=?
                       WHERE gene_id=?""",
                    (update_values["approved_symbol"], update_values["hgnc_id"], update_values["ncbi_gene_id"],
                     update_values["cytoband"], update_values["ensembl_gene_id"], update_values["gene_full_name"],
                     update_values["chromosome"], update_values["genomic_start"], update_values["genomic_end"],
                     update_values["gene_length_bp"], update_values["gc_content_pct"], status,
                     "; ".join(notes), now_utc(), gene["gene_id"]),
                )
                updated += int(changed)
                errors += int(bool(notes))
                conn.commit()
                print("%d/%d %s: %s" % (attempted, len(genes), symbol, status))
            except Exception as exc:
                errors += 1
                conn.execute("UPDATE genes SET validation_status='REVIEW', validation_notes=?, updated_at=? WHERE gene_id=?",
                             ("API error: " + str(exc), now_utc(), gene["gene_id"]))
                conn.commit()
                print("%d/%d %s: API error: %s" % (attempted, len(genes), symbol, exc), file=sys.stderr)
        end_run(conn, run_id, "completed", attempted, updated, errors,
                "GC recomputed" if args.include_gc else "GC requests skipped")
    except Exception as exc:
        end_run(conn, run_id, "failed", attempted, updated, errors + 1, str(exc))
        raise
    finally:
        conn.close()
    print("Annotation sync complete: attempted=%d changed=%d review/errors=%d" % (attempted, updated, errors))


def pubmed_query(symbol: str) -> str:
    safe_symbol = symbol.replace('"', "")
    return ('"%s"[Title/Abstract] AND '
            '(resistan*[Title/Abstract] OR chemoresistan*[Title/Abstract] OR chemotherap*[Title/Abstract]) AND '
            '(cancer[Title/Abstract] OR tumor[Title/Abstract] OR neoplasm[Title/Abstract])') % safe_symbol


def element_text(element):
    if element is None:
        return None
    text = " ".join(part.strip() for part in element.itertext() if part and part.strip())
    return text or None


def parse_pubmed_xml(xml_text):
    root = ET.fromstring(xml_text)
    records = []
    for article in root.findall(".//PubmedArticle"):
        pmid = element_text(article.find(".//PMID"))
        if not pmid:
            continue
        title = element_text(article.find(".//ArticleTitle"))
        journal = element_text(article.find(".//Journal/Title"))
        year_text = element_text(article.find(".//PubDate/Year"))
        pub_date = year_text
        if not pub_date:
            pub_date = element_text(article.find(".//PubDate/MedlineDate"))
        try:
            year = int(year_text) if year_text else None
        except ValueError:
            year = None
        abstract_parts = [element_text(node) for node in article.findall(".//Abstract/AbstractText")]
        abstract = "\n".join(part for part in abstract_parts if part)
        doi = None
        for node in article.findall(".//ArticleId"):
            if node.attrib.get("IdType", "").lower() == "doi":
                doi = element_text(node)
                break
        records.append({"pmid": pmid, "title": title, "journal": journal, "year": year,
                        "publication_date": pub_date, "abstract": abstract or None, "doi": doi,
                        "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/%s/" % pmid})
    return records


def collect_pubmed(args):
    conn = database(args.db)
    client = ApiClient(conn, args.email, args.api_key, args.refresh)
    run_id = begin_run(conn, "collect-pubmed")
    genes = conn.execute("SELECT gene_id, symbol FROM genes ORDER BY serial_no, gene_id").fetchall()
    if args.limit:
        genes = genes[:args.limit]
    attempted = inserted = errors = 0
    try:
        for gene in genes:
            attempted += 1
            query = pubmed_query(gene["symbol"])
            try:
                pmids = client.pubmed_search(query, args.days, args.retmax)
                papers = []
                for offset in range(0, len(pmids), 100):
                    response = client.pubmed_fetch(pmids[offset:offset + 100])
                    if response:
                        papers.extend(parse_pubmed_xml(response))
                for paper in papers:
                    conn.execute(
                        """INSERT INTO papers(pmid,title,doi,journal,publication_year,publication_date,abstract,pubmed_url,fetched_at)
                           VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(pmid) DO UPDATE SET
                           title=excluded.title, doi=COALESCE(excluded.doi,papers.doi),
                           journal=excluded.journal, publication_year=COALESCE(excluded.publication_year,papers.publication_year),
                           publication_date=COALESCE(excluded.publication_date,papers.publication_date),
                           abstract=COALESCE(excluded.abstract,papers.abstract), pubmed_url=excluded.pubmed_url,
                           fetched_at=excluded.fetched_at""",
                        (paper["pmid"], paper["title"], paper["doi"], paper["journal"], paper["year"],
                         paper["publication_date"], paper["abstract"], paper["pubmed_url"], now_utc()),
                    )
                    existing_link = conn.execute(
                        "SELECT evidence_id FROM evidence WHERE gene_id=? AND pmid=?",
                        (gene["gene_id"], paper["pmid"]),
                    ).fetchone()
                    conn.execute(
                        """INSERT INTO evidence(gene_id,pmid,search_query,evidence_status,first_seen_at,last_seen_at)
                           VALUES(?,?,?,'candidate',?,?) ON CONFLICT(gene_id,pmid) DO UPDATE SET
                           search_query=excluded.search_query,last_seen_at=excluded.last_seen_at""",
                        (gene["gene_id"], paper["pmid"], query, now_utc(), now_utc()),
                    )
                    inserted += int(existing_link is None)
                conn.commit()
                print("%d/%d %s: %d candidate paper(s)" % (attempted, len(genes), gene["symbol"], len(papers)))
            except Exception as exc:
                errors += 1
                print("%d/%d %s: PubMed error: %s" % (attempted, len(genes), gene["symbol"], exc), file=sys.stderr)
        end_run(conn, run_id, "completed", attempted, inserted, errors,
                "days=%s; retmax=%s" % (args.days, args.retmax))
    except Exception as exc:
        end_run(conn, run_id, "failed", attempted, inserted, errors + 1, str(exc))
        raise
    finally:
        conn.close()
    print("PubMed collection complete: genes=%d candidate links=%d errors=%d" % (attempted, inserted, errors))


def import_review_xlsx(args):
    conn = database(args.db)
    book = load_workbook(args.input, read_only=True, data_only=True)
    if "Evidence" not in book.sheetnames:
        book.close()
        conn.close()
        raise ValueError("Workbook must contain an 'Evidence' sheet")
    sheet = book["Evidence"]
    rows = sheet.iter_rows(values_only=True)
    header = [clean_text(value) for value in next(rows, ())]
    evidence_col = header_index(header, "evidence_id")
    status_col = header_index(header, "evidence_status")
    notes_col = header_index(header, "reviewer_notes")
    allowed = {"candidate", "needs_review", "included", "excluded"}
    updated = skipped = 0
    for row in rows:
        evidence_id = numeric(row[evidence_col] if evidence_col < len(row) else None, int)
        if evidence_id is None:
            continue
        status = (clean_text(row[status_col]) or "candidate").lower()
        if status not in allowed:
            skipped += 1
            continue
        notes = clean_text(row[notes_col]) or ""
        cursor = conn.execute(
            "UPDATE evidence SET evidence_status=?, reviewer_notes=? WHERE evidence_id=?",
            (status, notes, evidence_id),
        )
        updated += int(cursor.rowcount > 0)
    conn.commit()
    book.close()
    conn.close()
    print("Imported %d evidence decisions (%d invalid status rows skipped)" % (updated, skipped))


def export_xlsx(args):
    conn = database(args.db)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    book.remove(book.active)
    queries = {
        "Genes": "SELECT gene_id,serial_no,symbol,approved_symbol,gene_full_name,hgnc_id,ncbi_gene_id,ensembl_gene_id,cytoband,chromosome,genomic_start,genomic_end,gene_length_bp,gc_content_pct,cancer_type,resistance_mechanism,validation_status,validation_notes FROM genes ORDER BY serial_no, gene_id",
        "Papers": "SELECT pmid,title,doi,journal,publication_year,publication_date,pubmed_url,abstract FROM papers ORDER BY publication_year DESC, pmid",
        "Evidence": "SELECT e.evidence_id,g.symbol,p.pmid,p.title,e.search_query,e.evidence_status,e.reviewer_notes,e.first_seen_at,e.last_seen_at FROM evidence e JOIN genes g USING(gene_id) JOIN papers p USING(pmid) ORDER BY g.serial_no,p.publication_year DESC",
        "Curated Sources": "SELECT source_id,title,citation,doi,article_url,supplementary_url,license,license_url,source_file,imported_at,updated_at FROM curated_sources ORDER BY title",
        "Curated Records": "SELECT r.record_id,s.source_id,g.symbol,r.source_gene_symbol,r.ncbi_gene_id,r.uniprot_id,r.alternate_ids,r.protein_name,r.function_text,r.mechanism_text,r.pmids_text,r.notes_text,r.expression_in_resistant,r.expression_promoting_resistance,r.expression_after_treatment,r.druggable,r.supporting_data_source,r.source_score,r.raw_values_json,s.citation,s.article_url FROM curated_gene_records r JOIN genes g USING(gene_id) JOIN curated_sources s USING(source_id) ORDER BY g.symbol COLLATE NOCASE",
        "Update Runs": "SELECT run_id,task,started_at,finished_at,status,attempted,updated,errors,details FROM update_runs ORDER BY run_id DESC",
    }
    header_fill = PatternFill("solid", fgColor="1F3864")
    for title, sql in queries.items():
        sheet = book.create_sheet(title)
        cursor = conn.execute(sql)
        headers = [item[0] for item in cursor.description]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        for row in cursor.fetchall():
            sheet.append([row[key] for key in headers])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            letter = column[0].column_letter
            longest = max((len(str(cell.value)) if cell.value is not None else 0 for cell in list(column)[:200]), default=10)
            sheet.column_dimensions[letter].width = min(max(longest + 2, 12), 60)
        if title in {"Evidence", "Curated Records", "Curated Sources"}:
            for cell in sheet[1]:
                cell.alignment = cell.alignment.copy(wrap_text=True)
    book.save(args.output)
    conn.close()
    print("Exported", args.output)


def export_static(args):
    conn = database(args.db)
    rows = conn.execute(
        """SELECT gene_id,serial_no,symbol,approved_symbol,gene_full_name,hgnc_id,ncbi_gene_id,
           ensembl_gene_id,cytoband,chromosome,genomic_start,genomic_end,gene_length_bp,gc_content_pct,
           cancer_type,resistance_mechanism,validation_status,validation_notes FROM genes
           ORDER BY CAST(serial_no AS INTEGER), gene_id"""
    ).fetchall()
    payload = []
    for row in rows:
        gene = {key: row[key] for key in row.keys()}
        gene["curated_records"] = []
        payload.append(gene)
    source_rows = conn.execute(
        """SELECT r.gene_id,r.source_record_key,r.source_row_number,r.source_gene_symbol,r.ncbi_gene_id,
           r.uniprot_id,r.uniprot_symbol,r.alternate_ids,r.protein_name,r.function_text,r.mechanism_text,
           r.pmids_text,r.notes_text,r.expression_in_resistant,r.expression_promoting_resistance,
           r.expression_after_treatment,r.druggable,r.supporting_data_source,r.source_score,
           r.raw_values_json,s.source_id
           FROM curated_gene_records r JOIN curated_sources s USING(source_id)
           ORDER BY r.gene_id,s.title,r.source_record_key"""
    ).fetchall()
    by_gene_id = {gene["gene_id"]: gene for gene in payload}
    gear_terms_by_row = {}
    gear_term_rows_by_gene = {}
    for row in source_rows:
        record = {key: row[key] for key in row.keys() if key != "gene_id"}
        if row["source_id"] == "gear-2017-cancer-atc-l-enrichment":
            raw = json.loads(record.get("raw_values_json") or "{}")
            term_rows = []
            for term in raw.get("enrichment_terms", []):
                term_row = str(term.get("source_row_number"))
                gear_terms_by_row.setdefault(term_row, term)
                term_rows.append(term_row)
            gear_term_rows_by_gene[str(row["gene_id"])] = term_rows
            record["raw_values_json"] = json.dumps({
                "source_category_code": raw.get("source_category_code"),
                "source_category": raw.get("source_category"),
                "interpretation_note": raw.get("interpretation_note"),
                "enrichment_term_rows": term_rows,
            }, ensure_ascii=False, separators=(",", ":"))
        by_gene_id[row["gene_id"]]["curated_records"].append(record)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gear_output = args.output.with_name("gear-enrichment.json")
    gear_output.write_text(
        json.dumps({"source_id": "gear-2017-cancer-atc-l-enrichment",
                    "terms_by_row": gear_terms_by_row,
                    "gene_term_rows": gear_term_rows_by_gene},
                   ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    metadata_path = args.output.with_name("metadata.json")
    source_metadata = conn.execute(
        "SELECT source_id,title,citation,doi,article_url,supplementary_url,license,license_url FROM curated_sources ORDER BY title"
    ).fetchall()
    curated_record_count = len(source_rows)
    metadata_path.write_text(
        json.dumps({"record_count": len(payload), "curated_record_count": curated_record_count,
                    "curated_gene_count": len({row["gene_id"] for row in source_rows}),
                    "curated_sources": [{key: row[key] for key in row.keys()} for row in source_metadata],
                    "generated_at_utc": now_utc(), "source": "local SQLite database",
                    "assembly": "GRCh38 when supplied by Ensembl"},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    conn.close()
    print("Exported %d genes to %s, %s, and %s" % (len(payload), args.output, gear_output, metadata_path))


def add_db_argument(parser):
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite database path")


def main():
    parser = argparse.ArgumentParser(description="Import, enrich, and export the cancer resistance gene database")
    commands = parser.add_subparsers(dest="command", required=True)
    init_parser = commands.add_parser("init", help="create the SQLite database")
    add_db_argument(init_parser)
    init_parser.set_defaults(func=init_command)

    import_parser = commands.add_parser("import-xlsx", help="import or refresh source rows from Excel")
    add_db_argument(import_parser)
    import_parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    import_parser.add_argument("--sheet", default="Final Genes")
    import_parser.set_defaults(func=import_xlsx)

    curated_parser = commands.add_parser(
        "import-curated-xlsx", help="import a cited curated resistance dataset while preserving source-specific evidence"
    )
    add_db_argument(curated_parser)
    curated_parser.add_argument("--input", type=Path, default=DEFAULT_CURATED_INPUT)
    curated_parser.add_argument("--sheet", default="Supplemental Table S1")
    curated_parser.set_defaults(func=import_curated_xlsx)

    gear_parser = commands.add_parser(
        "import-gear-xlsx", help="import GEAR aggregate cancer-drug (ATC L) gene enrichment context"
    )
    add_db_argument(gear_parser)
    gear_parser.add_argument("--input", type=Path, default=DEFAULT_GEAR_INPUT)
    gear_parser.add_argument("--sheet", default="L")
    gear_parser.set_defaults(func=import_gear_xlsx)

    for name, function, help_text in (
        ("sync-annotations", sync_annotations, "refresh HGNC, NCBI, Ensembl, and MyGene annotations"),
        ("collect-pubmed", collect_pubmed, "collect PubMed candidate papers for review"),
    ):
        command = commands.add_parser(name, help=help_text)
        add_db_argument(command)
        command.add_argument("--limit", type=int, default=0, help="process only the first N genes")
        command.add_argument("--email", default=os.environ.get("NCBI_EMAIL", ""), help="contact email for NCBI")
        command.add_argument("--api-key", default=os.environ.get("NCBI_API_KEY", ""), help="optional NCBI API key")
        command.add_argument("--refresh", action="store_true", help="ignore cached API responses")
        if name == "sync-annotations":
            command.add_argument("--include-gc", action="store_true", help="download Ensembl genomic sequence and recompute GC content")
        else:
            command.add_argument("--days", type=int, default=365, help="search PubMed records added in the last N days; 0 searches all dates")
            command.add_argument("--retmax", type=int, default=100, help="maximum PubMed hits per gene")
        command.set_defaults(func=function)

    export_parser = commands.add_parser("export-xlsx", help="write review sheets from the database")
    add_db_argument(export_parser)
    export_parser.add_argument("--output", type=Path, default=DEFAULT_EXPORT)
    export_parser.set_defaults(func=export_xlsx)

    static_parser = commands.add_parser("export-static", help="write a read-only JSON snapshot for a static Vercel site")
    add_db_argument(static_parser)
    static_parser.add_argument("--output", type=Path, default=ROOT / "site" / "genes.json")
    static_parser.set_defaults(func=export_static)

    review_parser = commands.add_parser("import-review-xlsx", help="import decisions edited in an exported Evidence sheet")
    add_db_argument(review_parser)
    review_parser.add_argument("--input", type=Path, default=DEFAULT_EXPORT)
    review_parser.set_defaults(func=import_review_xlsx)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print("Error: %s" % exc, file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
