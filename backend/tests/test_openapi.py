"""Swagger / OpenAPI 文件中的錯誤格式測試。"""

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.handlers import register_exception_handlers
from app.core.openapi import setup_openapi
from app.core.response import ApiResponse, error_responses, ok
from app.main import app as main_app

ERROR_REF = "#/components/schemas/ErrorResponse"


class RoomIn(BaseModel):
    name: str
    monthly_rent: int


def _build_app() -> FastAPI:
    """模擬之後的業務路由：有請求資料，並以 router 宣告共用錯誤。"""
    app = FastAPI(responses=error_responses(500))
    register_exception_handlers(app)
    setup_openapi(app)

    router = APIRouter(prefix="/rooms", responses=error_responses(401, 403, 409))

    @router.post("", response_model=ApiResponse[RoomIn])
    def create_room(room: RoomIn):
        return ok(room)

    @router.get("/{room_id}", response_model=ApiResponse[RoomIn], responses=error_responses(404))
    def get_room(room_id: int):
        return ok(RoomIn(name="301", monthly_rent=8000))

    app.include_router(router)
    return app


def _ref(response: dict) -> str:
    return response["content"]["application/json"]["schema"]["$ref"]


def test_422_uses_error_response():
    schema = _build_app().openapi()
    for path, method in [("/rooms", "post"), ("/rooms/{room_id}", "get")]:
        res422 = schema["paths"][path][method]["responses"]["422"]
        assert _ref(res422) == ERROR_REF
        assert res422["description"] == "請求資料格式錯誤"


def test_fastapi_validation_schemas_removed():
    schemas = _build_app().openapi()["components"]["schemas"]
    assert "HTTPValidationError" not in schemas
    assert "ValidationError" not in schemas
    assert {"ErrorResponse", "ErrorDetail"} <= set(schemas)


def test_router_and_route_error_responses():
    responses = _build_app().openapi()["paths"]["/rooms/{room_id}"]["get"]["responses"]
    # router 層：401、403、409；路由層：404；app 層：500；FastAPI 自動：422
    assert {"200", "401", "403", "404", "409", "422", "500"} <= set(responses)
    assert all(_ref(responses[c]) == ERROR_REF for c in ("401", "403", "404", "409", "500"))


def test_documented_422_matches_actual_response():
    """文件宣告的 ErrorResponse 欄位，必須和實際 422 回應的欄位相同。"""
    app = _build_app()
    documented = set(app.openapi()["components"]["schemas"]["ErrorResponse"]["properties"])
    actual = TestClient(app).post("/rooms", json={"name": "301", "monthly_rent": "很貴"}).json()
    assert documented == set(actual)


def test_main_app_openapi():
    schema = TestClient(main_app).get("/openapi.json").json()
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    assert _ref(schema["paths"]["/health"]["get"]["responses"]["500"]) == ERROR_REF
