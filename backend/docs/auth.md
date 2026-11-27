# 資料庫連線與登入驗證

最後更新：2026-11-27

## 資料庫連線（非同步）

使用 SQLAlchemy **非同步** `AsyncSession`，驅動為 **asyncpg**（決定原因見 [roadmap.md](roadmap.md) 的「已決定」）。

| 位置 | 內容 |
|---|---|
| `app/db.py` | `engine`、`SessionLocal`、`get_db()`、`DbSession` |
| `app/config.py` | `DATABASE_URL`（`postgresql+asyncpg://...`）、連線池大小 `DB_POOL_SIZE`／`DB_MAX_OVERFLOW` |
| `app/main.py` | `lifespan`：關閉時釋放連線池；之後的收集服務也在這裡啟動 |

路由取得 session：

```python
from app.db import DbSession

@router.get("/rooms/{room_id}")
async def get_room(room_id: int, db: DbSession):
    room = await db.get(Room, room_id)
    ...

@router.post("/rooms")
async def create_room(db: DbSession, body: RoomIn):
    db.add(Room(**body.model_dump()))
    await db.commit()                    # 寫入要自己 commit
    ...
```

規則：

- **路由寫成 `async def`，資料庫操作都要 `await`**。
- **不能延遲載入 relationship**：非同步模式下，直接讀取沒載入的 relationship（例如 `room.meter`）會丟出 `MissingGreenlet` 錯誤。查詢時要預先載入：
  ```python
  room = await db.scalar(select(Room).options(selectinload(Room.meter)).where(Room.id == room_id))
  ```
- **CPU 密集的工作不要直接在 async 函式裡跑**，會卡住整個 event loop。例如密碼雜湊已用 `run_in_threadpool` 放到執行緒池（見 `app/core/security.py`）。
- **每個請求一個 session**，請求結束時自動關閉；發生例外時自動 rollback。
- **不會自動 commit**，寫入資料的路由要自己 `await db.commit()`。
- `expire_on_commit=False`：commit 後物件屬性仍可讀取。非同步模式下讀取已過期的屬性會觸發延遲載入而出錯，所以這個設定是必要的。
- `pool_pre_ping=True`：資料庫重啟後不會拿到已斷線的連線。

### 為什麼用 asyncpg，不用 psycopg

psycopg 3 的非同步模式**不支援 Windows 預設的 ProactorEventLoop**（實測錯誤：`Psycopg cannot use the 'ProactorEventLoop' to run in async mode`）。要用就得改變 uvicorn、測試與指令的 event loop 啟動方式，容易出錯。asyncpg 沒有這個限制，也是 FastAPI 最常搭配的非同步 PostgreSQL 驅動。

Alembic 也改用非同步的 env.py（`alembic/env.py`，透過 `run_sync` 執行 migration），整個 backend 只使用 asyncpg 一種驅動。

## 登入：OAuth2 密碼流程 + JWT Bearer token

依 FastAPI 文件的 OAuth2 password flow 實作，token 使用 JWT。

> FastAPI 教學中的「Simple OAuth2 with Password and Bearer」直接把帳號名稱當成 token，只是示範用、不安全；這裡實作的是教學下一節的正式版本（密碼雜湊 + JWT）。

### 流程

1. 前端以**表單格式**（`application/x-www-form-urlencoded`）送出 `POST /auth/token`，欄位為 `username`（填 email）與 `password`。
2. 成功時回傳 access token。
3. 之後的請求都在 header 帶上 `Authorization: Bearer <access_token>`。

```http
POST /auth/token
Content-Type: application/x-www-form-urlencoded

username=alice@example.com&password=********
```

```json
{ "access_token": "eyJhbGciOi...", "token_type": "bearer", "expires_in": 3600 }
```

**`/auth/token` 是唯一不使用統一回應格式的成功回應**：OAuth2 規範要求 token 回應的格式就是上面這樣，Swagger 的「Authorize」按鈕與一般 OAuth2 client 也依賴這個格式。錯誤回應仍是統一格式。

### API

| 方法 | 路徑 | 說明 | 錯誤 |
|---|---|---|---|
| POST | `/auth/token` | 登入，取得 access token | 401 帳號或密碼錯誤、403 帳號已停用、422 欄位缺少 |
| GET | `/auth/me` | 目前登入的使用者 | 401 未登入或 token 無效、403 帳號已停用 |

### 安全設計

