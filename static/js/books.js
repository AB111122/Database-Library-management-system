/* Books & Catalog page controller */
window.BooksPage = (() => {
  let allBooks = [];
  let sortKey = 'title';
  let sortDir = 'asc';

  function branchPill(label, avail, total) {
    const cls =
      avail > 0
        ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800'
        : total > 0
        ? 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800'
        : 'bg-slate-100 text-slate-400 border-slate-200 dark:bg-slate-800 dark:text-slate-500 dark:border-slate-700';
    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border font-mono text-[11px] font-semibold ${cls}">${label}: ${avail}/${total}</span>`;
  }

  function renderBooks() {
    const tbody = document.getElementById('books-tbody');
    const sorted = DLMS.sortRows(allBooks, sortKey, sortDir);
    if (!sorted.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="py-10 text-center text-slate-400">No books match your filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = sorted
      .map(
        (b) => `
        <tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors">
          <td class="py-3 px-4">
            <div class="font-semibold text-slate-900 dark:text-white">${DLMS.escapeHtml(b.title)}</div>
            <div class="text-xs font-mono text-slate-400">${DLMS.escapeHtml(b.isbn)} &bull; ${DLMS.escapeHtml(b.publisher)}</div>
          </td>
          <td class="py-3 px-4 text-slate-700 dark:text-slate-300">${DLMS.escapeHtml(b.author)}</td>
          <td class="py-3 px-4">
            <span class="inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">${DLMS.escapeHtml(b.category)}</span>
          </td>
          <td class="py-3 px-4 font-mono text-xs text-slate-500">${b.publish_year}</td>
          <td class="py-3 px-4">
            <div class="flex flex-wrap gap-1.5">
              ${branchPill('KHI', b.khi_available, b.khi_total)}
              ${branchPill('LHR', b.lhr_available, b.lhr_total)}
              ${branchPill('ISB', b.isb_available, b.isb_total)}
            </div>
          </td>
          <td class="py-3 px-4 text-right whitespace-nowrap">
            <div class="inline-flex items-center gap-1">
              <button title="Find across branches" onclick="BooksPage.findAcrossBranches('${DLMS.escapeHtml(b.isbn)}')"
                      class="p-1.5 rounded-lg text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-950/60">
                <i data-lucide="globe-2" class="w-4 h-4"></i>
              </button>
              <button title="Add Copy" onclick="BooksPage.openCopyModal('${DLMS.escapeHtml(b.isbn)}')"
                      class="p-1.5 rounded-lg text-emerald-600 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/60">
                <i data-lucide="plus-square" class="w-4 h-4"></i>
              </button>
              <button title="Edit Book" onclick="BooksPage.openEditModal('${DLMS.escapeHtml(b.isbn)}')"
                      class="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800">
                <i data-lucide="pencil" class="w-4 h-4"></i>
              </button>
              <button title="Delete Book" onclick="BooksPage.deleteBook('${DLMS.escapeHtml(b.isbn)}', '${DLMS.escapeHtml(b.title)}')"
                      class="p-1.5 rounded-lg text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/60">
                <i data-lucide="trash-2" class="w-4 h-4"></i>
              </button>
            </div>
          </td>
        </tr>
      `
      )
      .join('');
    if (window.lucide) lucide.createIcons({ root: tbody });
  }

  async function loadCategories() {
    try {
      const data = await DLMS.api('/api/books/categories');
      const sel = document.getElementById('book-category-filter');
      const current = sel.value;
      sel.innerHTML = `<option value="all">All Categories</option>` + data.categories.map((c) => `<option value="${DLMS.escapeHtml(c)}">${DLMS.escapeHtml(c)}</option>`).join('');
      sel.value = current || 'all';
    } catch {}
  }

  async function loadBooks() {
    const search = document.getElementById('book-search').value.trim();
    const category = document.getElementById('book-category-filter').value;
    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (category && category !== 'all') params.set('category', category);

    try {
      const data = await DLMS.api(`/api/books?${params.toString()}`);
      allBooks = data.books;
      renderBooks();
    } catch (err) {
      DLMS.toast(`Failed to load books: ${err.message}`, 'error');
    }
  }

  function openAddBookModal() {
    document.getElementById('book-mode').value = 'create';
    document.getElementById('book-modal-title').textContent = 'Add Book to HQ Catalog';
    document.getElementById('book-form').reset();
    document.getElementById('f-isbn').disabled = false;
    document.getElementById('f-year').value = 2024;
    showModal('book-modal');
  }

  function openEditModal(isbn) {
    const book = allBooks.find((b) => b.isbn === isbn);
    if (!book) return;
    document.getElementById('book-mode').value = 'edit';
    document.getElementById('book-modal-title').textContent = `Edit Book (${isbn})`;
    document.getElementById('f-isbn').value = book.isbn;
    document.getElementById('f-isbn').disabled = true;
    document.getElementById('f-title').value = book.title;
    document.getElementById('f-author').value = book.author;
    document.getElementById('f-category').value = book.category;
    document.getElementById('f-publisher').value = book.publisher;
    document.getElementById('f-year').value = book.publish_year;
    showModal('book-modal');
  }

  function openCopyModal(preselectIsbn = '') {
    const sel = document.getElementById('c-isbn');
    sel.innerHTML = allBooks.map((b) => `<option value="${DLMS.escapeHtml(b.isbn)}">${DLMS.escapeHtml(b.title)} (${DLMS.escapeHtml(b.isbn)})</option>`).join('');
    if (preselectIsbn) sel.value = preselectIsbn;
    document.getElementById('c-shelf').value = `SH-${Math.floor(10 + Math.random() * 89)}`;
    showModal('copy-modal');
  }

  async function deleteBook(isbn, title) {
    if (!confirm(`Delete "${title}" (${isbn}) from HQ catalog? This will propagate via logical replication.`)) return;
    try {
      await DLMS.api(`/api/books/${encodeURIComponent(isbn)}`, { method: 'DELETE' });
      DLMS.toast(`Deleted "${title}" from HQ (replicated to all branches).`, 'success');
      loadBooks();
      loadCategories();
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function runCrossBranchSearch(isbn = null) {
    const q = document.getElementById('xb-query').value.trim();
    const fromBranch = document.getElementById('xb-node').value;
    const params = new URLSearchParams({ from_branch_id: fromBranch });
    if (isbn) params.set('isbn', isbn);
    else if (q) params.set('q', q);

    const resultsEl = document.getElementById('xb-results');
    const metaEl = document.getElementById('xb-meta');
    resultsEl.innerHTML = `<div class="py-6 text-center text-slate-400">Executing distributed FDW query across branches...</div>`;

    try {
      const data = await DLMS.api(`/api/books/search-across-branches?${params.toString()}`);
      metaEl.classList.remove('hidden');
      metaEl.innerHTML = `
        <span>Executed on: ${DLMS.nodeBadge(data.executed_on_node)}</span>
        <span>Nodes queried: ${data.nodes_touched.map((n) => DLMS.nodeBadge(n)).join(' ')}</span>
        <span class="ml-auto font-mono font-semibold text-indigo-600 dark:text-indigo-400">${data.execution_ms} ms</span>
      `;
      if (!data.results.length) {
        resultsEl.innerHTML = `<div class="py-6 text-center text-slate-400">No copies found across any branch for this search.</div>`;
        return;
      }
      resultsEl.innerHTML = data.results
        .map(
          (r) => `
          <div class="rounded-xl border border-slate-200 dark:border-slate-800 p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div class="font-semibold text-slate-900 dark:text-white">${DLMS.escapeHtml(r.title)}</div>
              <div class="text-xs text-slate-500">${DLMS.escapeHtml(r.author)} &bull; <span class="font-mono">${DLMS.escapeHtml(r.isbn)}</span></div>
              <div class="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
                ${DLMS.nodeBadge(r.source_node)}
                <span class="font-medium text-slate-700 dark:text-slate-300">${DLMS.escapeHtml(r.branch_name)}</span>
                ${r.available_shelves && r.available_shelves.length ? `<span class="font-mono text-[11px] text-slate-400">Shelves: ${r.available_shelves.map(DLMS.escapeHtml).join(', ')}</span>` : ''}
              </div>
            </div>
            <div class="text-right">
              ${DLMS.statusBadge(r.available_copies > 0 ? 'available' : 'borrowed')}
              <div class="text-xs font-mono text-slate-500 mt-1">${r.available_copies} / ${r.total_copies} available</div>
            </div>
          </div>
        `
        )
        .join('');
    } catch (err) {
      resultsEl.innerHTML = `<div class="text-rose-500 text-xs">${DLMS.escapeHtml(err.message)}</div>`;
    }
  }

  function findAcrossBranches(isbn) {
    document.getElementById('xb-query').value = isbn;
    showModal('xbranch-modal');
    runCrossBranchSearch(isbn);
  }

  function showModal(id) {
    const el = document.getElementById(id);
    el.classList.remove('hidden');
    el.classList.add('flex');
    if (window.lucide) lucide.createIcons({ root: el });
  }

  function hideModal(id) {
    const el = document.getElementById(id);
    el.classList.add('hidden');
    el.classList.remove('flex');
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadCategories();
    loadBooks();

    let debounce;
    document.getElementById('book-search').addEventListener('input', () => {
      clearTimeout(debounce);
      debounce = setTimeout(loadBooks, 200);
    });
    document.getElementById('book-category-filter').addEventListener('change', loadBooks);

    document.querySelectorAll('th.sortable').forEach((th) => {
      th.addEventListener('click', () => {
        const key = th.dataset.sort;
        if (sortKey === key) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
        else { sortKey = key; sortDir = 'asc'; }
        renderBooks();
      });
    });

    document.getElementById('open-add-book-btn').addEventListener('click', openAddBookModal);
    document.getElementById('open-add-copy-btn').addEventListener('click', () => openCopyModal());
    document.getElementById('open-xbranch-btn').addEventListener('click', () => {
      showModal('xbranch-modal');
      runCrossBranchSearch();
    });

    document.getElementById('book-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const mode = document.getElementById('book-mode').value;
      const isbn = document.getElementById('f-isbn').value.trim();
      const payload = {
        isbn,
        title: document.getElementById('f-title').value.trim(),
        author: document.getElementById('f-author').value.trim(),
        category: document.getElementById('f-category').value.trim(),
        publisher: document.getElementById('f-publisher').value.trim(),
        publish_year: Number(document.getElementById('f-year').value),
      };
      try {
        if (mode === 'create') {
          await DLMS.api('/api/books', { method: 'POST', body: payload });
          DLMS.toast(`Book added on HQ and replicating to KHI, LHR, ISB!`, 'success');
        } else {
          await DLMS.api(`/api/books/${encodeURIComponent(isbn)}`, { method: 'PUT', body: payload });
          DLMS.toast(`Updated "${payload.title}" on HQ (replicating to branches).`, 'success');
        }
        hideModal('book-modal');
        loadBooks();
        loadCategories();
      } catch (err) {
        DLMS.toast(err.message, 'error');
      }
    });

    document.getElementById('copy-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        isbn: document.getElementById('c-isbn').value,
        branch_id: Number(document.getElementById('c-branch').value),
        shelf_location: document.getElementById('c-shelf').value.trim(),
      };
      try {
        const res = await DLMS.api('/api/copies', { method: 'POST', body: payload });
        DLMS.toast(`Copy #${res.copy_id} inserted on ${res.stored_on_node}!`, 'success');
        hideModal('copy-modal');
        loadBooks();
      } catch (err) {
        DLMS.toast(err.message, 'error');
      }
    });

    document.getElementById('xbranch-form').addEventListener('submit', (e) => {
      e.preventDefault();
      runCrossBranchSearch();
    });
  });

  return {
    openEditModal,
    openCopyModal,
    deleteBook,
    findAcrossBranches,
    closeBookModal: () => hideModal('book-modal'),
    closeCopyModal: () => hideModal('copy-modal'),
    closeXBranchModal: () => hideModal('xbranch-modal'),
  };
})();
