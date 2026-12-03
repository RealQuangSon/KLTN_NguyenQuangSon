# Triển khai HomeMatch bằng Docker và CI/CD

Tài liệu này hướng dẫn đóng gói HomeMatch thành container, cho GitHub Actions tự kiểm tra
và dựng image, rồi chạy bản demo trên Docker Agentic Platform để có một đường link công khai.
Môi trường làm việc hằng ngày vẫn là localhost (D-09). Bản Docker chỉ dùng để demo.

## 1. Gồm những gì

| Thành phần | File | Vai trò |
|---|---|---|
| `db` | image `pgvector/pgvector:pg17` | PostgreSQL. Public mode bắt buộc dùng PostgreSQL |
| `api` | `infra/docker/Dockerfile.api` | FastAPI chạy 1 worker. Lúc khởi động tự chạy `setup` (schema + catalog giả lập 220 phòng) và `seed-users --rotate-passwords` |
| `web` | `infra/docker/Dockerfile.web` + `nginx.conf` | Bản build React do nginx phục vụ. Chuyển `/api/*` sang `api:8000`, cổng ngoài là 8080 |
| Cấu hình | `infra/compose.yaml`, `infra/compose.env.example` | Biến môi trường. File `infra/compose.env` thật không commit |
| CI/CD | `.github/workflows/ci.yml` | Chạy test, dựng image, chạy thử cả cụm, đẩy image lên GHCR |

Chỉ cần mở **một cổng (8080)**: giao diện và API dùng chung một địa chỉ, nên không phải cấu hình CORS phức tạp.

## 2. CI/CD trên GitHub Actions

Workflow `ci` tự chạy mỗi khi push lên `main`, mở pull request, hoặc bấm *Run workflow*.

1. **test**: cài Python 3.14, Node 26 và PostgreSQL (pgvector). Sau đó chạy `npm run typecheck` và
   `bash infra/check-local.sh`, gồm pipeline eval, pytest (SQLite + PostgreSQL), vitest, build,
   demo và smoke. Bước này dùng LLM demo, không gọi API trả phí.
2. **docker**: dựng 2 image, chạy cả cụm `docker compose up --wait`, rồi gọi thử qua nginx:
   `/api/ready`, trang chủ, đăng nhập renter, danh sách tin. Bước này cũng kiểm tra mật khẩu mặc định
   `123456` bị từ chối. Nếu là push lên `main`, image được đẩy lên GitHub Container Registry:
   - `ghcr.io/<tên-github-viết-thường>/homematch-api:main` (và `:sha-xxxxxxx`)
   - `ghcr.io/<tên-github-viết-thường>/homematch-web:main`

Việc cần làm một lần:
- Push repo lên GitHub, xem kết quả ở tab **Actions**.
- Bản đồ Goong: thêm secret `VITE_GOONG_API_KEY` (key loại Map tiles, cùng giá trị trong
  `frontend/.env.local`) ở *Settings → Secrets and variables → Actions*, hoặc chạy
  `gh secret set VITE_GOONG_API_KEY`. Thiếu secret thì bản đồ dùng ảnh OpenStreetMap, nhìn mờ hơn.
  Key này nằm trong file JS gửi xuống trình duyệt, nên giới hạn domain cho nó trong trang quản lý Goong.
- Sau lần đẩy image đầu tiên, vào GitHub → **Packages** → `homematch-api` và `homematch-web` →
  *Package settings* → *Change visibility* → **Public**, để máy chủ kéo image về mà không cần đăng nhập.
  Image không chứa bí mật: mật khẩu và key chỉ truyền lúc chạy, qua `compose.env`.

"CD" ở đây nghĩa là: mỗi lần `main` qua CI thì có image mới, và máy chủ tự chạy bản đó. Docker Agentic
Platform không có webhook nhận bản mới, nên máy chủ tự đi hỏi: service `updater` (bật bằng
`COMPOSE_PROFILES=autoupdate`, file `infra/docker/auto-update.sh`) cứ 5 phút kéo image `:main` từ GHCR,
thấy bản mới thì tạo lại `api` và `web`. Chậm nhất khoảng 5 phút sau khi CI xanh, trang demo chạy bản mới.
Lúc tạo lại, trang gián đoạn chừng 10–30 giây. CI lỗi thì không có image mới, máy chủ giữ bản cũ.
Service chỉ cập nhật image. Đổi `compose.yaml` hay `compose.env` thì vẫn chạy tay `git pull` rồi `up -d`.

## 3. Chạy thử bằng Docker trên máy mình (nếu có Docker Desktop)

```bash
cp infra/compose.env.example infra/compose.env
# sửa POSTGRES_PASSWORD và 4 mật khẩu HOMEMATCH_PASSWORD_* (mỗi cái >= 16 ký tự)
docker compose -f infra/compose.yaml --env-file infra/compose.env up -d --build
open http://localhost:8080
docker compose -f infra/compose.yaml --env-file infra/compose.env logs -f api   # xem log
docker compose -f infra/compose.yaml --env-file infra/compose.env down          # tắt (giữ dữ liệu)
```

## 4. Deploy lên Docker Agentic Platform

Docker Agentic Platform (thử nghiệm, tính phí theo giây) chạy một **sandbox trên cloud** có Docker sẵn
và mở được một cổng ra **link HTTPS công khai**. Nền tảng này làm ra để chạy agent, nhưng dùng làm chỗ
demo web app cũng được. Tài liệu: https://docs.docker.com/agentic-platform/

1. **Kích hoạt**: đăng nhập Docker Agentic Platform Console bằng tài khoản Docker, làm theo trang
   *Sign up* để bật gói pay-as-you-go (cần thẻ thanh toán).
