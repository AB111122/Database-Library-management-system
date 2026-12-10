/* DBA Console page controller */
window.DbaPage = (() => {
  let fragmentData = null;

  function switchTab(tabKey) {
    document.querySelectorAll('.dba-tab-btn').forEach((btn) => {
      const active = btn.dataset.tab === tabKey;
      btn.className = `dba-tab-btn inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold transition-colors ${
        active ? 'bg-indigo-600 text-white shadow-xs' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
      }`;
    });
    document.querySelectorAll('.dba-panel').forEach((p) => {
      p.classList.toggle('hidden', p.id !== `tab-${tabKey}`);
    });

    if (tabKey === 'fragmentation' || tabKey === 'allocation') loadFragmentation();
    else if (tabKey === 'replication') loadReplication();
    else if (tabKey === 'queries') loadDistributedPresets();
    else if (tabKey === 'transactions') loadPreparedXacts();
    else if (tabKey === 'consistency') runConsistency();
  }

  // ---- TAB 1 & 2: Fragmentation & Allocation ----
  async function loadFragmentation() {
    try {
      const data = await DLMS.api('/api/dba/fragments');
      fragmentData = data;

      // Render 4 node cards
      const cardsEl = document.getElementById('frag-node-cards');
      const nodeOrder = ['hq_db', 'khi_db', 'lhr_db', 'isb_db'];
      cardsEl.innerHTML = nodeOrder
        .map((n) => {
          const info = data.node_counts[n];
          const rowsHtml = Object.entries(info.tables)
            .map(
              ([tbl, cnt]) => `
              <div class="flex items-center justify-between py-1 border-b border-slate-100 dark:border-slate-800 last:border-0 text-xs">
                <span class="font-mono text-slate-600 dark:text-slate-300">${DLMS.escapeHtml(tbl)}</span>
                <span class="font-mono font-bold text-slate-900 dark:text-white">${cnt}</span>
              </div>
            `
            )
            .join('');
          return `
            <div class="rounded-2xl border border-slate-200 dark:border-slate-800 p-4 bg-slate-50/70 dark:bg-slate-800/40">
              <div class="flex items-center justify-between mb-2">
                ${DLMS.nodeBadge(n)}
                <span class="text-[11px] font-mono text-slate-400">:${info.port}</span>
              </div>
              <div class="text-xs font-bold mb-2">${DLMS.escapeHtml(info.label)}</div>
              <div>${rowsHtml}</div>
            </div>
          `;
        })
        .join('');

      // Render table matrix
      const matBody = document.getElementById('frag-matrix-tbody');
      matBody.innerHTML = data.table_matrix
        .map((row) => {
          const cell = (val) =>
            val === null
              ? '<span class="text-slate-300 dark:text-slate-700">—</span>'
              : `<span class="inline-flex px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 font-mono font-bold text-xs">${val}</span>`;
          return `
            <tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
              <td class="py-3 px-3 font-mono font-bold">${DLMS.escapeHtml(row.table)}</td>
              <td class="py-3 px-3">${DLMS.statusBadge(row.type)}</td>
              <td class="py-3 px-3 text-center">${cell(row.nodes.hq_db)}</td>
              <td class="py-3 px-3 text-center">${cell(row.nodes.khi_db)}</td>
              <td class="py-3 px-3 text-center">${cell(row.nodes.lhr_db)}</td>
              <td class="py-3 px-3 text-center">${cell(row.nodes.isb_db)}</td>
              <td class="py-3 px-3 text-xs text-slate-600 dark:text-slate-300">${DLMS.escapeHtml(row.rule)}</td>
            </tr>
          `;
        })
        .join('');

      renderAllocationTable();
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  function renderAllocationTable() {
    if (!fragmentData) return;
    const typeFilter = document.getElementById('alloc-type-filter').value;
    let rows = fragmentData.fragment_map;
    if (typeFilter !== 'all') rows = rows.filter((r) => r.fragment_type === typeFilter);

    document.getElementById('alloc-tbody').innerHTML = rows
      .map(
        (r) => `
        <tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
          <td class="py-2.5 px-3 font-mono font-semibold text-xs">${DLMS.escapeHtml(r.fragment_name)}</td>
          <td class="py-2.5 px-3 font-mono text-xs">${DLMS.escapeHtml(r.table_name)}</td>
          <td class="py-2.5 px-3">${DLMS.statusBadge(r.fragment_type)}</td>
          <td class="py-2.5 px-3">${DLMS.nodeBadge(r.allocated_node)}</td>
          <td class="py-2.5 px-3 font-mono text-[11px] text-slate-600 dark:text-slate-300">${DLMS.escapeHtml(r.predicate_or_columns)}</td>
          <td class="py-2.5 px-3 text-xs text-slate-500 dark:text-slate-400">${DLMS.escapeHtml(r.description)}</td>
        </tr>
      `
      )
      .join('');
  }

  // ---- TAB 3: Replication & Live Demo ----
  async function loadReplication() {
    try {
      const data = await DLMS.api('/api/dba/replication');
      const ok = data.mode === 'logical_replication';
      document.getElementById('rep-mode-banner').innerHTML = `
        <div class="rounded-xl border p-3.5 text-xs flex flex-wrap items-center justify-between gap-2 ${
          ok
            ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
            : 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200'
        }">
          <div>
            <strong>Mode:</strong> ${ok ? 'Native PostgreSQL 16 Logical Replication (ACTIVE)' : 'Degraded'} &bull;
            Publication: <code class="font-mono font-bold">${data.publications.map((p) => `${p.pubname} (${(p.tables || []).join(', ')})`).join('; ')}</code>
          </div>
          <div class="font-mono font-semibold">HQ Master: ${data.hq_counts.branches} branches, ${data.hq_counts.book_catalog} books</div>
        </div>
      `;

      document.getElementById('rep-branches-grid').innerHTML = data.branches
        .map((b) => {
          const sender = b.sender_stats || {};
          const sub = (b.subscriptions && b.subscriptions[0]) || {};
          return `
            <div class="rounded-xl border border-slate-200 dark:border-slate-800 p-4 space-y-2">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex items-center gap-2">
                  ${DLMS.nodeBadge(b.node)}
                  <span class="font-semibold text-sm">${DLMS.escapeHtml(b.label)}</span>
                  <span class="font-mono text-xs text-slate-400">(${DLMS.escapeHtml(b.sub_name)})</span>
                </div>
                <div class="flex items-center gap-2">
                  ${DLMS.statusBadge(b.active && b.in_sync ? 'online' : 'fail')}
                  <span class="text-xs font-mono ${b.lag_bytes === 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600'}">Lag: ${b.lag_bytes ?? 'N/A'} B</span>
                </div>
              </div>
              <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono text-slate-500 dark:text-slate-400 pt-1">
                <div>State: <span class="text-slate-800 dark:text-slate-200">${DLMS.escapeHtml(sender.state || 'N/A')}</span></div>
                <div>Replay LSN: <span class="text-slate-800 dark:text-slate-200">${DLMS.escapeHtml(sender.replay_lsn || sub.received_lsn || '—')}</span></div>
                <div>Branches: <span class="text-slate-800 dark:text-slate-200 font-bold">${b.counts.branches}</span></div>
                <div>Catalog: <span class="text-slate-800 dark:text-slate-200 font-bold">${b.counts.book_catalog}</span></div>
              </div>
            </div>
          `;
        })
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function runLiveReplicationDemo(e) {
    e.preventDefault();
    const isbn = document.getElementById('rd-isbn').value.trim();
    const payload = {
      isbn,
      title: document.getElementById('rd-title').value.trim(),
      author: document.getElementById('rd-author').value.trim(),
      category: document.getElementById('rd-category').value.trim(),
      publisher: document.getElementById('rd-publisher').value.trim(),
      publish_year: Number(document.getElementById('rd-year').value),
    };

    const tracker = document.getElementById('rep-demo-tracker');
    tracker.classList.remove('hidden');
    tracker.innerHTML = `<div class="text-xs text-slate-400">Inserting into hq_db.book_catalog...</div>`;

    const t0 = performance.now();
    try {
      await DLMS.api('/api/books', { method: 'POST', body: payload });
      DLMS.toast(`Inserted ${isbn} on hq_db! Polling branches for logical replication...`, 'info', 3000);

      // Poll up to 15 times (every 200ms) until all 3 branches receive the row
      let allPresent = false;
      for (let attempt = 1; attempt <= 15; attempt++) {
        const check = await DLMS.api(`/api/books/${encodeURIComponent(isbn)}/replication-check`);
        const elapsed = Math.round(performance.now() - t0);
        const order = ['hq_db', 'khi_db', 'lhr_db', 'isb_db'];
        allPresent = order.every((n) => check.nodes[n]?.present);

        tracker.innerHTML = `
          <div class="text-xs font-semibold flex items-center justify-between">
            <span>Propagation Tracker (${DLMS.escapeHtml(isbn)})</span>
            <span class="font-mono text-indigo-600 dark:text-indigo-400">${elapsed} ms</span>
          </div>
          <div class="grid grid-cols-2 gap-2">
            ${order
              .map((n) => {
                const ok = check.nodes[n]?.present;
                return `
                  <div class="rounded-lg border p-2 text-xs flex items-center justify-between ${
                    ok
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
                      : 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200'
                  }">
                    <span class="font-mono font-bold">${n}</span>
                    <span>${ok ? '✓ Synced' : '⏳ Waiting'}</span>
                  </div>
                `;
              })
              .join('')}
          </div>
        `;
        if (allPresent) break;
        await new Promise((r) => setTimeout(r, 200));
      }

      if (allPresent) {
        DLMS.toast(`Replicated ${isbn} to all 3 branches automatically!`, 'success');
        document.getElementById('rd-isbn').value = `978-9-99-${Math.floor(100000 + Math.random() * 899999)}-0`;
        loadReplication();
      }
    } catch (err) {
      tracker.innerHTML = `<div class="text-xs text-rose-500">${DLMS.escapeHtml(err.message)}</div>`;
      DLMS.toast(err.message, 'error');
    }
  }

  // ---- TAB 4: Distributed Queries ----
  async function loadDistributedPresets() {
    const grid = document.getElementById('dq-presets-grid');
    try {
      const data = await DLMS.api('/api/dba/queries');
      grid.innerHTML = data.presets
        .map(
          (p) => `
          <div class="rounded-xl border border-slate-200 dark:border-slate-800 p-4 flex flex-col justify-between gap-3 hover:border-indigo-400 dark:hover:border-indigo-600 transition-colors">
            <div>
              <div class="text-xs font-bold text-slate-900 dark:text-white">${DLMS.escapeHtml(p.title)}</div>
              <p class="text-[11px] text-slate-500 dark:text-slate-400 mt-1">${DLMS.escapeHtml(p.description)}</p>
            </div>
            <div class="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800">
              <div class="flex items-center gap-1 flex-wrap">${p.nodes_touched.map((n) => DLMS.nodeBadge(n)).join('')}</div>
              <button onclick="DbaPage.runPreset('${p.key}')" class="px-3 py-1 text-xs font-semibold rounded-lg bg-indigo-600 text-white hover:bg-indigo-700 shrink-0">Run</button>
            </div>
          </div>
        `
        )
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function runPreset(key) {
    const card = document.getElementById('dq-result-card');
    card.classList.remove('hidden');
    document.getElementById('dq-res-title').textContent = 'Executing distributed query...';
    try {
      const data = await DLMS.api(`/api/dba/queries/${key}`);
      document.getElementById('dq-res-title').textContent = data.title;
      document.getElementById('dq-res-meta').innerHTML = `
        <span>Executed on: ${DLMS.nodeBadge(data.executed_on)}</span>
        <span>Nodes touched: ${data.nodes_touched.map((n) => DLMS.nodeBadge(n)).join(' ')}</span>
        <span class="px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 font-mono font-bold">${data.execution_ms} ms</span>
        <span class="px-2 py-0.5 rounded bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 font-mono">${data.foreign_scan_count} Foreign Scans</span>
        <span class="font-mono text-slate-500">${data.row_count} rows</span>
      `;
      document.getElementById('dq-sql-box').textContent = data.sql;
      document.getElementById('dq-explain-box').innerHTML = DLMS.formatExplainHtml(data.explain_text);

      document.getElementById('dq-thead').innerHTML = `<tr>${data.columns.map((c) => `<th class="py-2 px-3 whitespace-nowrap">${DLMS.escapeHtml(c)}</th>`).join('')}</tr>`;
      document.getElementById('dq-tbody').innerHTML = data.rows
        .map(
          (r) => `<tr class="hover:bg-slate-50 dark:hover:bg-slate-800/40">${data.columns
            .map((c) => `<td class="py-2 px-3 whitespace-nowrap">${DLMS.escapeHtml(r[c] ?? '—')}</td>`)
            .join('')}</tr>`
        )
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  // ---- TAB 5: Transactions (2PC & Prepared Xacts) ----
  async function loadPreparedXacts() {
    try {
      const data = await DLMS.api('/api/dba/prepared-xacts');
      document.getElementById('sim-failure-toggle').checked = data.simulate_failure;
      const listEl = document.getElementById('prepared-xacts-list');
      if (!data.prepared_xacts.length) {
        listEl.innerHTML = `
          <div class="rounded-xl border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50/50 dark:bg-emerald-950/30 p-4 text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
            <i data-lucide="check-circle-2" class="w-4 h-4 shrink-0"></i>
            <span>Clean state: 0 dangling prepared transactions across HQ, Karachi, Lahore, and Islamabad.</span>
          </div>
        `;
        if (window.lucide) lucide.createIcons({ root: listEl });
        return;
      }

      listEl.innerHTML = data.prepared_xacts
        .map(
          (x) => `
          <div class="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/60 dark:bg-amber-950/30 p-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div class="flex items-center gap-2">${DLMS.nodeBadge(x.node)} <span class="font-mono font-bold">${DLMS.escapeHtml(x.gid)}</span></div>
              <div class="text-[11px] text-slate-500 mt-0.5">Prepared at ${DLMS.formatDateTime(x.prepared)} &bull; owner: ${DLMS.escapeHtml(x.owner)}</div>
            </div>
            <div class="flex gap-1.5">
              <button onclick="DbaPage.resolveXact('${x.node}','${DLMS.escapeHtml(x.gid)}','commit')" class="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold">Commit</button>
              <button onclick="DbaPage.resolveXact('${x.node}','${DLMS.escapeHtml(x.gid)}','rollback')" class="px-2.5 py-1 rounded-lg bg-rose-600 text-white font-semibold">Rollback</button>
            </div>
          </div>
        `
        )
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function resolveXact(node, gid, action) {
    try {
      await DLMS.api('/api/dba/prepared-xacts/resolve', { method: 'POST', body: { node, gid, action } });
      DLMS.toast(`${action.toUpperCase()} PREPARED '${gid}' on ${node} succeeded.`, 'success');
      loadPreparedXacts();
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function runQuick2PCDemo(forceFailure = null) {
    const logEl = document.getElementById('dba-2pc-log');
    logEl.innerHTML = `<div class="text-xs text-slate-400">Selecting Karachi member &amp; available Lahore copy...</div>`;
    try {
      const [mData, cData] = await Promise.all([
        DLMS.api('/api/members?branch_id=1'),
        DLMS.api('/api/copies?branch_id=2&status=available'),
      ]);
      const member = mData.members.find((m) => m.membership_status === 'active');
      const copy = cData.copies[0];
      if (!member || !copy) {
        DLMS.toast('Need at least 1 active Karachi member and 1 available Lahore copy for demo.', 'warning');
        return;
      }

      const body = { member_id: member.member_id, copy_id: copy.copy_id, loan_days: 14 };
      if (forceFailure !== null) body.simulate_failure = forceFailure;

      const res = await DLMS.api('/api/borrow', { method: 'POST', body });
      DLMS.renderTransactionSteps(logEl, res);
      DLMS.toast(`2PC Cross-Branch Borrow #${res.borrowing.borrow_id} committed across lhr_db & khi_db!`, 'success');
      loadPreparedXacts();
    } catch (err) {
      if (err.data && err.data.steps) {
        DLMS.renderTransactionSteps(logEl, err.data);
        DLMS.toast('Simulated failure triggered — ROLLBACK PREPARED left both nodes consistent!', 'warning', 5500);
        loadPreparedXacts();
      } else {
        DLMS.toast(err.message, 'error');
      }
    }
  }

  // ---- TAB 6: Consistency Checker ----
  async function runConsistency() {
    const banner = document.getElementById('consistency-banner');
    const list = document.getElementById('consistency-list');
    banner.innerHTML = `<div class="text-xs text-slate-400">Running 10 distributed integrity checks across all 4 nodes...</div>`;
    list.innerHTML = '';

    try {
      const data = await DLMS.api('/api/dba/consistency');
      const allPass = data.overall_status === 'PASS';
      banner.innerHTML = `
        <div class="rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3 ${
          allPass
            ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
            : 'border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200'
        }">
          <div class="flex items-center gap-3">
            <div class="text-2xl font-extrabold">${data.overall_status}</div>
            <div class="text-xs">
              <div class="font-bold">${data.passed} / ${data.total} Consistency Checks Passed</div>
              <div class="opacity-75">Verified at ${DLMS.formatDateTime(data.checked_at)}</div>
            </div>
          </div>
          ${DLMS.statusBadge(data.overall_status)}
        </div>
      `;

      list.innerHTML = data.checks
        .map(
          (c) => `
          <details class="rounded-xl border border-slate-200 dark:border-slate-800 p-3.5 bg-slate-50/60 dark:bg-slate-800/40">
            <summary class="cursor-pointer flex flex-wrap items-center justify-between gap-2 text-xs list-none">
              <div class="flex items-center gap-2.5">
                ${DLMS.statusBadge(c.status)}
                <span class="px-2 py-0.5 rounded bg-slate-200/70 dark:bg-slate-700/70 text-[11px] font-semibold">${DLMS.escapeHtml(c.category)}</span>
                <span class="font-bold text-slate-900 dark:text-white">${DLMS.escapeHtml(c.name)}</span>
              </div>
              <span class="text-slate-500 dark:text-slate-400">${DLMS.escapeHtml(c.summary)}</span>
            </summary>
            <pre class="mt-3 p-3 rounded-lg bg-slate-950 text-slate-200 text-[11px] font-mono overflow-x-auto">${DLMS.escapeHtml(JSON.stringify(c.details, null, 2))}</pre>
          </details>
        `
        )
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('rd-isbn').value = `978-9-99-${Math.floor(100000 + Math.random() * 899999)}-0`;

    document.querySelectorAll('.dba-tab-btn').forEach((btn) => {
      btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    document.getElementById('alloc-type-filter').addEventListener('change', renderAllocationTable);
    document.getElementById('rep-demo-form').addEventListener('submit', runLiveReplicationDemo);
    document.getElementById('dq-toggle-explain').addEventListener('click', () => {
      document.getElementById('dq-explain-box').classList.toggle('hidden');
    });

    document.getElementById('sim-failure-toggle').addEventListener('change', async (e) => {
      const enabled = e.target.checked;
      try {
        await DLMS.api('/api/dba/simulate-failure', { method: 'POST', body: { enabled } });
        DLMS.toast(
          enabled ? 'Simulate-Failure ENABLED: next 2PC will fail at PREPARE and rollback cleanly.' : 'Simulate-Failure DISABLED: normal 2PC commits restored.',
          enabled ? 'warning' : 'success'
        );
      } catch (err) {
        DLMS.toast(err.message, 'error');
      }
    });

    document.getElementById('dba-run-2pc-btn').addEventListener('click', () => runQuick2PCDemo(null));
    document.getElementById('dba-run-2pc-fail-btn').addEventListener('click', () => runQuick2PCDemo(true));
    document.getElementById('run-consistency-btn').addEventListener('click', runConsistency);

    // Support deep link hash like /dba#transactions
    const hashTab = window.location.hash.replace('#', '');
    const validTabs = ['fragmentation', 'allocation', 'replication', 'queries', 'transactions', 'consistency'];
    switchTab(validTabs.includes(hashTab) ? hashTab : 'fragmentation');
  });

  return {
    loadFragmentation,
    loadReplication,
    loadPreparedXacts,
    runPreset,
    resolveXact,
    runConsistency,
  };
})();
