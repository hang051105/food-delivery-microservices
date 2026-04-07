/**
 * notif-bell.js — Notification Bell Component
 * Dùng chung cho Customer, Admin, Shipper.
 *
 * Cách dùng:
 *   1. <script src="/assets/js/notif-bell.js"></script> sau api.js
 *   2. Gọi NotifBell.mount('#notif-slot') sau khi DOM ready
 *   3. NotifBell sẽ tự poll unread count mỗi 30s và render panel
 */

const NotifBell = (() => {
  let panelOpen   = false;
  let pollTimer   = null;
  let mountPoint  = null;

  // ── Render HTML ──────────────────────────────────────────────────
  function html() {
    return `
      <div class="notif-wrap" id="nb-wrap">
        <button class="notif-btn" onclick="NotifBell.toggle()" title="Thông báo">🔔</button>
        <span class="notif-badge hidden" id="nb-badge">0</span>
        <div class="notif-panel hidden" id="nb-panel">
          <div class="notif-head">
            <strong>🔔 Thông báo</strong>
            <button class="notif-clear" onclick="NotifBell.clearAll()">Đánh dấu tất cả đã đọc</button>
          </div>
          <div class="notif-list" id="nb-list">
            <div class="notif-empty">Đang tải...</div>
          </div>
        </div>
      </div>
    `;
  }

  // ── Mount ────────────────────────────────────────────────────────
  function mount(selector) {
    mountPoint = document.querySelector(selector);
    if (!mountPoint) return;
    mountPoint.innerHTML = html();

    // Close khi click ra ngoài
    document.addEventListener('click', e => {
      if (!document.getElementById('nb-wrap')?.contains(e.target)) {
        closePanel();
      }
    });

    refreshCount();
    pollTimer = setInterval(refreshCount, 30000);
  }

  // ── Toggle panel ─────────────────────────────────────────────────
  function toggle() {
    panelOpen = !panelOpen;
    document.getElementById('nb-panel').classList.toggle('hidden', !panelOpen);
    if (panelOpen) loadNotifications();
  }

  function closePanel() {
    panelOpen = false;
    document.getElementById('nb-panel')?.classList.add('hidden');
  }

  // ── Load & render ─────────────────────────────────────────────────
  async function refreshCount() {
    if (!Api.getToken()) return;
    try {
      const data  = await Api.getUnreadCount();
      const count = data.count || 0;
      const badge = document.getElementById('nb-badge');
      if (!badge) return;
      badge.textContent = count > 99 ? '99+' : count;
      badge.classList.toggle('hidden', count === 0);
    } catch(e) { /* silent */ }
  }

  async function loadNotifications() {
    const list = document.getElementById('nb-list');
    if (!list) return;
    list.innerHTML = '<div class="notif-empty">Đang tải...</div>';
    try {
      const notifs = await Api.getMyNotifications();
      if (!notifs.length) {
        list.innerHTML = '<div class="notif-empty">Chưa có thông báo nào</div>';
        return;
      }
      list.innerHTML = notifs.slice(0, 20).map(n => `
        <div class="notif-item ${n.is_read ? '' : 'unread'}" onclick="NotifBell._read(${n.id}, this)">
          <div class="notif-title">${escapeHtml(n.title)}</div>
          ${n.body ? `<div class="notif-body">${escapeHtml(n.body)}</div>` : ''}
          <div class="notif-time">${fmt.date(n.created_at)}</div>
        </div>
      `).join('');
    } catch(e) {
      list.innerHTML = `<div class="notif-empty" style="color:var(--danger)">Lỗi: ${e.message}</div>`;
    }
  }

  async function _read(id, el) {
    el.classList.remove('unread');
    try {
      await Api.markRead(id);
      await refreshCount();
    } catch(e) { /* silent */ }
  }

  async function clearAll() {
    try {
      await Api.markAllRead();
      document.querySelectorAll('.notif-item.unread').forEach(el => el.classList.remove('unread'));
      const badge = document.getElementById('nb-badge');
      if (badge) { badge.textContent = '0'; badge.classList.add('hidden'); }
    } catch(e) { toast('Lỗi: ' + e.message, 'error'); }
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function destroy() {
    if (pollTimer) clearInterval(pollTimer);
  }

  return { mount, toggle, clearAll, _read, refreshCount, destroy };
})();
