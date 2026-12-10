/* Members page controller */
window.MembersPage = (() => {
  let allMembers = [];
  let selectedBranch = '';
  let sortKey = 'member_id';
  let sortDir = 'asc';

  function renderMembers() {
    const tbody = document.getElementById('members-tbody');
    const sorted = DLMS.sortRows(allMembers, sortKey, sortDir);
    if (!sorted.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="py-10 text-center text-slate-400">No members found.</td></tr>`;
      return;
    }

    tbody.innerHTML = sorted
      .map(
        (m) => `
        <tr class="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 cursor-pointer transition-colors" onclick="MembersPage.inspectMember(${m.member_id})">
          <td class="py-3 px-4 font-mono text-xs font-semibold text-indigo-600 dark:text-indigo-400">#${m.member_id}</td>
          <td class="py-3 px-4 font-semibold text-slate-900 dark:text-white">${DLMS.escapeHtml(m.full_name)}</td>
          <td class="py-3 px-4 text-slate-700 dark:text-slate-300">${DLMS.escapeHtml(m.branch_name)}</td>
          <td class="py-3 px-4 text-xs font-mono text-slate-500 dark:text-slate-400">${DLMS.escapeHtml(m.email)}</td>
          <td class="py-3 px-4">
            <div class="flex items-center gap-1">
              ${DLMS.nodeBadge(m.core_node)}
              <span class="text-slate-400 text-xs">+</span>
              ${DLMS.nodeBadge(m.private_node)}
            </div>
          </td>
          <td class="py-3 px-4">${DLMS.statusBadge(m.membership_status)}</td>
          <td class="py-3 px-4 text-right">
            <button class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-950/50">
              <i data-lucide="eye" class="w-3.5 h-3.5"></i> Details
            </button>
          </td>
        </tr>
      `
      )
      .join('');
    if (window.lucide) lucide.createIcons({ root: tbody });
  }

  async function loadMembers() {
    const search = document.getElementById('member-search').value.trim();
    const params = new URLSearchParams();
    if (selectedBranch) params.set('branch_id', selectedBranch);
    if (search) params.set('search', search);

    try {
      const data = await DLMS.api(`/api/members?${params.toString()}`);
      allMembers = data.members;
      renderMembers();
    } catch (err) {
      DLMS.toast(`Failed to load members: ${err.message}`, 'error');
    }
  }

  async function inspectMember(memberId) {
    const body = document.getElementById('detail-body');
    body.innerHTML = `<div class="py-8 text-center text-slate-400">Reconstructing member #${memberId} from branch + HQ fragments...</div>`;
    showModal('detail-modal');
    try {
      const m = await DLMS.api(`/api/members/${memberId}`);
      document.getElementById('detail-title').textContent = `${m.full_name} (#${m.member_id})`;
      body.innerHTML = `
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="rounded-xl border border-sky-200 dark:border-sky-800/70 bg-sky-50/50 dark:bg-sky-950/30 p-4 space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold uppercase tracking-wider text-sky-700 dark:text-sky-300">Vertical Fragment #1 (Core)</span>
              ${DLMS.nodeBadge(m.core_node)}
            </div>
            <div class="text-xs space-y-1.5 pt-1">
              <div class="flex justify-between"><span class="text-slate-500">member_id:</span><span class="font-mono font-semibold">${m.member_id}</span></div>
              <div class="flex justify-between"><span class="text-slate-500">full_name:</span><span class="font-semibold">${DLMS.escapeHtml(m.full_name)}</span></div>
              <div class="flex justify-between"><span class="text-slate-500">home_branch:</span><span>${DLMS.escapeHtml(m.branch_name)} (ID ${m.home_branch_id})</span></div>
              <div class="flex justify-between"><span class="text-slate-500">status:</span>${DLMS.statusBadge(m.membership_status)}</div>
              <div class="flex justify-between"><span class="text-slate-500">joined_date:</span><span class="font-mono">${DLMS.escapeHtml(m.joined_date)}</span></div>
            </div>
            <div class="pt-2 border-t border-sky-200/60 dark:border-sky-800/50 text-[11px] text-sky-700 dark:text-sky-300 font-mono">
              Source: ${DLMS.escapeHtml(m.core_node)}.member_core
            </div>
          </div>

          <div class="rounded-xl border border-violet-200 dark:border-violet-800/70 bg-violet-50/50 dark:bg-violet-950/30 p-4 space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold uppercase tracking-wider text-violet-700 dark:text-violet-300">Vertical Fragment #2 (Private PII)</span>
              ${DLMS.nodeBadge(m.private_node)}
            </div>
            <div class="text-xs space-y-1.5 pt-1">
              <div class="flex justify-between gap-2"><span class="text-slate-500">email:</span><span class="font-mono truncate">${DLMS.escapeHtml(m.email)}</span></div>
              <div class="flex justify-between gap-2"><span class="text-slate-500">phone:</span><span class="font-mono">${DLMS.escapeHtml(m.phone)}</span></div>
              <div class="flex justify-between gap-2"><span class="text-slate-500">cnic:</span><span class="font-mono">${DLMS.escapeHtml(m.cnic)}</span></div>
              <div class="flex justify-between gap-2"><span class="text-slate-500 shrink-0">address:</span><span class="text-right">${DLMS.escapeHtml(m.address)}</span></div>
            </div>
            <div class="pt-2 border-t border-violet-200/60 dark:border-violet-800/50 text-[11px] text-violet-700 dark:text-violet-300 font-mono">
              Source: hq_db.member_private (FDW join on member_id)
            </div>
          </div>
        </div>

        <!-- Quick Update Form -->
        <form id="member-edit-form" class="rounded-xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
          <div class="text-xs font-bold uppercase tracking-wider text-slate-500">Update Member Across Both Fragments (2PC)</div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <div>
              <label class="block font-semibold mb-1">Full Name (${DLMS.escapeHtml(m.core_node)})</label>
              <input id="e-name" value="${DLMS.escapeHtml(m.full_name)}" class="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800" />
            </div>
            <div>
              <label class="block font-semibold mb-1">Status (${DLMS.escapeHtml(m.core_node)})</label>
              <select id="e-status" class="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800">
                <option value="active" ${m.membership_status === 'active' ? 'selected' : ''}>active</option>
                <option value="suspended" ${m.membership_status === 'suspended' ? 'selected' : ''}>suspended</option>
                <option value="expired" ${m.membership_status === 'expired' ? 'selected' : ''}>expired</option>
              </select>
            </div>
            <div>
              <label class="block font-semibold mb-1">Phone (hq_db)</label>
              <input id="e-phone" value="${DLMS.escapeHtml(m.phone)}" class="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800" />
            </div>
          </div>
          <div class="flex justify-end">
            <button type="submit" class="px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-indigo-600 text-white hover:bg-indigo-700">Save via 2PC</button>
          </div>
        </form>

        <!-- Borrowing History -->
        <div>
          <h4 class="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">Borrowing History (${m.borrowings.length})</h4>
          ${
            m.borrowings.length
              ? `<div class="space-y-2">${m.borrowings
                  .map(
                    (b) => `
                  <div class="rounded-xl border border-slate-200 dark:border-slate-800 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div>
                      <div class="font-semibold text-slate-900 dark:text-white">${DLMS.escapeHtml(b.title)}</div>
                      <div class="text-slate-500">Copy #${b.copy_id} at ${DLMS.escapeHtml(b.copy_branch_name)} ${DLMS.nodeBadge(b.source_node)} ${b.is_cross_branch ? '<span class="ml-1 px-1.5 py-0.5 rounded bg-indigo-100 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300 font-semibold">Cross-Branch</span>' : ''}</div>
                    </div>
                    <div class="text-right">
                      ${DLMS.statusBadge(b.effective_status)}
                      <div class="font-mono text-[11px] text-slate-400 mt-1">Due ${DLMS.escapeHtml(b.due_date)}${b.fine_amount > 0 ? ` &bull; Fine Rs ${b.fine_amount}` : ''}</div>
                    </div>
                  </div>
                `
                  )
                  .join('')}</div>`
              : `<div class="text-xs text-slate-400">No borrowings recorded for this member.</div>`
          }
        </div>
      `;

      document.getElementById('member-edit-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        try {
          await DLMS.api(`/api/members/${memberId}`, {
            method: 'PUT',
            body: {
              full_name: document.getElementById('e-name').value.trim(),
              membership_status: document.getElementById('e-status').value,
              phone: document.getElementById('e-phone').value.trim(),
            },
          });
          DLMS.toast(`Updated member #${memberId} across ${m.core_node} and hq_db via 2PC!`, 'success');
          loadMembers();
          inspectMember(memberId);
        } catch (err) {
          DLMS.toast(err.message, 'error');
        }
      });
    } catch (err) {
      body.innerHTML = `<div class="text-rose-500 text-xs">${DLMS.escapeHtml(err.message)}</div>`;
    }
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
    loadMembers();

    let debounce;
    document.getElementById('member-search').addEventListener('input', () => {
      clearTimeout(debounce);
      debounce = setTimeout(loadMembers, 200);
    });

    document.querySelectorAll('.branch-filter-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedBranch = btn.dataset.branch;
        document.querySelectorAll('.branch-filter-btn').forEach((b) => {
          const active = b.dataset.branch === selectedBranch;
          b.className = `branch-filter-btn px-3 py-1.5 rounded-lg ${active ? 'bg-indigo-600 text-white' : 'text-slate-600 dark:text-slate-300'}`;
        });
        loadMembers();
      });
    });

    document.querySelectorAll('th.sortable').forEach((th) => {
      th.addEventListener('click', () => {
        const key = th.dataset.sort;
        if (sortKey === key) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
        else { sortKey = key; sortDir = 'asc'; }
        renderMembers();
      });
    });

    document.getElementById('open-register-btn').addEventListener('click', () => {
      document.getElementById('register-form').reset();
      document.getElementById('reg-tx-log').innerHTML = '';
      showModal('register-modal');
    });

    document.getElementById('register-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        full_name: document.getElementById('m-name').value.trim(),
        home_branch_id: Number(document.getElementById('m-branch').value),
        email: document.getElementById('m-email').value.trim(),
        phone: document.getElementById('m-phone').value.trim(),
        cnic: document.getElementById('m-cnic').value.trim(),
        address: document.getElementById('m-address').value.trim(),
      };
      try {
        const res = await DLMS.api('/api/members', { method: 'POST', body: payload });
        DLMS.toast(`Registered ${res.member.full_name} (#${res.member.member_id}) via 2PC!`, 'success');
        DLMS.renderTransactionSteps(document.getElementById('reg-tx-log'), {
          success: true,
          mode: '2pc',
          participants: res.transaction.participants,
          gid_copy: res.transaction.gid_branch,
          gid_member: res.transaction.gid_hq,
          steps: res.transaction.steps,
        });
        loadMembers();
      } catch (err) {
        DLMS.toast(err.message, 'error');
      }
    });
  });

  return {
    inspectMember,
    closeRegisterModal: () => hideModal('register-modal'),
    closeDetailModal: () => hideModal('detail-modal'),
  };
})();
