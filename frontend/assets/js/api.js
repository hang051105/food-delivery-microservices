/**
 * api.js — Shared API client cho toàn bộ frontend.
 * Tất cả request đều đi qua integration-service (:8000).
 */
const API_BASE = ''

const ROOT_PATHS_REQUIRING_SLASH = new Set([
  '/api/restaurants',
  '/api/orders',
  '/api/payments',
  '/api/users',
  '/api/reviews',
  '/api/delivery/assign',
]);

function ensureTrailingSlash(path) {
  const [base, query] = path.split('?');
  const normalized = ROOT_PATHS_REQUIRING_SLASH.has(base) ? `${base}/` : base;
  return query ? `${normalized}?${query}` : normalized;
}

const Api = {
  getToken: () => localStorage.getItem('fd_token'),
  getUser:  () => JSON.parse(localStorage.getItem('fd_user') || 'null'),

  setAuth(token, user) {
    localStorage.setItem('fd_token', token);
    localStorage.setItem('fd_user', JSON.stringify(user));
  },

  clearAuth() {
    localStorage.removeItem('fd_token');
    localStorage.removeItem('fd_user');
  },

  async request(method, path, body = null, auth = true) {
    const headers = { 'Content-Type': 'application/json' };
    if (auth) {
      const token = this.getToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
    }
    const opts = { method, headers };
    if (body) opts.body = JSON.stringify(body);

    const finalPath = ensureTrailingSlash(path);
    const res = await fetch(`${API_BASE}${finalPath}`, opts);
    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      const msg = data.detail || `HTTP ${res.status}`;
      throw new Error(msg);
    }
    return data;
  },

  get:    (path, auth)       => Api.request('GET',    path, null, auth),
  post:   (path, body, auth) => Api.request('POST',   path, body, auth),
  put:    (path, body)       => Api.request('PUT',    path, body),
  delete: (path)             => Api.request('DELETE', path),

  login:    (email, password) => Api.post('/api/auth/login',    { email, password }, false),
  register: (data)            => Api.post('/api/auth/register', data,                false),
  logout:   ()                => Api.post('/api/auth/logout',   {}),
  getMe:    ()                => Api.get('/api/auth/me'),

  getRestaurants: (lat, lng) => Api.get(`/api/restaurants${lat ? `?lat=${lat}&lng=${lng}` : ''}`, false),
  getRestaurant:  (id)       => Api.get(`/api/restaurants/${id}`, false),
  getMenu:        (id)       => Api.get(`/api/restaurants/${id}/menu`, false),

  createOrder:         (data)        => Api.post('/api/orders', data),
  getOrders:           ()            => Api.get('/api/orders'),
  getMyAssignedOrders: ()            => Api.get('/api/orders/my-assigned'),
  getOrder:            (id)          => Api.get(`/api/orders/${id}`),
  updateOrderStatus:   (id, status)  => Api.put(`/api/orders/${id}/status`, { status }),
  addressAutocomplete: (q)           => Api.get(`/api/orders/address/autocomplete?q=${encodeURIComponent(q)}`),

  getPayment:  (orderId) => Api.get(`/api/payments/${orderId}`),
  getBankInfo: (orderId) => Api.get(`/api/payments/bank-info/${orderId}`),

  trackDelivery:    (orderId)            => Api.get(`/api/delivery/${orderId}/track`),
  getDeliveryRoute: (orderId)            => Api.get(`/api/delivery/${orderId}/route`),
  getDeliveryDirections: (orderId)       => Api.get(`/api/delivery/${orderId}/directions`),
  updateLocation:   (lat, lng, orderId)  => Api.put('/api/delivery/location', { lat, lng, order_id: orderId }),
  assignShipper:        (orderId, shipperId) => Api.post('/api/delivery/assign', { order_id: orderId, shipper_id: shipperId }),
  assignNearestShipper: (orderId)            => Api.post('/api/delivery/assign/nearest', { order_id: orderId }),
  getShipperLocations:  ()                   => Api.get('/api/delivery/shippers/locations'),
  getNearestShipperCandidates: (orderId)     => Api.get(`/api/delivery/nearest-candidates/${orderId}`),

  createReview:         (data)         => Api.post('/api/reviews', data),
  updateReview:         (orderId, data) => Api.put(`/api/reviews/order/${orderId}`, data),
  getMyReviewByOrder:   (orderId)       => Api.get(`/api/reviews/order/${orderId}`),
  getRestaurantReviews: (restaurantId) => Api.get(`/api/reviews/restaurant/${restaurantId}`),

  getUsers:    ()  => Api.get('/api/users'),
  createAdmin: (data) => Api.post('/api/users/admins', data),
  getStats:    ()  => Api.get('/api/analytics/summary'),
  getMapsConfig: () => Api.get('/api/config/maps', false),
  getGoongKey: ()  => Api.get('/api/config/maps', false),

  getMyNotifications: ()         => Api.get('/api/notifications/my'),
  getUnreadCount:     ()         => Api.get('/api/notifications/my/unread-count'),
  markRead:           (id)       => Api.put(`/api/notifications/${id}/read`, {}),
  markAllRead:        ()         => Api.put('/api/notifications/my/read-all', {}),

  sseTrackUrl: (orderId) => `${API_BASE}/api/sse/track/${orderId}?token=${Api.getToken()}`,
  sseLiveUrl:  ()        => `${API_BASE}/api/sse/orders/live?token=${Api.getToken()}`,

  testPayment: (orderId) => Api.post(`/webhooks/test-payment/${orderId}`, {}, false),
};

