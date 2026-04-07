# 🛵 Food Delivery SOA

Hệ thống đặt đồ ăn theo kiến trúc **Service-Oriented Architecture (SOA)**, gồm nhiều service độc lập giao tiếp qua HTTP và được gom về một cổng orchestration duy nhất là `integration-service`.

## Kiến trúc tổng quan

```
Browser
  └── Nginx frontend (:3000)
        ├── /                -> frontend tĩnh
        ├── /api/*           -> integration-service (:8000)
        └── /webhooks/*      -> integration-service (:8000)

Integration Service (:8000)
  ├── Auth + JWT + Redis cache/blacklist
  ├── Orchestrate order/payment/delivery/review
  ├── Goong Maps integration
  ├── SePay webhook
  └── Aggregate health check

Business Services
  ├── user-service (:8001)
  ├── restaurant-service (:8002)
  ├── order-service (:8003)
  ├── delivery-service (:8004)
  ├── payment-service (:8005)
  ├── review-service (:8006)
  └── notification-service (:8007)

Infrastructure
  └── Redis (:6379)
```

## Chạy nhanh

```bash
git clone <repo>
cd food-delivery-soa
make demo
```

Mở ứng dụng tại `http://localhost:3000`.

## Lệnh thường dùng

```bash
make help
make up
make down
make demo
make seed-all
make test
make logs
make logs SVC=integration-service
make restart SVC=user-service
make pay ORDER_ID=5
make ps
make clean
```

## API docs

| Service | URL |
|---|---|
| Integration | http://localhost:8000/docs |
| User | http://localhost:8001/docs |
| Restaurant | http://localhost:8002/docs |
| Order | http://localhost:8003/docs |
| Delivery | http://localhost:8004/docs |
| Payment | http://localhost:8005/docs |
| Review | http://localhost:8006/docs |
| Notification | http://localhost:8007/docs |

Health check tổng hợp: `http://localhost:8000/health`

## Tính năng chính

- Đăng nhập theo vai trò `customer`, `shipper`, `admin`.
- Đăng ký công khai cho `customer` và `shipper`.
- Tạo admin mới từ dashboard quản trị.
- Đặt món, tạo đơn, theo dõi thanh toán, giao hàng và đánh giá.
- Dashboard admin có analytics, live feed, quản lý user/shipper/restaurant.
- Realtime tracking qua Firebase/SSE fallback.

## Cấu trúc project

```
food-delivery-soa/
├── docker-compose.yml
├── nginx.conf
├── Makefile
├── .env.example
├── README.md
├── CHAY_DOCKER.md
├── e2e_test.py
│
├── frontend/
│   ├── index.html                  # Đăng nhập / đăng ký
│   ├── assets/
│   │   ├── css/main.css            # CSS dùng chung
│   │   └── js/
│   │       ├── api.js              # API client + auth helpers
│   │       ├── firebase-rt.js      # Firebase realtime helpers
│   │       └── notif-bell.js       # Chuông thông báo
│   ├── customer/
│   │   ├── home.html               # Trang chủ khách hàng
│   │   ├── order.html              # Chi tiết nhà hàng / đặt món
│   │   ├── orders.html             # Danh sách đơn hàng
│   │   └── tracking.html           # Theo dõi giao hàng
│   ├── admin/
│   │   ├── dashboard.html          # Dashboard + quản trị user/admin/shipper
│   │   └── restaurants.html        # CRUD nhà hàng / menu
│   └── shipper/
│       └── orders.html             # Danh sách đơn được giao
│
├── integration-service/
│   ├── main.py                     # Entry point + health aggregator
│   ├── middleware/
│   │   ├── auth.py                 # JWT, role guards, blacklist
│   │   ├── service_client.py       # HTTP client nội bộ giữa services
│   │   └── __init__.py
│   ├── routes/
│   │   ├── analytics.py            # Thống kê cho admin
│   │   ├── auth.py                 # Login / register / logout / me
│   │   ├── delivery.py             # Gán shipper, tracking, directions
│   │   ├── notifications.py        # API notification tổng hợp
│   │   ├── orders.py               # Orchestrate tạo đơn / đổi trạng thái
│   │   ├── payments.py             # Thanh toán / bank info
│   │   ├── restaurants.py          # API nhà hàng qua gateway
│   │   ├── reviews.py              # API đánh giá
│   │   ├── sse.py                  # Realtime feed
│   │   ├── users.py                # Hồ sơ user + tạo admin từ dashboard
│   │   ├── webhooks.py             # Webhook SePay
│   │   └── __init__.py
│   └── third_party/
│       ├── firebase.py
│       ├── goong.py
│       ├── openweather.py
│       ├── sepay.py
│       └── __init__.py
│
├── user-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── restaurant-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── order-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── delivery-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── payment-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
├── review-service/
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
└── notification-service/
    ├── main.py                     # Lưu và đọc thông báo nội bộ
    ├── Dockerfile
    └── requirements.txt
```

