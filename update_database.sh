#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-$PWD/.venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Python venv not found. Run the setup commands in README.md first." >&2
  exit 1
fi

"$PYTHON_BIN" gene_database.py import-xlsx \
  --input data/source/cancer_resistance_genes_merged_393.xlsx \
  --sheet "Final Genes"
"$PYTHON_BIN" gene_database.py import-curated-xlsx \
  --input data/source/platinum_resistance_genes_huang_2021.xlsx \
  --sheet "Supplemental Table S1"
"$PYTHON_BIN" gene_database.py sync-annotations
"$PYTHON_BIN" gene_database.py collect-pubmed --days "${PUBMED_DAYS:-45}"
"$PYTHON_BIN" gene_database.py export-xlsx
"$PYTHON_BIN" gene_database.py export-static
