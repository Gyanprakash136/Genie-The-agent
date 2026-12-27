"""Authenticated streaming chat REST endpoints for Genie AI agent."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.confirmation_gate import ConfirmationSecretStore
from app.agent.schemas import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationResponse,
    DeliveryReviewResponse,
    SendMessageRequest,
)
from app.agent.service import AgentConversationService
from app.agent.tool_registry import MCPToolRegistry
from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.infrastructure.llm.factory import create_llm_provider
from app.infrastructure.llm.schemas import LLMConfigurationError
from app.infrastructure.mcp.client import GenieMCPClient
from app.modules.identity.authorization import (
    extract_bearer_token,
    require_authenticated_principal,
    require_registered_customer,
)
from app.modules.identity.schemas import AuthPrincipal

router = APIRouter(prefix="/api/chat", tags=["Genie Chat"])


def get_agent_service(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> AgentConversationService:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.db_session_factory
    http_client = request.app.state.http_client
    try:
        llm_provider = getattr(
            request.app.state, "llm_provider_override", None
        ) or create_llm_provider(settings, http_client=http_client)
    except LLMConfigurationError:
        llm_provider = None

    mcp_client: GenieMCPClient = getattr(
        request.app.state,
        "genie_mcp_client",
        GenieMCPClient(mcp_url=settings.genie_mcp_url),
    )
    tool_registry: MCPToolRegistry = getattr(
        request.app.state,
        "agent_tool_registry",
        MCPToolRegistry(mcp_client=mcp_client),
    )
    secret_store: ConfirmationSecretStore = getattr(
        request.app.state,
        "agent_secret_store",
        ConfirmationSecretStore(),
    )
    return AgentConversationService(
        settings=settings,
        session_factory=session_factory,
        llm_provider=llm_provider,
        mcp_client=mcp_client,
        tool_registry=tool_registry,
        secret_store=secret_store,
    )


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=201,
    summary="Create a new Genie conversation",
)
async def create_conversation(
    payload: ConversationCreateRequest | None = None,
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    service: AgentConversationService = Depends(get_agent_service),
) -> ConversationResponse:
    return await service.create_conversation(
        principal=principal,
        title=payload.title if payload is not None else None,
    )


@router.get(
    "/conversations",
    response_model=list[ConversationResponse],
    summary="List authenticated user's Genie conversations",
)
async def list_conversations(
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    service: AgentConversationService = Depends(get_agent_service),
) -> list[ConversationResponse]:
    return await service.list_conversations(principal=principal)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get conversation metadata and ordered message history",
)
async def get_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    include_recommendations: bool = False,
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    service: AgentConversationService = Depends(get_agent_service),
) -> ConversationDetailResponse:
    return await service.get_conversation_detail(
        include_recommendations=include_recommendations,
        caller_bearer_token=extract_bearer_token(request),
        principal=principal,
        conversation_id=conversation_id,
    )


@router.get(
    "/conversations/{conversation_id}/delivery-review",
    response_model=DeliveryReviewResponse,
    summary="Show the delivery address bound to a web customer's current confirmation",
)
async def get_delivery_review(
    conversation_id: uuid.UUID,
    principal: AuthPrincipal = Depends(require_registered_customer),
    service: AgentConversationService = Depends(get_agent_service),
) -> DeliveryReviewResponse:
    return await service.get_delivery_review(principal=principal, conversation_id=conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages",
    summary="Send a user message and stream Genie orchestration events via SSE",
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: SendMessageRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_authenticated_principal),
    service: AgentConversationService = Depends(get_agent_service),
) -> StreamingResponse:
    raw_token = extract_bearer_token(request)
    stream = await service.stream_turn(
        principal=principal,
        conversation_id=conversation_id,
        payload=payload,
        caller_bearer_token=raw_token,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
