/* Dashboard page controller */
(() => {
  let barChart = null;
  let doughnutChart = null;
  let lastData = null;

  function renderNodeHealth(nodes) {
    const grid = document.getElementById('node-health-grid');
    grid.innerHTML = nodes
      .map((n) => {
        const online = n.status === 'online';
        return `
          <div class="rounded-xl border p-4 transition-all ${
            online
              ? 'border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40'
              : 'border-rose-300 dark:border-rose-800 bg-rose-50/70 dark:bg-rose-950/30'
          }">
            <div class="flex items-center justify-between mb-2">
              <div class="flex items-center gap-2">
                <span class="w-2.5 h-2.5 rounded-full ${online ? 'bg-emerald-500 text-emerald-500 node-pulse' : 'bg-rose-500'}"></span>
                <span class="font-mono text-sm font-bold">${DLMS.escapeHtml(n.node)}</span>
              </div>
              <span class="text-xs font-mono px-2 py-0.5 rounded-md bg-slate-200/70 dark:bg-slate-700/70">:${n.port}</span>
            </div>
            <div class="text-xs font-semibold text-slate-700 dark:text-slate-200">${DLMS.escapeHtml(n.label)}</div>
            <div class="mt-3 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
              <span>${online ? `WAL: ${DLMS.escapeHtml(n.wal_level)} &bull; 2PC: ${n.max_prepared_transactions}` : DLMS.escapeHtml(n.error || 'Unreachable')}</span>
              <span class="font-mono font-semibold ${online ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-500'}">${n.latency_ms} ms</span>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function renderCharts(data) {
    const isDark = document.documentElement.classList.contains('dark');
    const textColor = isDark ? '#cbd5e1' : '#475569';
    const gridColor = isDark ? 'rgba(148,163,184,0.12)' : 'rgba(148,163,184,0.25)';

    // Bar chart: Loans per branch
    const barCtx = document.getElementById('loans-branch-chart');
    if (barChart) barChart.destroy();
    barChart = new Chart(barCtx, {
      type: 'bar',
      data: {
        labels: data.loans_per_branch.map((b) => b.city),
        datasets: [
          {
            label: 'Total Loans',
            data: data.loans_per_branch.map((b) => b.total_loans),
            backgroundColor: '#6366f1',
            borderRadius: 8,
          },
          {
            label: 'Active Loans',
            data: data.loans_per_branch.map((b) => b.active_loans),
            backgroundColor: '#f59e0b',
            borderRadius: 8,
          },
          {
            label: 'Cross-Branch (2PC)',
            data: data.loans_per_branch.map((b) => b.cross_branch_loans),
            backgroundColor: '#10b981',
            borderRadius: 8,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: textColor, boxWidth: 12, font: { family: 'Inter', size: 12 } } },
        },
        scales: {
          x: { ticks: { color: textColor }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { stepSize: 1, color: textColor }, grid: { color: gridColor } },
        },
      },
    });

    // Doughnut chart: Copy status
    const donutCtx = document.getElementById('copy-status-chart');
    if (doughnutChart) doughnutChart.destroy();
    const cs = data.copy_status;
    doughnutChart = new Chart(donutCtx, {
      type: 'doughnut',
      data: {
        labels: ['Available', 'Borrowed', 'Lost'],
        datasets: [
          {
            data: [cs.available, cs.borrowed, cs.lost],
            backgroundColor: ['#10b981', '#f59e0b', '#f43f5e'],
            borderWidth: 0,
            hoverOffset: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '66%',
        plugins: {
          legend: { position: 'bottom', labels: { color: textColor, padding: 16, font: { family: 'Inter', size: 12 } } },
        },
      },
    });
  }

  function renderActivity(items) {
    const feed = document.getElementById('activity-feed');
    if (!items || !items.length) {
      feed.innerHTML = `<div class="py-6 text-center text-sm text-slate-400">No audit events recorded yet.</div>`;
      return;
    }
    feed.innerHTML = items
      .map(
        (ev) => `
        <div class="py-3 flex flex-col sm:flex-row sm:items-center gap-2 text-xs">
          <div class="flex items-center gap-2 shrink-0">
            ${DLMS.nodeBadge(ev.node)}
            <span class="font-mono font-semibold text-slate-700 dark:text-slate-200">${DLMS.escapeHtml(ev.action)}</span>
          </div>
          <div class="text-slate-600 dark:text-slate-300 flex-1 min-w-0 truncate" title="${DLMS.escapeHtml(ev.details)}">${DLMS.escapeHtml(ev.details)}</div>
          <div class="text-[11px] text-slate-400 font-mono shrink-0">${DLMS.formatDateTime(ev.created_at)}</div>
        </div>
      `
      )
      .join('');
  }

  async function loadDashboard() {
    try {
      const data = await DLMS.api('/api/dashboard');
      lastData = data;
      const s = data.stats;
      document.getElementById('stat-books').textContent = s.total_books;
      document.getElementById('stat-copies').textContent = s.total_copies;
      document.getElementById('stat-copies-sub').textContent = `${s.available_copies} available / ${s.borrowed_copies} borrowed`;
      document.getElementById('stat-members').textContent = s.total_members;
      document.getElementById('stat-active-loans').textContent = s.active_loans;
      document.getElementById('stat-cross-sub').textContent = `${s.cross_branch_loans} cross-branch total`;
      document.getElementById('stat-overdue').textContent = s.overdue_loans;

      renderNodeHealth(data.nodes);
      renderCharts(data);
      renderActivity(data.recent_activity);
      DLMS.refreshHeaderNodes();
    } catch (err) {
      DLMS.toast(`Dashboard error: ${err.message}`, 'error');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadDashboard();
    document.getElementById('refresh-dashboard-btn').addEventListener('click', () => {
      loadDashboard();
      DLMS.toast('Dashboard refreshed from all 4 nodes.', 'info', 2000);
    });
    window.addEventListener('dlms:theme-changed', () => {
      if (lastData) renderCharts(lastData);
    });
  });
})();