2. **Tạo sandbox**: *+ New sandbox* → kit **Shell**. Bỏ chọn credentials và MCP. Network policy chọn
   **Balanced** (cho GitHub, Docker Hub, npm). Chọn compute size, *Run for* (ví dụ 2 giờ) và
   *When the time is up* = **Stop** (giữ file), rồi bấm *Run*.
3. **Lấy code và cấu hình** trong terminal của sandbox:
   ```bash
   git clone https://github.com/<tên-github>/KLTN_NguyenQuangSon.git homematch && cd homematch
   cp infra/compose.env.example infra/compose.env
   nano infra/compose.env
   ```
   Trong `compose.env`, sửa:
   - `POSTGRES_PASSWORD` và 4 dòng `HOMEMATCH_PASSWORD_*` thành mật khẩu riêng, mỗi cái >= 16 ký tự;
   - bỏ dấu `#` ở 2 dòng `HOMEMATCH_IMAGE_PREFIX=ghcr.io/<tên-github-viết-thường>/homematch` và
     `HOMEMATCH_IMAGE_TAG=main`.
4. **Chạy bằng image CI đã dựng** (nhanh, không phải cài thư viện trong sandbox):
   ```bash
   docker compose -f infra/compose.yaml --env-file infra/compose.env pull
   docker compose -f infra/compose.yaml --env-file infra/compose.env up -d --no-build --wait
   ```
   Chưa có image trên GHCR thì bỏ `pull` và `--no-build`, thay bằng `up -d --build --wait`. Cách này
   dựng tại chỗ, cần mạng tới PyPI. Nếu policy Balanced chặn PyPI, thêm rule cho `pypi.org` và
   `files.pythonhosted.org`.
5. **Mở link công khai**: trang chi tiết sandbox → *Connect* → *Connect via a Port* → nhập `8080` →
   *Open Port*. Nền tảng sẽ cấp một URL HTTPS.
6. **Ghi URL vào cấu hình** để link chia sẻ `/tin/{id}` đúng, rồi khởi động lại api:
   ```bash
   sed -i "s#^HOMEMATCH_PUBLIC_BASE_URL=.*#HOMEMATCH_PUBLIC_BASE_URL=https://<url-vừa-cấp>#" infra/compose.env
   sed -i "s#^HOMEMATCH_CORS_ORIGINS=.*#HOMEMATCH_CORS_ORIGINS=https://<url-vừa-cấp>#" infra/compose.env
   docker compose -f infra/compose.yaml --env-file infra/compose.env up -d --no-build
   ```
7. **Cập nhật bản mới**: bật CD tự động một lần, sau đó mỗi lần CI xanh trên `main` sandbox tự chạy bản mới:
   ```bash
   git pull
   printf 'COMPOSE_PROFILES=autoupdate\nHOMEMATCH_UPDATE_INTERVAL_SECONDS=300\n' >> infra/compose.env
   docker compose -f infra/compose.yaml --env-file infra/compose.env up -d --no-build --wait
   docker compose -f infra/compose.yaml --env-file infra/compose.env logs -f updater   # xem nó làm việc
   ```
   Service `updater` có `restart: unless-stopped`, nên sandbox Restart thì nó cũng tự chạy lại. Nó không
   tốn thêm tiền: sandbox tính theo thời gian chạy, không theo mức dùng CPU. Không bật thì cập nhật tay
   bằng bước 4 (`pull` rồi `up -d`).
8. **Nạp dữ liệu mẫu cho buổi demo** (tuỳ chọn, chạy một lần): hợp đồng, hoá đơn, sự cố, lịch xem
   đủ trạng thái và 3 tin mẫu; từ 04/12 dữ liệu này không còn nhãn `[DEMO]` (chạy lại lệnh sẽ xoá nhãn cũ). Public mode mặc định từ chối lệnh này, nên
   phải bật rõ bằng `--allow-public`. Chạy lại không tạo thêm gì.
   ```bash
   docker compose -f infra/compose.yaml --env-file infra/compose.env exec api \
     python -m backend.manage seed-demo --allow-public
   ```
9. **Tắt khi không dùng**: *Connect* → đóng cổng 8080 để thu hồi link. Trong *Sandboxes*, bấm
   **Pause** để ngừng tính tiền mà vẫn giữ dữ liệu. **Delete** sẽ xoá cả DB.

## 5. Lưu ý an toàn khi mở link công khai

- Ai có URL cũng vào được. Luôn để `HOMEMATCH_PUBLIC=true`, khi đó app **từ chối khởi động** nếu thiếu
  PostgreSQL hoặc mật khẩu seed yếu. Nút "Trải nghiệm nhanh" và xác minh email tự tắt. Người xem đăng
  nhập bằng 4 mật khẩu trong `compose.env`, nên chỉ đưa mật khẩu `renter`/`owner*` cho người cần thử,
  giữ riêng mật khẩu `admin`.
- Dữ liệu là catalog giả lập `data/catalog/rooms.json` (hoặc snapshot Chợ Tốt nếu đặt `HOMEMATCH_CATALOG_PATH`). Dữ liệu `seed-demo` là dữ liệu mẫu, không phải giao dịch thật. Đừng nhập thông tin thật của ai vào bản demo.
- Trợ lý mặc định chạy `HOMEMATCH_LLM_MODE=demo` (luật, miễn phí). Bật `openai` thì phải có
  `OPENAI_API_KEY` và nên đặt `HOMEMATCH_SESSION_COST_CAP_USD`, vì người lạ chat sẽ tốn tiền của bạn.
- Lịch xem trực tuyến dùng Jitsi tại `HOMEMATCH_MEETING_BASE_URL` (mặc định `https://jitsi.riot.im`,
  vào phòng không cần đăng nhập).
- Không commit `infra/compose.env`, `.env`, `.local/neon.env` (đã có trong `.gitignore`).
