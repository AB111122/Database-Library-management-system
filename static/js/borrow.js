/* Borrow / Return page controller */
window.BorrowPage = (() => {
  let members = [];
  let availableCopies = [];
  let currentFilter = 'active';
  const branchNames = { 1: 'Karachi (khi_db)', 2: 'Lahore (lhr_db)', 3: 'Islamabad (isb_db)' };

  function updateModePreview() {
    const mId = Number(document.getElementById('b-member').value);
    const cId = Number(document.getElementById('b-copy').value);
    const m = members.find((x) => x.member_id === mId);
    const c = availableCopies.find((x) => x.copy_id === cId);
    const pill = document.getElementById('tx-mode-preview');
    const explain = document.getElementById('tx-routing-explain');

    if (!m || !c) {
      pill.textContent = 'Select member & copy';
      return;
    }

    if (m.home_branch_id === c.branch_id) {
      pill.className = 'px-3 py-2 rounded-xl border text-xs font-bold text-center bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800';
      pill.textContent = 'LOCAL ACID TX';
      explain.innerHTML = `<strong>Local Transaction:</strong> Member <span class="font-semibold">${DLMS.escapeHtml(m.full_name)}</span> and Copy <span class="font-mono">#${c.copy_id}</span> both reside on ${DLMS.nodeBadge(c.source_node)}. Executes with <code class="font-mono">SELECT ... FOR UPDATE</code> in a single local transaction.`;
    } else {
      pill.className = 'px-3 py-2 rounded-xl border text-xs font-bold text-center bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-950/50 dark:text-indigo-300 dark:border-indigo-800';
      pill.textContent = 'CROSS-BRANCH 2PC';
      explain.innerHTML = `<strong>Two-Phase Commit (2PC):</strong> Member from ${DLMS.nodeBadge(m.core_node)} borrowing copy owned by ${DLMS.nodeBadge(c.source_node)}. Coordinator locks &amp; prepares borrowing on <code class="font-mono">${c.source_node}</code>, prepares member audit on <code class="font-mono">${m.core_node}</code>, then executes <code class="font-mono">COMMIT PREPARED</code> on both.`;
    }
  }

  async function loadDropdowns() {
    const [mData, cData, simData] = await Promise.all([
      DLMS.api('/api/members'),
      DLMS.api('/api/copies?status=available'),
      DLMS.api('/api/dba/simulate-failure'),
    ]);

    members = mData.members.filter((m) => m.membership_status === 'active');
    availableCopies = cData.copies;

    document.getElementById('sim-fail-banner').classList.toggle('hidden', !simData.simulate_failure);

    const mSel = document.getElementById('b-member');
    mSel.innerHTML = [1, 2, 3]
      .map((bid) => {
        const grp = members.filter((m) => m.home_branch_id === bid);
        return `<optgroup label="${branchNames[bid]}">${grp
          .map((m) => `<option value="${m.member_id}">#${m.member_id} — ${DLMS.escapeHtml(m.full_name)} (${DLMS.escapeHtml(m.branch_city)})</option>`)
          .join('')}</optgroup>`;
      })
      .join('');

    const cSel = document.getElementById('b-copy');
    cSel.innerHTML = [1, 2, 3]
      .map((bid) => {
        const grp = availableCopies.filter((c) => c.branch_id === bid);
        return `<optgroup label="${branchNames[bid]} (${grp.length} available)">${grp
          .map((c) => `<option value="${c.copy_id}">#${c.copy_id} — ${DLMS.escapeHtml(c.title)} [${DLMS.escapeHtml(c.shelf_location)}]</option>`)
          .join('')}</optgroup>`;
      })
      .join('');

    // Default to a cross-branch selection for immediate visibility if possible
    const lhrCopy = availableCopies.find((c) => c.branch_id === 2);
    if (lhrCopy) cSel.value = String(lhrCopy.copy_id);

    updateModePreview();
  }

  async function loadBorrowings() {
    const params = new URLSearchParams();
    if (currentFilter === 'active') params.set('status', 'active');
    else if (currentFilter === 'overdue') params.set('status', 'overdue');
    else if (currentFilter === 'returned') params.set('status', 'returned');
    else if (currentFilter === 'cross') params.set('cross_branch', 'true');

    const tbody = document.getElementById('borrowings-tbody');
    try {
      const data = await DLMS.api(`/api/borrowings?${params.toString()}`);
      if (!data.borrowings.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="py-10 text-center text-slate-400">No borrowing records match this filter.</td></tr>`;
        return;
      }

      tbody.innerHTML = data.borrowings
        .map(
          (b) => `
          <tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
            <td class="py-3 px-4 whitespace-nowrap">
              <div class="font-mono text-xs font-bold">#${b.borrow_id}</div>
              <div class="mt-0.5">${DLMS.nodeBadge(b.source_node)}</div>
            </td>
            <td class="py-3 px-4">
              <div class="font-semibold text-slate-900 dark:text-white">${DLMS.escapeHtml(b.title)}</div>
              <div class="text-xs font-mono text-slate-400">Copy #${b.copy_id} &bull; ${DLMS.escapeHtml(b.isbn)}</div>
            </td>
            <td class="py-3 px-4">
              <div class="font-medium">${DLMS.escapeHtml(b.member_name)}</div>
              <div class="text-xs font-mono text-slate-400">ID #${b.member_id}</div>
            </td>
            <td class="py-3 px-4 text-xs">
              ${
                b.is_cross_branch
                  ? `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 font-semibold">2PC Cross-Branch</span>
                     <div class="text-[11px] text-slate-500 mt-1">${DLMS.escapeHtml(b.member_branch_name.split(' ')[0])} &rarr; ${DLMS.escapeHtml(b.copy_branch_name.split(' ')[0])}</div>`
                  : `<span class="inline-flex items-center px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300 font-medium">Local (${DLMS.escapeHtml(b.copy_branch_name.split(' ')[0])})</span>`
              }
            </td>
            <td class="py-3 px-4 text-xs font-mono whitespace-nowrap">
              <div>Out: ${DLMS.escapeHtml(b.borrow_date)}</div>
              <div class="${b.effective_status === 'overdue' ? 'text-rose-600 dark:text-rose-400 font-bold' : 'text-slate-500'}">Due: ${DLMS.escapeHtml(b.due_date)}</div>
              ${b.return_date ? `<div class="text-emerald-600 dark:text-emerald-400">Ret: ${DLMS.escapeHtml(b.return_date)}</div>` : ''}
            </td>
            <td class="py-3 px-4 whitespace-nowrap">
              ${DLMS.statusBadge(b.effective_status)}
              ${b.calculated_fine_rs > 0 ? `<div class="text-xs font-mono font-bold text-rose-600 dark:text-rose-400 mt-1">Rs ${b.calculated_fine_rs} (${b.days_overdue}d)</div>` : ''}
            </td>
            <td class="py-3 px-4 text-right whitespace-nowrap">
              ${
                !b.return_date
                  ? `<div class="inline-flex gap-1.5">
                       <button onclick="BorrowPage.renewLoan(${b.borrow_id})" class="px-2.5 py-1 text-xs font-semibold rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800">Renew +7d</button>
                       <button onclick="BorrowPage.returnLoan(${b.borrow_id})" class="px-2.5 py-1 text-xs font-semibold rounded-lg bg-emerald-600 text-white hover:bg-emerald-700">Return</button>
                     </div>`
                  : `<span class="text-xs text-slate-400">Completed</span>`
              }
            </td>
          </tr>
        `
        )
        .join('');
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  async function returnLoan(borrowId) {
    const logEl = document.getElementById('borrow-tx-log');
    try {
      const res = await DLMS.api('/api/return', { method: 'POST', body: { borrow_id: borrowId } });
      DLMS.renderTransactionSteps(logEl, res);
      const fine = res.borrowing.fine_amount;
      DLMS.toast(
        `Returned loan #${borrowId} via ${res.mode.toUpperCase()}${fine > 0 ? ` (Fine: Rs ${fine})` : ' (No fine)'}.`,
        'success'
      );
      await Promise.all([loadDropdowns(), loadBorrowings()]);
    } catch (err) {
      if (err.data && err.data.steps) {
        DLMS.renderTransactionSteps(logEl, err.data);
      }
      DLMS.toast(err.message, 'error', 6000);
    }
  }

  async function renewLoan(borrowId) {
    try {
      const res = await DLMS.api('/api/renew', { method: 'POST', body: { borrow_id: borrowId, extra_days: 7 } });
      DLMS.toast(`Renewed loan #${borrowId} on ${res.node} — new due date: ${res.borrowing.due_date}`, 'success');
      loadBorrowings();
    } catch (err) {
      DLMS.toast(err.message, 'error');
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    loadDropdowns();
    loadBorrowings();

    document.getElementById('b-member').addEventListener('change', updateModePreview);
    document.getElementById('b-copy').addEventListener('change', updateModePreview);

    document.querySelectorAll('.loan-filter-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        currentFilter = btn.dataset.filter;
        document.querySelectorAll('.loan-filter-btn').forEach((b) => {
          const active = b.dataset.filter === currentFilter;
          b.className = `loan-filter-btn px-3 py-1.5 rounded-lg ${active ? 'bg-indigo-600 text-white' : 'text-slate-600 dark:text-slate-300'}`;
        });
        loadBorrowings();
      });
    });

    document.getElementById('borrow-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = document.getElementById('borrow-submit-btn');
      const logEl = document.getElementById('borrow-tx-log');
      btn.disabled = true;
      btn.classList.add('opacity-60');
      try {
        const res = await DLMS.api('/api/borrow', {
          method: 'POST',
          body: {
            member_id: Number(document.getElementById('b-member').value),
            copy_id: Number(document.getElementById('b-copy').value),
            loan_days: Number(document.getElementById('b-days').value),
          },
        });
        DLMS.renderTransactionSteps(logEl, res);
        DLMS.toast(
          `Borrow #${res.borrowing.borrow_id} succeeded via ${res.mode === '2pc' ? 'Two-Phase Commit (2PC)' : 'Local ACID Transaction'}!`,
          'success'
        );
        await Promise.all([loadDropdowns(), loadBorrowings()]);
      } catch (err) {
        if (err.data && err.data.steps) {
          DLMS.renderTransactionSteps(logEl, err.data);
          DLMS.toast(err.data.error || err.message, 'warning', 6500);
        } else {
          DLMS.toast(err.message, 'error', 5500);
        }
      } finally {
        btn.disabled = false;
        btn.classList.remove('opacity-60');
      }
    });
  });

  return { returnLoan, renewLoan };
})();
