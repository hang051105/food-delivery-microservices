# ── Food Delivery SOA — Makefile ─────────────────────────────────────
.PHONY: up down restart logs ps seed-all clean test demo pay help

help:
	@echo ""
	@echo "  🛵  Food Delivery SOA"
	@echo "  ─────────────────────────────────────"
	@echo "  make up          Build + khởi động"
	@echo "  make down        Dừng hệ thống"
	@echo "  make demo        up + seed (1 lệnh)"
	@echo "  make seed-all    Tạo demo accounts"
	@echo "  make test        Chạy e2e_test.py"
	@echo "  make logs        Logs tất cả services"
	@echo "  make ps          Trạng thái containers"
	@echo "  make pay ORDER_ID=5   Giả lập thanh toán"
	@echo "  make clean       Xóa containers + data"
	@echo ""
	@echo "  Demo accounts:"
	@echo "  admin@food.vn   / admin123   (admin)"
	@echo "  customer@food.vn/ pass123    (customer)"
	@echo "  shipper@food.vn / pass123    (shipper)"
	@echo ""
	@echo "  http://localhost:3000       Frontend"
	@echo "  http://localhost:8000/docs  API Docs"
	@echo "  http://localhost:8000/health Health"
	@echo ""

up:
	@echo "🚀 Khởi động Food Delivery SOA..."
	@cp -n .env.example .env 2>/dev/null || true
	docker compose up -d --build
	@echo "✅ Đang khởi động — chạy 'make logs' để theo dõi"

down:
	docker compose down

restart:
	docker compose restart $(SVC)

logs:
	docker compose logs -f $(SVC)

ps:
	docker compose ps

seed-all:
	@echo "🌱 Seeding demo accounts..."
	@curl -sf -X POST http://localhost:8001/users/register \
		-H "Content-Type: application/json" \
		-d '{"name":"Nguyen Van An","email":"customer@food.vn","password":"pass123","phone":"0912345678","role":"customer"}' \
		| python3 -c "import sys,json;d=json.load(sys.stdin);print('  OK customer@food.vn' if 'access_token' in d else '  SKIP: '+d.get('detail','err'))" 2>/dev/null || true
	@curl -sf -X POST http://localhost:8001/users/register \
		-H "Content-Type: application/json" \
		-d '{"name":"Tran Giao Hang","email":"shipper@food.vn","password":"pass123","phone":"0987654321","role":"shipper"}' \
		| python3 -c "import sys,json;d=json.load(sys.stdin);print('  OK shipper@food.vn' if 'access_token' in d else '  SKIP: '+d.get('detail','err'))" 2>/dev/null || true
	@echo "  Done. Open: http://localhost:3000"

demo:
	@$(MAKE) up
	@echo "⏳ Waiting 35s for services to start..."
	@sleep 35
	@$(MAKE) seed-all

test:
	@python3 -c "import httpx, rich" 2>/dev/null || pip3 install httpx rich -q
	python3 e2e_test.py

pay:
	@test -n "$(ORDER_ID)" || (echo "Usage: make pay ORDER_ID=<id>"; exit 1)
	curl -s -X POST http://localhost:8000/webhooks/test-payment/ORDER$(ORDER_ID) | python3 -m json.tool

clean:
	docker compose down -v --remove-orphans
	find . -name "*.db" -not -path "./.git/*" -delete 2>/dev/null || true
	@echo "Cleaned."
