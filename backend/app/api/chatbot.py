"""AI Codebase Chatbot RAG endpoints and session history management."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.chat import ChatMessage, ChatSession
from app.models.user import User
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatCitation,
    ChatMessageResponse,
    ChatSessionDetailResponse,
    ChatSessionResponse,
    CodeReference,
)
from app.services.auth_service import get_user_llm_config, require_repository_access
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService

router = APIRouter(tags=["AI Chat"])


def _to_message_response(m: ChatMessage) -> ChatMessageResponse:
    citations = [
        ChatCitation(
            commit_hash=str(c.get("commit_hash") or ""),
            file_path=c.get("file_path"),
            date=c.get("date"),
            relevance=str(c.get("relevance") or ""),
        )
        for c in (m.citations_json or [])
        if c.get("commit_hash")
    ]
    code_refs = [
        CodeReference(
            file_path=str(r.get("file_path") or ""),
            start_line=int(r.get("start_line") or 1),
            end_line=int(r.get("end_line") or 1),
            symbol_name=r.get("symbol_name"),
            reason=str(r.get("reason") or ""),
            snippet=str(r.get("snippet") or ""),
        )
        for r in (m.code_references_json or [])
        if r.get("file_path")
    ]
    return ChatMessageResponse(
        id=m.id,
        session_id=m.session_id,
        role=m.role,
        content=m.content,
        confidence=m.confidence,
        evidence_quality=m.evidence_quality,
        question_type=m.question_type,
        citations=citations,
        code_references=code_refs,
        execution_flow=m.execution_flow_json or [],
        retrieved_files=m.retrieved_files_json or [],
        follow_up_questions=m.follow_up_questions_json or [],
        related_symbols=m.related_symbols_json or [],
        missing_evidence=m.missing_evidence_json or [],
        created_at=m.created_at,
    )


@router.post("/api/repositories/{repository_id}/chat", response_model=ChatAskResponse)
async def ask_repository_chatbot(
    repository_id: str,
    payload: ChatAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = require_repository_access(db, repository_id, current_user.id)
    provider, model, user_api_key = get_user_llm_config(current_user)
    llm_service = LLMService(provider=provider, model=model, api_key=user_api_key)
    rag = RAGService(llm_service)

    session, user_msg, assistant_msg = await rag.ask(
        db,
        repository=repo,
        user_id=current_user.id,
        question=payload.question,
        session_id=payload.session_id,
    )
    return ChatAskResponse(
        session_id=session.id,
        user_message=_to_message_response(user_msg),
        assistant_message=_to_message_response(assistant_msg),
    )


@router.get("/api/repositories/{repository_id}/chat/sessions", response_model=List[ChatSessionResponse])
def list_chat_sessions(
    repository_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_repository_access(db, repository_id, current_user.id)
    sessions = list(
        db.scalars(
            select(ChatSession)
            .where(ChatSession.repository_id == repository_id, ChatSession.user_id == current_user.id)
            .order_by(desc(ChatSession.updated_at))
        ).all()
    )
    return [
        ChatSessionResponse(
            id=s.id,
            repository_id=s.repository_id,
            title=s.title,
            created_at=s.created_at,
            updated_at=s.updated_at,
            message_count=len(s.messages),
        )
        for s in sessions
    ]


@router.get("/api/chat/sessions/{session_id}", response_model=ChatSessionDetailResponse)
def get_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(ChatSession, session_id)
    if not session or session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    return ChatSessionDetailResponse(
        id=session.id,
        repository_id=session.repository_id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=len(session.messages),
        messages=[_to_message_response(m) for m in session.messages],
    )


@router.delete("/api/chat/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(ChatSession, session_id)
    if not session or session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
    db.delete(session)
    db.commit()
