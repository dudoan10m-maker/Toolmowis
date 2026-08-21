# Render backend

## Start Command
gunicorn app:app

## Database
Để dữ liệu SALE, bảo trì và KEY không mất khi Render restart, tạo PostgreSQL trên Render
và đặt biến môi trường:

DATABASE_URL=<Internal Database URL của PostgreSQL>

Nếu không có DATABASE_URL, app dùng SQLite tại /var/data/app.db (chỉ bền vững nếu Render Disk được gắn).

## Endpoints
- GET/POST /pricing
- GET/POST /api/status
- POST /create-key
- POST /assign-key
- POST /verify-key
- POST /delete-account
- GET /api/accounts
- GET /health
