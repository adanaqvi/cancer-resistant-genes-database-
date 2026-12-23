const state = { genes: [], expanded: new Set() };
    const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[ch]));
    const val = value => value === null || value === undefined || value === "" ? "—" : esc(value);
    const coord = g => g.chromosome && g.genomic_start && g.genomic_end ? `chr${g.chromosome}:${Number(g.genomic_start).toLocaleString()}–${Number(g.genomic_end).toLocaleString()}` : "—";
    const formatLocation = g => `${coord(g)}${g.cytoband ? ` · ${esc(g.cytoband)}` : ""}`;
    function detail(g) {
      const pairs = [
        ["Full name",g.gene_full_name], ["HGNC ID",g.hgnc_id], ["NCBI Gene ID",g.ncbi_gene_id],
        ["Ensembl Gene ID",g.ensembl_gene_id], ["Gene length",g.gene_length_bp ? `${Number(g.gene_length_bp).toLocaleString()} bp` : null],
        ["GC content",g.gc_content_pct === null ? null : `${g.gc_content_pct}%`],
        ["Approved symbol",g.approved_symbol], ["Validation notes",g.validation_notes]
      ];
      return `<dl class="detail-grid">${pairs.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${val(v)}</dd></div>`).join("")}</dl>`;
    }
    function render() {
      const term = document.querySelector("#search").value.trim().toLowerCase();
      const status = document.querySelector("#status").value;
      const filtered = state.genes.filter(g => {
        if (status && g.validation_status !== status) return false;
        if (!term) return true;
        return [g.symbol,g.approved_symbol,g.gene_full_name,g.hgnc_id,g.ncbi_gene_id,g.ensembl_gene_id,g.cytoband,g.cancer_type,g.resistance_mechanism,g.validation_notes].join(" ").toLowerCase().includes(term);
      });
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
        return `<tr><td><span class="symbol">${esc(symbol)}</span>${g.approved_symbol && g.approved_symbol !== g.symbol ? `<div class="small">input: ${esc(g.symbol)}</div>` : ""}</td><td>${esc(ids)}${g.ensembl_gene_id ? `<div class="small">${esc(g.ensembl_gene_id)}</div>` : ""}</td><td>${formatLocation(g)}</td><td>${val(g.cancer_type)}</td><td class="mechanism">${val(g.resistance_mechanism)}</td><td><span class="tag ${esc(statusClass)}">${val(g.validation_status)}</span></td><td><button class="expand" type="button" data-toggle="${id}" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} details for ${esc(symbol)}">${open ? "−" : "+"}</button></td></tr>${open ? `<tr class="detail-row"><td colspan="7">${detail(g)}</td></tr>` : ""}`;
      }).join("");
    }
    function csvCell(value) { return `"${String(value ?? "").replaceAll('"','""')}"`; }
    document.querySelector("#search").addEventListener("input", render);
    document.querySelector("#status").addEventListener("change", render);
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
      const data = state.genes.filter(g => (!status || g.validation_status === status) && (!term || [g.symbol,g.approved_symbol,g.gene_full_name,g.hgnc_id,g.ncbi_gene_id,g.ensembl_gene_id,g.cytoband,g.cancer_type,g.resistance_mechanism,g.validation_notes].join(" ").toLowerCase().includes(term)));
      const keys = ["symbol","approved_symbol","gene_full_name","hgnc_id","ncbi_gene_id","ensembl_gene_id","cytoband","chromosome","genomic_start","genomic_end","gene_length_bp","gc_content_pct","cancer_type","resistance_mechanism","validation_status","validation_notes"];
      const csv = [keys.join(","),...data.map(g=>keys.map(k=>csvCell(g[k])).join(","))].join("\r\n");
      const link = document.createElement("a"); link.href = URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"})); link.download = "cancer-resistance-genes.csv"; link.click(); URL.revokeObjectURL(link.href);
    });
    Promise.all([fetch("./genes.json"),fetch("./metadata.json")]).then(async responses => {
      for (const response of responses) if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return Promise.all(responses.map(response => response.json()));
    }).then(([genes,metadata]) => {
      state.genes = genes;
      const stamp = metadata.generated_at_utc ? new Date(metadata.generated_at_utc).toLocaleString() : "date unavailable";
      document.querySelector("#updated").textContent = `${Number(metadata.record_count ?? genes.length).toLocaleString()} records · snapshot generated ${stamp}`;
      render();
    }).catch(error => {
      document.querySelector("#count").textContent = "Could not load the database snapshot";
      document.querySelector("#rows").innerHTML = `<tr><td colspan="7" class="error">Failed to load genes.json (${esc(error.message)}). Re-export the static snapshot and redeploy.</td></tr>`;
    });
  
