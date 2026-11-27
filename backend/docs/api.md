# API 回應格式與錯誤處理

最後更新：2026-11-27

## 統一回應格式

所有 API 回應，不論成功或失敗，都使用同一個外層結構：

```json
{
  "success": true,
  "message": "OK",
  "data": { "status": "ok" },
  "errors": null
}
```

| 欄位 | 說明 |
|---|---|
| `success` | 是否成功；前端判斷成功與否一律看這個欄位 |
| `message` | 給人看的說明 |
| `data` | 成功時的資料；錯誤時為 `null` |
| `errors` | 錯誤細節列表，每筆為 `{ "field": "...", "message": "..." }`；成功時為 `null` |

錯誤類型由 **HTTP 狀態碼**區分（見下方「HTTP 狀態碼」）。

錯誤範例（驗證失敗，HTTP 422）：

```json
{
  "success": false,
  "message": "請求資料格式錯誤",
  "data": null,
  "errors": [
    { "field": "body.price", "message": "Input should be a valid integer, unable to parse string as an integer" }
  ]
}
```

## HTTP 狀態碼

| HTTP | 情況 |
|---|---|
| 200 | 成功 |
| 400 | 請求有誤；也包含資料不符合資料庫規則（CHECK、NOT NULL）、參照的資料不存在 |
| 401 | 未登入或登入資訊無效 |
| 403 | 沒有權限，例如 member 嘗試修改資料 |
| 404 | 找不到資源，或路由不存在 |
| 405 | 不支援此 HTTP 方法 |
| 409 | 與現有資料衝突，例如 email 重複、房間已有租客、仍有關聯資料無法刪除 |
| 422 | 請求資料格式錯誤，`errors` 列出每個欄位 |
| 500 | 未預期的錯誤；只回傳通用訊息，完整錯誤記錄在 log |

## 程式寫法

相關程式在 `app/core/`：

| 檔案 | 內容 |
|---|---|
| `response.py` | `ApiResponse[T]`、`ErrorResponse`、`ErrorDetail`、`ok()`、`error_responses()` |
| `exceptions.py` | 自訂例外 |
| `handlers.py` | 全域 exception handler，`register_exception_handlers(app)` 在 `app/main.py` 註冊 |
| `openapi.py` | 調整 Swagger 文件的錯誤格式，`setup_openapi(app)` 在 `app/main.py` 註冊 |

**成功回應**：路由回傳 `ok(...)`，並用 `response_model=ApiResponse[資料型別]` 宣告，Swagger 文件才會顯示正確格式。

```python
@app.get("/rooms/{room_id}", response_model=ApiResponse[RoomOut])
def get_room(room_id: int):
    room = ...
    if room is None:
        raise NotFoundError("找不到房間")
    return ok(RoomOut.model_validate(room))
```

**錯誤**：直接 raise 自訂例外，不需要自己組回應。

| 例外 | HTTP | 預設訊息 |
|---|---|---|
| `BadRequestError` | 400 | 請求有誤 |
| `UnauthorizedError` | 401 | 請先登入 |
| `ForbiddenError` | 403 | 沒有權限執行此操作 |
| `NotFoundError` | 404 | 找不到資源 |
| `ConflictError` | 409 | 資料衝突 |

每個例外都可以傳入 `message`、`errors` 覆寫預設值，例如 `ConflictError("房間已有租客")`。

## 自動轉換的例外

除了自訂例外，下列例外也會被 handler 轉成統一格式：

| 例外 | 處理方式 |
|---|---|
| FastAPI / Starlette `HTTPException` | 保留狀態碼；框架預設的英文訊息（例如 `Not Found`）改成中文，自訂的 `detail` 保留；保留 `Allow` 等 header |
| `RequestValidationError` | 422，`errors` 列出每個欄位，`field` 為位置，例如 `body.email`、`query.page` |
| SQLAlchemy `IntegrityError` | 依 PostgreSQL 錯誤代碼轉換，見下表；不會把資料庫錯誤原文回給使用者 |
| 其他所有例外 | 500，訊息只有「伺服器發生錯誤」 |

`IntegrityError` 的轉換：

| 資料庫錯誤 | HTTP | 訊息 |
|---|---|---|
| 唯一約束、排除約束 | 409 | 依約束名稱，例如 `users_email_lower_key` →「此 Email 已被使用」；沒有對應時為通用訊息 |
| 外鍵：刪除時仍被參照 | 409 | 仍有關聯資料，無法刪除 |
| 外鍵：參照的資料不存在 | 400 | 關聯的資料不存在 |
| CHECK、NOT NULL | 400 | 資料不符合規則 |

約束名稱與訊息的對照在 `handlers.py` 的 `CONSTRAINT_MESSAGES`；新增唯一約束時，記得一併加入。錯誤回應的 `errors[0].field` 是違反的約束名稱，方便除錯。

## Swagger 文件中的錯誤格式

Swagger 文件中的錯誤回應一律顯示 `ErrorResponse`，與實際回應一致：

- **422**：FastAPI 會自動替有請求資料的路由加上 422，格式是它內建的 `HTTPValidationError`。`app/core/openapi.py` 在產生文件後，把所有 422 換成 `ErrorResponse`，並移除內建的 `HTTPValidationError`、`ValidationError`。這部分是自動的。
- **500**：`app/main.py` 以 `FastAPI(responses=error_responses(500))` 全域宣告，每個路由都會顯示。
- **其他錯誤（400、401、403、404、409）**：在 router 或路由上用 `error_responses()` 宣告該路由可能回傳的錯誤：

```python
# 整組路由共用的錯誤
router = APIRouter(prefix="/rooms", responses=error_responses(401, 403, 409))

# 個別路由另外會回的錯誤
@router.get("/{room_id}", response_model=ApiResponse[RoomOut], responses=error_responses(404))
def get_room(room_id: int): ...
```

`error_responses()` 只影響文件；實際回應的格式一律由 exception handler 決定。沒有宣告的錯誤，執行時一樣會用統一格式回傳，只是不會出現在文件上。

## 已知限制

- 用 `IntegrityError` 擋重複資料是最後一道防線；需要更精確的訊息時（例如指出是哪個房間已有租客），在 service 中先查詢再 raise `ConflictError`。

## 測試

```powershell
uv run pytest
```

- `tests/test_openapi.py`：確認文件中的 422 與各錯誤都指向 `ErrorResponse`、內建的驗證 schema 已移除，且文件宣告的欄位與實際 422 回應相同。
- `tests/test_responses.py`：涵蓋成功回應、各種錯誤、驗證錯誤、資料庫約束錯誤與 500。其中一個測試會連到本機 PostgreSQL，用真實的資料庫錯誤（唯一、外鍵、CHECK）確認 handler 能取出 SQLSTATE、約束名稱與細節；資料庫沒啟動時會自動略過。

`IntegrityError` 的結構依資料庫驅動而不同：使用 asyncpg 時，SQLSTATE 在 `exc.orig.sqlstate`，約束名稱與細節在原始的 asyncpg 例外（`exc.orig.__cause__`）上。讀取邏輯集中在 `handlers.py` 的 `_pg_error_info()`。
