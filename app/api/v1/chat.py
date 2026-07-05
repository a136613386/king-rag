from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.auth.dependencies import current_user, require_permission
from app.auth.security import decode_access_token
from app.core.config import get_settings
from app.core.responses import ApiResponse, success
from app.db.session import get_db, get_session_factory
from app.rag.schemas import ChatRequest, ChatResponse, RetrievalDebugRequest, RetrievalDebugResponse
from app.rag.service import answer_chat, debug_retrieval, stream_chat

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/completions", response_model=ApiResponse[ChatResponse])
def chat_completions(
    payload: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("chat:ask")),
) -> ApiResponse[ChatResponse]:
    return success(answer_chat(db, payload, context))


@router.post("/retrieval-debug", response_model=ApiResponse[RetrievalDebugResponse])
def chat_retrieval_debug(
    payload: RetrievalDebugRequest,
    db: Annotated[Session, Depends(get_db)],
    context=Depends(require_permission("chat:ask")),
) -> ApiResponse[RetrievalDebugResponse]:
    return success(debug_retrieval(db, payload, context))


@router.websocket("/stream")
async def chat_stream(websocket: WebSocket) -> None:
    await websocket.accept()
    token = websocket.query_params.get("token", "")
    payload = decode_access_token(get_settings(), token)
    if payload is None:
        await websocket.send_json({"type": "error", "message": "Authentication required"})
        await websocket.close()
        return
    try:
        request_payload = ChatRequest.model_validate_json(await websocket.receive_text())
        with get_session_factory()() as db:
            context = current_user_from_payload(db, int(payload["sub"]))
            if "chat:ask" not in context.permission_codes:
                await websocket.send_json({"type": "error", "message": "Permission denied"})
                await websocket.close()
                return
            for event in stream_chat(db, request_payload, context):
                await websocket.send_json(event)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.close()


def current_user_from_payload(db: Session, user_id: int):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.auth.dependencies import UserContext
    from app.auth.models import Role, User
    from app.auth.service import get_permission_codes

    user = db.scalar(select(User).options(selectinload(User.roles).selectinload(Role.permissions)).where(User.id == user_id))
    if user is None:
        raise RuntimeError("User not found")
    return UserContext(
        user=user,
        user_id=user.id,
        tenant_id=user.tenant_id,
        role_ids=sorted({role.id for role in user.roles}),
        role_codes=sorted({role.code for role in user.roles}),
        permission_codes=get_permission_codes(user),
    )