function requireAuth(role = null) {
  const user = Api.getUser();
  if (!user || !Api.getToken()) {
    window.location.href = '/index.html';
    return null;
  }
  if (role && user.role !== role) {
    alert(`Trang này dành cho ${role}. Bạn đang đăng nhập với role: ${user.role}`);
    redirectByRole(user.role);
    return null;
  }
  return user;
}

function redirectByRole(role) {
  const map = {
    customer: '/customer/home.html',
    admin:    '/admin/dashboard.html',
    shipper:  '/shipper/orders.html',
  };
  window.location.href = map[role] || '/index.html';
}

function toast(msg, type = 'info') {
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.classList.add('show'), 10);
  setTimeout(() => { el.classList.remove('show'); setTimeout(() => el.remove(), 300); }, 3500);
}

const fmt = {
  money: (n) => new Intl.NumberFormat('vi-VN').format(n) + 'đ',
  date:  (s) => {
    if (!s) return '—';
    const isoUtc = s.includes('T') ? (s.endsWith('Z') ? s : `${s}Z`) : `${s.replace(' ', 'T')}Z`;
    const d = new Date(isoUtc);
    if (Number.isNaN(d.getTime())) return s;
    return new Intl.DateTimeFormat('vi-VN', {
      timeZone: 'Asia/Ho_Chi_Minh',
      hour12: false,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }).format(d);
  },
  status: (s) => ({
    PENDING:    '⏳ Chờ thanh toán',
    CONFIRMED:  '✅ Đã xác nhận',
    PREPARING:  '👨‍🍳 Đang chuẩn bị',
    READY:      '📦 Sẵn sàng',
    DELIVERING: '🛵 Đang giao',
    DELIVERED:  '🎉 Đã giao',
    CANCELLED:  '❌ Đã hủy',
  }[s] || s),
  paymentMethod: (s) => ({
    bank_transfer: 'Thanh toán ngay',
    cod: 'Thanh toán sau khi nhận hàng',
  }[s] || s),
  paymentStatus: (status, method) => {
    if (method === 'cod' && status === 'UNPAID') return 'Chờ thu tiền khi giao hàng';
    return ({
      PENDING: 'Chờ thanh toán',
      PAID: 'Đã thanh toán',
      UNPAID: 'Chưa thanh toán',
      FAILED: 'Thanh toán lỗi',
      CANCELLED: 'Đã hủy',
    }[status] || status || '—');
  },
  paymentSummary: (method, status) => {
    if (method === 'cod') return '💵 Thanh toán sau khi nhận hàng';
    if (method === 'bank_transfer' && status === 'PAID') return '✅ Đã thanh toán';
    if (method === 'bank_transfer' && status === 'PENDING') return '⏳ Chờ thanh toán';
    return '💳 ' + fmt.paymentMethod(method || 'bank_transfer');
  },
};
