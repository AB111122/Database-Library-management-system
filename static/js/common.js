/* Shared frontend utilities: API wrapper, toast notifications, dark-mode toggle, badges, CSV export, node health bar */

const DLMS = (() => {
  // ---- Theme Management ----
  function initTheme() {
    const saved = localStorage.getItem('dlms-theme');
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (saved === 'dark' || (!saved && prefersDark)) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
    updateThemeIcon();
  }

  function toggleTheme() {
    const isDark = document.documentElement.classList.toggle('dark');
    localStorage.setItem('dlms-theme', isDark ? 'dark' : 'light');
    updateThemeIcon();
    window.dispatchEvent(new CustomEvent('dlms:theme-changed', { detail: { dark: isDark } }));
  }

  function updateThemeIcon() {
    const isDark = document.documentElement.classList.contains('dark');
    const sun = document.getElementById('theme-icon-sun');
    const moon = document.getElementById('theme-icon-moon');
    if (sun && moon) {
      sun.classList.toggle('hidden', !isDark);
      moon.classList.toggle('hidden', isDark);
    }
  }

  // ---- Toast Notifications ----
  function toast(message, type = 'info', duration = 4200) {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const palette = {
      success: 'bg-emerald-600 text-white border-emerald-500',
      error: 'bg-rose-600 text-white border-rose-500',
      warning: 'bg-amber-500 text-white border-amber-400',
      info: 'bg-indigo-600 text-white border-indigo-500',
    };
    const icons = {
      success: 'check-circle-2',
      error: 'alert-octagon',
      warning: 'alert-triangle',
      info: 'info',
    };

    const el = document.createElement('div');
    el.className = `pointer-events-auto flex items-start gap-2.5 px-4 py-3 rounded-xl border shadow-lg text-sm font-medium transition-all duration-300 translate-y-2 opacity-0 max-w-md ${palette[type] || palette.info}`;
    el.innerHTML = `
      <i data-lucide="${icons[type] || 'info'}" class="w-4 h-4 mt-0.5 shrink-0"></i>
      <span class="flex-1 leading-snug">${escapeHtml(message)}</span>
      <button class="opacity-75 hover:opacity-100 ml-1" onclick="this.parentElement.remove()">
        <i data-lucide="x" class="w-4 h-4"></i>
      </button>
    `;
    container.appendChild(el);
    if (window.lucide) lucide.createIcons({ root: el });

    requestAnimationFrame(() => {
      el.classList.remove('translate-y-2', 'opacity-0');
    });

    setTimeout(() => {
      el.classList.add('opacity-0', 'translate-y-2');
      setTimeout(() => el.remove(), 300);
    }, duration);
  }

  // ---- API Fetch Wrapper ----
  async function api(url, options = {}) {
    const config = {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    };
    if (config.body && typeof config.body !== 'string') {
      config.body = JSON.stringify(config.body);
    }
    const resp = await fetch(url, config);
    let data = null;
    try {
      data = await resp.json();
    } catch {
      data = { error: `HTTP ${resp.status} ${resp.statusText}` };
    }
    if (!resp.ok) {
      const err = new Error(data.error || `Request failed (${resp.status})`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  // ---- HTML Escaping & Formatting ----
  function escapeHtml(val) {
    if (val === null || val === undefined) return '';
    return String(val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function statusBadge(status) {
    const s = String(status || '').toLowerCase();
    const map = {
      available: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
      active: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
      pass: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
      online: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
      returned: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border-slate-200 dark:border-slate-700',
      borrowed: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300 border-amber-200 dark:border-amber-800',
      returned_late: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300 border-amber-200 dark:border-amber-800',
      suspended: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300 border-amber-200 dark:border-amber-800',
      overdue: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300 border-rose-200 dark:border-rose-800',
      lost: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300 border-rose-200 dark:border-rose-800',
      fail: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300 border-rose-200 dark:border-rose-800',
      offline: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300 border-rose-200 dark:border-rose-800',
      expired: 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300 border-rose-200 dark:border-rose-800',
      replicated: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800',
      horizontal: 'bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300 border-sky-200 dark:border-sky-800',
      vertical: 'bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-300 border-violet-200 dark:border-violet-800',
    };
    const cls = map[s] || 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border-slate-200 dark:border-slate-700';
    return `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}">${escapeHtml(status)}</span>`;
  }

  function nodeBadge(node) {
    const map = {
      hq_db: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300',
      khi_db: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
      lhr_db: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300',
      isb_db: 'bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300',
      coordinator: 'bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-300',
    };
    const cls = map[node] || 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300';
    return `<span class="inline-flex items-center px-2 py-0.5 rounded-md font-mono text-xs font-semibold ${cls}">${escapeHtml(node)}</span>`;
  }

  function formatDateTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function formatExplainHtml(planText) {
    return escapeHtml(planText)
      .split('\n')
      .map((line) => {
        if (line.includes('Foreign Scan')) {
          return `<div class="bg-indigo-500/15 text-indigo-300 font-semibold px-2 py-0.5 rounded">${line}</div>`;
        }
        if (line.includes('Remote SQL:')) {
          return `<div class="bg-emerald-500/15 text-emerald-300 px-2 py-0.5 rounded">${line}</div>`;
        }
        return `<div class="px-2">${line}</div>`;
      })
      .join('');
  }

  // ---- Render Animated 2PC / Local Transaction Step Trace ----
  function renderTransactionSteps(containerEl, result) {
    if (!containerEl) return;
    const steps = result.steps || [];
    const is2pc = result.mode === '2pc';
    const ok = result.success !== false;

    const headerBg = ok
      ? 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800'
      : 'bg-rose-50 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800';
    const headerText = ok
      ? 'text-emerald-800 dark:text-emerald-200'
      : 'text-rose-800 dark:text-rose-200';

    containerEl.innerHTML = `
      <div class="rounded-xl border p-4 ${headerBg}">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div class="flex items-center gap-2 ${headerText} font-semibold text-sm">
            <i data-lucide="${ok ? 'check-circle-2' : 'rotate-ccw'}" class="w-4 h-4"></i>
            <span>${is2pc ? 'Two-Phase Commit (2PC)' : 'Local ACID Transaction'} — ${ok ? 'COMMITTED' : 'ROLLED BACK CLEANLY'}</span>
          </div>
          <div class="flex flex-wrap items-center gap-1.5">
            ${(result.participants || []).map((p) => nodeBadge(p)).join('')}
          </div>
        </div>
        ${result.gid_copy ? `<div class="text-xs font-mono text-slate-500 dark:text-slate-400 mb-3">GIDs: <span class="text-slate-700 dark:text-slate-200">${escapeHtml(result.gid_copy)}</span> &bull; <span class="text-slate-700 dark:text-slate-200">${escapeHtml(result.gid_member || '')}</span></div>` : ''}
        <ol id="${containerEl.id}-list" class="space-y-2"></ol>
      </div>
    `;
    if (window.lucide) lucide.createIcons({ root: containerEl });

    const listEl = document.getElementById(`${containerEl.id}-list`);
    steps.forEach((step, idx) => {
      setTimeout(() => {
        const dotColor =
          step.status === 'ok'
            ? 'bg-emerald-500'
            : step.status === 'rolled_back'
            ? 'bg-amber-500'
            : 'bg-rose-500';
        const li = document.createElement('li');
        li.className = 'tx-step-animate flex items-start gap-3 p-2.5 rounded-lg bg-white/85 dark:bg-slate-900/75 border border-slate-200/70 dark:border-slate-700/70 text-xs';
        li.innerHTML = `
          <span class="w-2.5 h-2.5 rounded-full mt-1 shrink-0 ${dotColor}"></span>
          <div class="flex-1 min-w-0">
            <div class="flex flex-wrap items-center gap-2 mb-0.5">
              <span class="font-semibold text-slate-800 dark:text-slate-100">${escapeHtml(step.phase)}</span>
              ${nodeBadge(step.node)}
              <span class="font-mono text-[11px] text-indigo-600 dark:text-indigo-400">${escapeHtml(step.action)}</span>
              <span class="ml-auto text-[11px] text-slate-400 font-mono">+${step.elapsed_ms} ms</span>
            </div>
            <p class="text-slate-600 dark:text-slate-300 leading-relaxed">${escapeHtml(step.detail)}</p>
          </div>
        `;
        listEl.appendChild(li);
      }, idx * 180);
    });
  }

  // ---- CSV Export ----
  function exportCSV(filename, columns, rows) {
    const esc = (v) => {
      if (v === null || v === undefined) return '';
      const s = String(v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const header = columns.map(esc).join(',');
    const body = rows.map((r) => columns.map((c) => esc(r[c])).join(',')).join('\n');
    const blob = new Blob([`${header}\n${body}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  // ---- Generic Sort Helper ----
  function sortRows(rows, key, dir = 'asc') {
    const mult = dir === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const va = a[key];
      const vb = b[key];
      if (va === vb) return 0;
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * mult;
      return String(va).localeCompare(String(vb), undefined, { numeric: true, sensitivity: 'base' }) * mult;
    });
  }

  // ---- Top Header Node Health Strip ----
  async function refreshHeaderNodes() {
    const el = document.getElementById('header-node-strip');
    if (!el) return;
    try {
      const data = await api('/api/nodes/health');
      el.innerHTML = data.nodes
        .map((n) => {
          const online = n.status === 'online';
          const shortName = n.node.replace('_db', '').toUpperCase();
          return `
            <span title="${escapeHtml(n.label)} (port ${n.port}) — ${n.latency_ms} ms"
                  class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
                    online
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800'
                      : 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/50 dark:text-rose-300 dark:border-rose-800'
                  }">
              <span class="w-2 h-2 rounded-full ${online ? 'bg-emerald-500' : 'bg-rose-500'}"></span>
              <span class="font-mono">${shortName}</span>
            </span>
          `;
        })
        .join('');
    } catch {
      el.innerHTML = `<span class="text-xs text-rose-500">Node check failed</span>`;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initTheme();
    if (window.lucide) lucide.createIcons();
    const btn = document.getElementById('theme-toggle-btn');
    if (btn) btn.addEventListener('click', toggleTheme);

    const mobileBtn = document.getElementById('mobile-menu-btn');
    const sidebar = document.getElementById('app-sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    if (mobileBtn && sidebar && overlay) {
      const closeSidebar = () => {
        sidebar.classList.add('-translate-x-full');
        overlay.classList.add('hidden');
      };
      mobileBtn.addEventListener('click', () => {
        sidebar.classList.toggle('-translate-x-full');
        overlay.classList.toggle('hidden');
      });
      overlay.addEventListener('click', closeSidebar);
    }

    refreshHeaderNodes();
  });

  return {
    api,
    toast,
    escapeHtml,
    statusBadge,
    nodeBadge,
    formatDateTime,
    formatExplainHtml,
    renderTransactionSteps,
    exportCSV,
    sortRows,
    refreshHeaderNodes,
  };
})();
