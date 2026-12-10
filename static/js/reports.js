/* Centralized Reports page controller */
(() => {
  let currentReport = 'branch_inventory';
  let currentData = null;
  let sortKey = null;
  let sortDir = 'asc';

  function prettyCol(col) {
    return col.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function formatCell(col, val) {
    if (val === null || val === undefined) return '<span class="text-slate-400">—</span>';
    if (col === 'effective_status' || col === 'loan_state' || col === 'membership_status' || col === 'status') {
      return DLMS.statusBadge(val);
    }
    if (col === 'source_node' || col === 'stored_on_node') {
      return DLMS.nodeBadge(val);
    }
    if (col === 'is_cross_branch') {
      return val
        ? '<span class="px-2 py-0.5 rounded-full text-xs font-semibold bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">Yes (2PC)</span>'
        : '<span class="text-slate-400 text-xs">Local</span>';
    }
    if (col.includes('fine') || col.endsWith('_rs')) {
      return `<span class="font-mono font-semibold ${Number(val) > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-slate-500'}">Rs ${val}</span>`;
    }
    if (col.endsWith('_pct')) {
      return `<span class="font-mono font-semibold">${val}%</span>`;
    }
    return DLMS.escapeHtml(val);
  }

  function renderTable() {
    if (!currentData) return;
    const filter = document.getElementById('rpt-search').value.trim().toLowerCase();
    let rows = currentData.rows || [];
    if (filter) {
      rows = rows.filter((r) => Object.values(r).some((v) => String(v ?? '').toLowerCase().includes(filter)));
    }
    if (sortKey) {
      rows = DLMS.sortRows(rows, sortKey, sortDir);
    }

    const cols = currentData.columns || [];
    const thead = document.getElementById('rpt-thead');
    const tbody = document.getElementById('rpt-tbody');

    thead.innerHTML = `<tr>${cols
      .map(
        (c) => `<th class="py-2.5 px-3.5 sortable whitespace-nowrap" data-col="${DLMS.escapeHtml(c)}">${DLMS.escapeHtml(prettyCol(c))}${sortKey === c ? (sortDir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`
      )
      .join('')}</tr>`;

    thead.querySelectorAll('th.sortable').forEach((th) => {
      th.addEventListener('click', () => {
        const col = th.dataset.col;
        if (sortKey === col) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
        else { sortKey = col; sortDir = 'asc'; }
        renderTable();
      });
    });

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="${Math.max(1, cols.length)}" class="py-10 text-center text-slate-400">No rows returned.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows
      .map(
        (r) => `<tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">${cols
          .map((c) => `<td class="py-2.5 px-3.5 whitespace-nowrap">${formatCell(c, r[c])}</td>`)
          .join('')}</tr>`
      )
      .join('');
  }

  async function loadReport(key) {
    currentReport = key;
    sortKey = null;
    document.getElementById('explain-panel').classList.add('hidden');
    document.getElementById('rpt-tbody').innerHTML = `<tr><td class="py-10 text-center text-slate-400">Querying distributed views across all 4 nodes...</td></tr>`;

    try {
      const data = await DLMS.api(`/api/reports/${key}`);
      currentData = data;
      document.getElementById('rpt-title').textContent = data.title;
      document.getElementById('rpt-desc').textContent = data.description;
      document.getElementById('rpt-meta').innerHTML = `
        <span class="px-2.5 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 font-mono">View: ${DLMS.escapeHtml(data.view)}</span>
        <span class="px-2.5 py-0.5 rounded-md bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 font-mono font-semibold">${data.execution_ms} ms</span>
        <span class="px-2.5 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 font-mono">${data.row_count} rows</span>
        <span class="flex items-center gap-1">${data.nodes_touched.map((n) => DLMS.nodeBadge(n)).join('')}</span>
      `;

      const summaryEl = document.getElementById('rpt-branch-summary');
      if (data.branch_summary && data.branch_summary.length) {
        summaryEl.classList.remove('hidden');
        summaryEl.innerHTML = data.branch_summary
          .map(
            (b) => `
            <div class="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50 p-3 flex items-center justify-between">
              <div>
                <div class="text-xs font-bold">${DLMS.escapeHtml(b.branch_name)}</div>
                <div class="text-[11px] text-slate-500">${b.active_members} active members</div>
              </div>
              <div class="text-xl font-extrabold text-indigo-600 dark:text-indigo-400">${b.member_count}</div>
            </div>
          `
          )
          .join('');
      } else {
        summaryEl.classList.add('hidden');
      }

      renderTable();
    } catch (err) {
      DLMS.toast(`Report failed: ${err.message}`, 'error');
    }
  }

  async function loadExplain() {
    const panel = document.getElementById('explain-panel');
    const body = document.getElementById('explain-body');
    panel.classList.remove('hidden');
    body.textContent = 'Running EXPLAIN (VERBOSE) on hq_db...';
    try {
      const data = await DLMS.api(`/api/dba/explain?report=${encodeURIComponent(currentReport)}`);
      document.getElementById('explain-sql').textContent = data.sql;
      document.getElementById('explain-scan-badge').textContent = `${data.foreign_scan_count} Foreign Scan node(s) • ${data.execution_ms} ms`;
      body.innerHTML = DLMS.formatExplainHtml(data.plan_text);
    } catch (err) {
      body.textContent = `Error: ${err.message}`;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.report-tab-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.report;
        document.querySelectorAll('.report-tab-btn').forEach((b) => {
          const active = b.dataset.report === key;
          b.className = `report-tab-btn px-3.5 py-2 rounded-xl text-xs font-semibold transition-colors ${
            active ? 'bg-indigo-600 text-white shadow-xs' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
          }`;
        });
        loadReport(key);
      });
    });

    document.getElementById('rpt-search').addEventListener('input', renderTable);
    document.getElementById('rpt-explain-btn').addEventListener('click', loadExplain);
    document.getElementById('rpt-csv-btn').addEventListener('click', () => {
      if (!currentData) return;
      DLMS.exportCSV(`dlms_${currentData.report}.csv`, currentData.columns, currentData.rows);
      DLMS.toast(`Exported dlms_${currentData.report}.csv`, 'success', 2500);
    });

    loadReport(currentReport);
  });
})();
