/**
 * firebase-rt.js — Firebase Realtime Database client
 *
 * Cách hoạt động:
 *   - Dùng Firebase JS SDK (CDN) để listen path trong Realtime DB
 *   - Khi backend write vào DB → tất cả browser đang listen nhận tức thì (<100ms)
 *   - Không cần poll, không cần SSE, không cần WebSocket thủ công
 *
 * Cấu hình:
 *   1. Vào Firebase Console → Project Settings → General
 *   2. Copy firebaseConfig object
 *   3. Paste vào integration-service .env:
 *      FIREBASE_CONFIG={"apiKey":"...","databaseURL":"...","projectId":"..."}
 *   4. Frontend lấy config từ /api/config/firebase
 *
 * Database Rules (Firebase Console → Realtime Database → Rules):
 *   {
 *     "rules": {
 *       "locations":    { ".read": true,  ".write": true  },
 *       "orders":       { ".read": true,  ".write": true  },
 *       "notifications":{ ".read": true,  ".write": true  }
 *     }
 *   }
 */

const FirebaseRT = (() => {
  let db          = null;
  let initialized = false;
  let listeners   = {};   // { key: unsubscribe_fn }

  // ── Init ─────────────────────────────────────────────────────────
  async function init() {
    if (initialized) return true;

    // Lấy config từ integration-service (không hardcode key vào HTML)
    let config = null;
    try {
      const res = await fetch('/api/config/firebase');
      if (!res.ok) throw new Error('no config');
      config = await res.json();
      if (!config.databaseURL) throw new Error('no databaseURL');
    } catch(e) {
      console.warn('[FirebaseRT] Config not available:', e.message, '— realtime disabled');
      return false;
    }

    // Load Firebase SDK (compat version — simpler API)
    try {
      await _loadScript('https://www.gstatic.com/firebasejs/9.22.0/firebase-app-compat.js');
      await _loadScript('https://www.gstatic.com/firebasejs/9.22.0/firebase-database-compat.js');

      if (!firebase.apps.length) {
        firebase.initializeApp(config);
      }
      db          = firebase.database();
      initialized = true;
      console.log('[FirebaseRT] ✅ Connected to:', config.databaseURL);
      return true;
    } catch(e) {
      console.warn('[FirebaseRT] SDK load failed:', e.message);
      return false;
    }
  }

  // ── Listen helpers ────────────────────────────────────────────────

  /**
   * Listen vị trí shipper theo shipper_id.
   * callback(data: {lat, lng, order_id, speed_kmh, updated_at})
   */
  async function onShipperLocation(shipperId, callback) {
    if (!await init()) return null;
    const ref = db.ref(`/locations/${shipperId}`);
    const handler = snap => {
      const data = snap.val();
      if (data) callback(data);
    };
    ref.on('value', handler);
    const key = `loc_${shipperId}`;
    listeners[key] = () => ref.off('value', handler);
    return key;
  }

  /**
   * Listen trạng thái order.
   * callback(data: {status, shipper_id, updated_at})
   */
  async function onOrderStatus(orderId, callback) {
    if (!await init()) return null;
    const ref = db.ref(`/orders/${orderId}`);
    const handler = snap => {
      const data = snap.val();
      if (data) callback(data);
    };
    ref.on('value', handler);
    const key = `order_${orderId}`;
    listeners[key] = () => ref.off('value', handler);
    return key;
  }

  /**
   * Listen notification realtime cho user.
   * Mỗi khi có notification mới → callback được gọi.
   * callback(notif: {type, title, body, ts, read})
   */
  async function onNewNotification(userId, callback) {
    if (!await init()) return null;
    const ref = db.ref(`/notifications/${userId}`);
    // Chỉ listen các node MỚI (limitToLast + child_added)
    const query = ref.limitToLast(1);
    const handler = snap => {
      const data = snap.val();
      if (data && !data.read) callback({ id: snap.key, ...data });
    };
    query.on('child_added', handler);
    const key = `notif_${userId}`;
    listeners[key] = () => query.off('child_added', handler);
    return key;
  }

  /**
   * Listen đơn hàng mới (dành cho admin/shipper).
   * Listen /orders — khi có child_added = đơn mới được tạo
   * callback(order: {status, shipper_id, ...})
   */
  async function onNewOrder(callback) {
    if (!await init()) return null;
    const ref     = db.ref('/orders');
    const query   = ref.limitToLast(1);
    const handler = snap => {
      const data = snap.val();
      if (data) callback({ id: snap.key, ...data });
    };
    query.on('child_added', handler);
    const key = 'new_orders';
    listeners[key] = () => query.off('child_added', handler);
    return key;
  }

  /**
   * Listen tất cả orders (admin dashboard — hiện live count).
   */
  async function onOrdersChange(callback) {
    if (!await init()) return null;
    const ref     = db.ref('/orders');
    const handler = snap => callback(snap.val() || {});
    ref.on('value', handler);
    const key = 'orders_all';
    listeners[key] = () => ref.off('value', handler);
    return key;
  }

  // ── Write helpers (dùng từ frontend nếu cần) ─────────────────────

  /**
   * Shipper write vị trí trực tiếp vào Firebase.
   * Song song với gọi API (để map cập nhật siêu nhanh).
   */
  async function writeLocation(shipperId, lat, lng, orderId = null, speedKmh = 0) {
    if (!await init()) return false;
    try {
      await db.ref(`/locations/${shipperId}`).set({
        lat, lng, order_id: orderId, speed_kmh: speedKmh,
        updated_at: Date.now(), shipper_id: shipperId,
      });
      return true;
    } catch(e) {
      console.warn('[FirebaseRT] writeLocation error:', e);
      return false;
    }
  }

  // ── Cleanup ───────────────────────────────────────────────────────
  function off(key) {
    if (listeners[key]) {
      listeners[key]();
      delete listeners[key];
    }
  }

  function offAll() {
    Object.keys(listeners).forEach(off);
  }

  function isReady() { return initialized && db !== null; }

  // ── Private ───────────────────────────────────────────────────────
  function _loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`script[src="${src}"]`)) return resolve();
      const s  = document.createElement('script');
      s.src    = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error(`Failed to load ${src}`));
      document.head.appendChild(s);
    });
  }

  return {
    init,
    onShipperLocation,
    onOrderStatus,
    onNewNotification,
    onNewOrder,
    onOrdersChange,
    writeLocation,
    off,
    offAll,
    isReady,
  };
})();