- **密碼雜湊**：使用 FastAPI 文件建議的 `pwdlib`，演算法為 Argon2。資料庫只存雜湊。Argon2 刻意設計得很耗 CPU，所以在執行緒池中執行，不卡住 event loop。
- **不透露帳號是否存在**：email 不存在與密碼錯誤回傳相同訊息「帳號或密碼錯誤」；email 不存在時也會做一次雜湊比對，讓兩種情況的回應時間相近。
- **email 不分大小寫**：登入時以 `lower(email)` 比對，與資料庫的唯一索引一致。
- **token 只存使用者 id**（`sub`）與到期時間（`exp`），角色等資料每次請求都從資料庫讀取。停用帳號或變更角色會立即生效，不必等 token 過期。
- **401 回應附上 `WWW-Authenticate: Bearer`**（OAuth2 規範）。
- **簽章金鑰**：`JWT_SECRET_KEY` 的預設值只供本機開發，部署時務必改成隨機字串：
  ```powershell
  uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```
- 有效期限預設 60 分鐘（`ACCESS_TOKEN_EXPIRE_MINUTES`）。目前沒有 refresh token，過期後要重新登入。

### 在路由中使用

| 依賴 | 說明 |
|---|---|
| `CurrentUser` | 需要登入；取得目前的 `User`。未登入或 token 無效 401，帳號停用 403 |
| `AdminUser` | 需要 admin；member 會得到 403「需要管理者權限」 |

```python
from app.api.deps import AdminUser, CurrentUser

@router.get("/my-room")
async def my_room(rooms: RoomServiceDep, user: CurrentUser): ...

@router.post("/rooms")
async def create_room(rooms: RoomServiceDep, admin: AdminUser, body: RoomIn): ...
```

member 只能查看目前入住中房間的規則（見 [database.md](database.md#權限)），之後在各個 service 中依 `user.id` 篩選。

### 程式位置

登入採用 repository 模式分層（見 [architecture.md](architecture.md#程式分層repository-模式)）：

| 位置 | 內容 |
|---|---|
| `app/repositories/user.py` | `UserRepository`：`get`、`get_by_email`（不分大小寫）、`email_exists`、`add` |
| `app/services/auth.py` | `AuthService`：`authenticate()` 驗證 email 與密碼、`get_user_by_token()` 解析 token |
| `app/services/user.py` | `UserService`：`create_user()`，檢查密碼長度、角色、email 是否重複，並 commit |
| `app/api/deps.py` | 組裝 repository／service，提供 `CurrentUser`、`AdminUser` |
| `app/api/routes/auth.py` | `/auth/token`、`/auth/me` |
| `app/core/security.py` | 密碼雜湊、JWT 產生與驗證 |

## 建立使用者

目前沒有註冊 API，使用者由指令建立。第一個 admin 也用這個方式建立：

```powershell
uv run python -m app.cli create-user --email admin@example.com --name 管理者 --role admin
```

密碼會以不顯示的方式輸入兩次（至少 8 個字元），不會留在指令紀錄中。`--role` 可為 `admin` 或 `member`（預設），另可加 `--phone`。指令使用與 API 相同的 `UserService`，驗證規則只寫在一個地方。

## 在 Swagger 中測試

1. 啟動：`uv run fastapi dev app/main.py`，打開 http://localhost:8000/docs
2. 按右上角「Authorize」，username 填 email、password 填密碼
3. 之後在 Swagger 呼叫需要登入的 API 都會自動帶上 token

## 測試

非同步測試使用 `httpx.AsyncClient` + `ASGITransport`，並以 FastAPI 附帶的 anyio pytest plugin 執行（模組加上 `pytestmark = pytest.mark.anyio`）。測試、資料庫連線與 API 呼叫必須在同一個 event loop，所以不能用同步的 `TestClient` 搭配資料庫 fixture。

`tests/conftest.py`：

- `db`：每個測試建立獨立的 engine（asyncpg 連線綁定建立它的 event loop，不能跨測試共用連線池），整個測試包在交易中，結束時回滾；資料庫沒啟動時自動略過。
- `client`：以測試 session 覆寫 `get_db` 的 `AsyncClient`。

- `tests/test_auth.py`：整合測試（連資料庫），涵蓋登入成功與失敗、email 大小寫、停用帳號、各種無效 token（格式錯誤、過期、竄改、使用者不存在）、admin 權限與建立使用者。測試連的是本機開發資料庫，裡面可能已有真實帳號，所以測試用的 email 都加上隨機字串，避免撞到既有資料。
- `tests/test_services.py`：`AuthService` 的單元測試，用記憶體中的假 repository 取代資料庫，不需要 PostgreSQL。
