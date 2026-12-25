    const state = { genes: [], expanded: new Set(), sources: [], gear: null };
    const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[ch]));
    const val = value => value === null || value === undefined || value === "" ? "—" : esc(value);
    const coord = g => g.chromosome && g.genomic_start && g.genomic_end ? `chr${g.chromosome}:${Number(g.genomic_start).toLocaleString()}–${Number(g.genomic_end).toLocaleString()}` : "—";
    const formatLocation = g => `${coord(g)}${g.cytoband ? ` · ${esc(g.cytoband)}` : ""}`;
    const sourceRecords = g => Array.isArray(g.curated_records) ? g.curated_records : [];
    function gearTermsFor(g) {
      const rows = state.gear?.gene_term_rows?.[String(g.gene_id)] || [];
      return rows.map(row => state.gear.terms_by_row?.[row]).filter(Boolean);
    }
    function mechanismText(g) {
      const values = [g.resistance_mechanism, ...sourceRecords(g).map(record => record.mechanism_text)]
        .map(value => String(value || "").trim()).filter(Boolean);
      return [...new Set(values)].join(" · ") || "—";
    }
    function sourceSearchText(g) {
      return sourceRecords(g).flatMap(record => [record.source_id,...state.sources.map(source => source.title),record.source_gene_symbol,record.alternate_ids,
        record.protein_name,record.function_text,record.mechanism_text,record.pmids_text,record.notes_text,
        record.expression_in_resistant,record.expression_promoting_resistance,record.expression_after_treatment,
        record.druggable,record.supporting_data_source,record.raw_values_json,
        ...gearTermsFor(g).flatMap(term => [term.term,term.term_category])]).join(" ");
    }
    function hasInformation(value) {
      return value !== null && value !== undefined && String(value).trim() !== "" && String(value).trim() !== "—";
    }
    function completenessScore(g) {
      const geneFields = ["gene_full_name","hgnc_id","ncbi_gene_id","ensembl_gene_id","cytoband","chromosome",
        "genomic_start","genomic_end","gene_length_bp","gc_content_pct","cancer_type","resistance_mechanism"];
      const sourceFields = ["mechanism_text","pmids_text","notes_text","expression_in_resistant",
        "expression_promoting_resistance","expression_after_treatment","function_text","protein_name",
        "alternate_ids","druggable","supporting_data_source","source_score"];
      return geneFields.filter(key => hasInformation(g[key])).length +
        sourceFields.filter(key => sourceRecords(g).some(record => hasInformation(record[key]))).length;
    }
    function sortGenes(genes) {
      const mode = document.querySelector("#sort").value;
      const symbolOf = gene => gene.approved_symbol || gene.symbol || "";
      return [...genes].sort((a,b) => {
        if (mode === "symbol") return symbolOf(a).localeCompare(symbolOf(b),undefined,{sensitivity:"base"});
        if (mode === "complete") {
          const difference = completenessScore(b) - completenessScore(a);
          if (difference) return difference;
          return symbolOf(a).localeCompare(symbolOf(b),undefined,{sensitivity:"base"});
        }
        const serialA = hasInformation(a.serial_no) ? Number(a.serial_no) : NaN;
        const serialB = hasInformation(b.serial_no) ? Number(b.serial_no) : NaN;
        const hasSerialA = Number.isFinite(serialA), hasSerialB = Number.isFinite(serialB);
        if (hasSerialA && hasSerialB && serialA !== serialB) return serialA - serialB;
        if (hasSerialA !== hasSerialB) return hasSerialA ? -1 : 1;
        return Number(a.gene_id) - Number(b.gene_id);
      });
    }
    function pmidLinks(text) {
      const ids = String(text || "").match(/\b\d{5,9}\b/g) || [];
      return ids.length ? [...new Set(ids)].map(id => `<a href="https://pubmed.ncbi.nlm.nih.gov/${esc(id)}/" target="_blank" rel="noopener">PMID ${esc(id)}</a>`).join(" · ") : val(text);
    }
    function sourceCard(record, geneId) {
      const source = state.sources.find(item => item.source_id === record.source_id) || {};
      const links = `<p class="source-links"><a href="${esc(source.article_url)}" target="_blank" rel="noopener">Article</a>${source.supplementary_url ? `<a href="${esc(source.supplementary_url)}" target="_blank" rel="noopener">Supplementary table</a>` : ""}<a href="${esc(source.license_url)}" target="_blank" rel="noopener">${esc(source.license || "Source license")}</a></p>`;
      if (record.source_id === "gear-2017-cancer-atc-l-enrichment") {
        let raw = {};
        try { raw = JSON.parse(record.raw_values_json || "{}"); } catch { raw = {}; }
        const terms = gearTermsFor({gene_id:geneId});
        const termRows = terms.map(term => {
          const metrics = [];
          if (term.p_value !== null && term.p_value !== undefined) metrics.push(`p=${Number(term.p_value).toExponential(2)}`);
          if (term.fdr !== null && term.fdr !== undefined) metrics.push(`FDR=${Number(term.fdr).toExponential(2)}`);
          if (term.fold_enrichment !== null && term.fold_enrichment !== undefined) metrics.push(`fold enrichment ${Number(term.fold_enrichment).toFixed(2)}`);
          return `<li><strong>${esc(term.term || "Unlabelled term")}</strong>${term.term_category ? ` <span class="small">(${esc(term.term_category)})</span>` : ""}${metrics.length ? `<div class="small">${esc(metrics.join(" · "))}</div>` : ""}</li>`;
        }).join("");
        return `<article class="source-card"><h4>${esc(source.title || "Curated source")}</h4><p class="small">${esc(source.citation || "")}</p><div class="detail-grid"><div><dt>Dataset scope</dt><dd>ATC L · antineoplastic and immunomodulating agents</dd></div><div><dt>Source data</dt><dd>Aggregate functional enrichment gene set</dd></div><div><dt>Enrichment terms</dt><dd>${val(record.function_text)}${terms.length ? `<details class="term-list"><summary>View all ${terms.length} terms</summary><ul>${termRows}</ul></details>` : ""}</dd></div><div><dt>Interpretation</dt><dd>Category-level evidence; this table does not identify the individual drug for each gene.</dd></div></div><p><strong>Source notes:</strong> ${val(record.notes_text)}</p>${links}</article>`;
      }
      return `<article class="source-card"><h4>${esc(source.title || "Curated source")}</h4><p class="small">${esc(source.citation || "")}</p><div class="detail-grid"><div><dt>Platinum-resistance mechanism</dt><dd>${val(record.mechanism_text)}</dd></div><div><dt>Evidence PMIDs</dt><dd>${pmidLinks(record.pmids_text)}</dd></div><div><dt>Supporting data</dt><dd>${val(record.supporting_data_source)}${record.source_score !== null && record.source_score !== undefined ? ` · score ${esc(record.source_score)}` : ""}</dd></div><div><dt>Expression in resistant samples</dt><dd>${val(record.expression_in_resistant)}</dd></div><div><dt>Expression that promotes resistance</dt><dd>${val(record.expression_promoting_resistance)}</dd></div><div><dt>Expression after platinum treatment</dt><dd>${val(record.expression_after_treatment)}</dd></div><div><dt>Function</dt><dd>${val(record.function_text)}</dd></div><div><dt>Protein</dt><dd>${val(record.protein_name)}</dd></div><div><dt>Alternate IDs</dt><dd>${val(record.alternate_ids)}</dd></div></div><p><strong>Source notes:</strong> ${val(record.notes_text)}</p>${links}</article>`;
    }
    function detail(g) {
      const pairs = [
        ["Full name",g.gene_full_name], ["HGNC ID",g.hgnc_id], ["NCBI Gene ID",g.ncbi_gene_id],
        ["Ensembl Gene ID",g.ensembl_gene_id], ["Gene length",g.gene_length_bp ? `${Number(g.gene_length_bp).toLocaleString()} bp` : null],
        ["GC content",g.gc_content_pct === null ? null : `${g.gc_content_pct}%`],
        ["Approved symbol",g.approved_symbol], ["Validation notes",g.validation_notes]
      ];
      const records = sourceRecords(g);
      const curated = records.length ? `<section class="source-records"><h3>Curated source evidence (${records.length})</h3>${records.map(record => sourceCard(record,g.gene_id)).join("")}</section>` : "";
      return `<dl class="detail-grid">${pairs.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${val(v)}</dd></div>`).join("")}</dl>${curated}`;
    }
    function render() {
      const term = document.querySelector("#search").value.trim().toLowerCase();
      const status = document.querySelector("#status").value;
      const filtered = sortGenes(state.genes.filter(g => {
        if (status && g.validation_status !== status) return false;
        if (!term) return true;
        return [g.symbol,g.approved_symbol,g.gene_full_name,g.hgnc_id,g.ncbi_gene_id,g.ensembl_gene_id,g.cytoband,g.cancer_type,g.resistance_mechanism,g.validation_notes,sourceSearchText(g)].join(" ").toLowerCase().includes(term);
      }));
      document.querySelector("#count").innerHTML = `<strong>${filtered.length.toLocaleString()}</strong> of ${state.genes.length.toLocaleString()} genes`;
      if (!filtered.length) {
        document.querySelector("#rows").innerHTML = '<tr><td colspan="7" class="empty">No matching genes. Try a symbol, ID, or different search term.</td></tr>';
        return;
      }
      document.querySelector("#rows").innerHTML = filtered.map(g => {
        const id = Number(g.gene_id), open = state.expanded.has(id);
        const symbol = g.approved_symbol || g.symbol;
        const ids = [g.hgnc_id ? `HGNC ${g.hgnc_id}` : null,g.ncbi_gene_id ? `NCBI ${g.ncbi_gene_id}` : null].filter(Boolean).join(" · ") || "—";
        const statusClass = String(g.validation_status || "imported").toLowerCase();
        return `<tr><td><span class="symbol">${esc(symbol)}</span>${g.approved_symbol && g.approved_symbol !== g.symbol ? `<div class="small">input: ${esc(g.symbol)}</div>` : ""}${sourceRecords(g).length ? `<div class="small">${sourceRecords(g).length} curated source record${sourceRecords(g).length === 1 ? "" : "s"}</div>` : ""}</td><td>${esc(ids)}${g.ensembl_gene_id ? `<div class="small">${esc(g.ensembl_gene_id)}</div>` : ""}</td><td>${formatLocation(g)}</td><td>${val(g.cancer_type)}</td><td class="mechanism">${esc(mechanismText(g))}</td><td><span class="tag ${esc(statusClass)}">${val(g.validation_status)}</span></td><td><button class="expand" type="button" data-toggle="${id}" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} details for ${esc(symbol)}">${open ? "−" : "+"}</button></td></tr>${open ? `<tr class="detail-row"><td colspan="7">${detail(g)}</td></tr>` : ""}`;
      }).join("");
    }
    function csvCell(value) { return `"${String(value ?? "").replaceAll('"','""')}"`; }
    document.querySelector("#search").addEventListener("input", render);
    document.querySelector("#status").addEventListener("change", render);
    document.querySelector("#sort").addEventListener("change", render);
    document.querySelector("#rows").addEventListener("click", event => {
      const button = event.target.closest("button[data-toggle]");
      if (!button) return;
      const id = Number(button.dataset.toggle);
      state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
      render();
    });
    document.querySelector("#download").addEventListener("click", () => {
      const term = document.querySelector("#search").value.trim().toLowerCase();
      const status = document.querySelector("#status").value;
      const data = sortGenes(state.genes.filter(g => (!status || g.validation_status === status) && (!term || [g.symbol,g.approved_symbol,g.gene_full_name,g.hgnc_id,g.ncbi_gene_id,g.ensembl_gene_id,g.cytoband,g.cancer_type,g.resistance_mechanism,g.validation_notes,sourceSearchText(g)].join(" ").toLowerCase().includes(term))));
      const keys = ["symbol","approved_symbol","gene_full_name","hgnc_id","ncbi_gene_id","ensembl_gene_id","cytoband","chromosome","genomic_start","genomic_end","gene_length_bp","gc_content_pct","cancer_type","resistance_mechanism","validation_status","validation_notes"];
      const rows = data.map(g => {
        const base = keys.map(k => g[k]);
        const records = sourceRecords(g);
        base.push(records.map(r => state.sources.find(source => source.source_id === r.source_id)?.title || r.source_id).join(" | "));
        base.push(records.map(r => r.mechanism_text).filter(Boolean).join(" | "));
        base.push(records.map(r => r.pmids_text).filter(Boolean).join(" | "));
        base.push(records.map(r => r.notes_text).filter(Boolean).join(" | "));
        base.push(records.map(r => {
          let raw = {};
          try { raw = JSON.parse(r.raw_values_json || "{}"); } catch { raw = {}; }
          if (r.source_id === "gear-2017-cancer-atc-l-enrichment") raw.enrichment_terms = gearTermsFor(g);
          return JSON.stringify(raw);
        }).filter(Boolean).join(" | "));
        return base.map(csvCell).join(",");
      });
      const csv = [[...keys,"curated_sources","curated_mechanisms","curated_pmids","curated_notes","curated_source_details_json"].join(","),...rows].join("\r\n");
      const link = document.createElement("a"); link.href = URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"})); link.download = "cancer-resistance-genes.csv"; link.click(); URL.revokeObjectURL(link.href);
    });
    Promise.all([fetch("./genes.json"),fetch("./metadata.json"),fetch("./gear-enrichment.json")]).then(async responses => {
      for (const response of responses) if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return Promise.all(responses.map(response => response.json()));
    }).then(([genes,metadata,gear]) => {
      state.genes = genes;
      state.gear = gear;
      state.sources = Array.isArray(metadata.curated_sources) ? metadata.curated_sources : [];
      const stamp = metadata.generated_at_utc ? new Date(metadata.generated_at_utc).toLocaleString() : "date unavailable";
      const curated = Number(metadata.curated_record_count || 0);
      const curatedGenes = Number(metadata.curated_gene_count || 0);
      document.querySelector("#updated").textContent = `${Number(metadata.record_count ?? genes.length).toLocaleString()} genes · ${curated.toLocaleString()} curated records across ${curatedGenes.toLocaleString()} genes · snapshot generated ${stamp}`;
      render();
    }).catch(error => {
      document.querySelector("#count").textContent = "Could not load the database snapshot";
      document.querySelector("#rows").innerHTML = `<tr><td colspan="7" class="error">Failed to load genes.json (${esc(error.message)}). Re-export the static snapshot and redeploy.</td></tr>`;
    });
  
