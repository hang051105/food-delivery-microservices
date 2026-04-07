## Yêu cầu
- Docker Desktop (Windows/Mac) hoặc Docker Engine (Linux)
- Kiểm tra: `docker --version` và `docker compose version`

---

## Bước 1 — Chuẩn bị

```bash
# Giải nén project
unzip food-delivery-soa-final.zip
cd food-delivery-soa

# Copy file cấu hình (bắt buộc)
cp .env.example .env
```
## Bước 2 — Khởi động

```bash
# Build và chạy tất cả (lần đầu mất 3-5 phút tải image)
docker compose up -d --build

# Xem tiến trình khởi động
docker compose logs -f

```
```
## Các lệnh Docker thường dùng

### Xem trạng thái
```bash
# Xem tất cả containers
docker compose ps

# Xem log real-time
docker compose logs -f

# Xem log 1 service cụ thể
docker compose logs -f integration-service
docker compose logs -f user-service
docker compose logs -f restaurant-service
```

### Khởi động / Dừng
```bash
# Dừng (giữ data)
docker compose down

# Khởi động lại (không build lại)
docker compose up -d

# Restart 1 service
docker compose restart integration-service

# Rebuild 1 service sau khi sửa code
docker compose up -d --build integration-service

# Dừng + xóa toàn bộ data (reset hoàn toàn)
docker compose down -v
```

### Xem database
```bash
# Xem các bảng trong order-service
docker compose exec order-service sqlite3 /data/order.db ".tables"

# Xem đơn hàng
docker compose exec order-service sqlite3 /data/order.db \
  "SELECT id, customer_id, status, total_amount FROM orders ORDER BY id DESC LIMIT 10;"

# Xem user
docker compose exec user-service sqlite3 /data/user.db \
  "SELECT id, name, email, role FROM users;"
```
---

## Xử lý lỗi thường gặp

### Services không start — xem log
```bash
docker compose logs integration-service | tail -30
docker compose logs restaurant-service | tail -30
```

### Port bị chiếm
```bash
# Kiểm tra port nào đang dùng
netstat -tlnp | grep -E "3000|8000|8001"

# Đổi port trong docker-compose.yml
# VD: đổi 3000 thành 3001:  ports: ["3001:80"]
```

### Reset hoàn toàn
```bash
docker compose down -v          # xóa containers + volumes
docker compose up -d --build    # build lại từ đầu
```

### Kiểm tra health tất cả services
```bash
curl http://localhost:8000/health | python3 -m json.tool
```
---


