from typing import Generic, TypeVar

from pydantic import BaseModel, Field

from app.core.trace import get_trace_id

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: str = Field(default="0")
    message: str = Field(default="success")
    data: T | None = None
    trace_id: str = Field(default="")


def success(data: T | None = None, message: str = "success") -> ApiResponse[T]:
    return ApiResponse(code="0", message=message, data=data, trace_id=get_trace_id())


def error(code: str, message: str, data: object | None = None) -> ApiResponse[object]:
    return ApiResponse(code=code, message=message, data=data, trace_id=get_trace_id())
