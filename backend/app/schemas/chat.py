"""AI Chatbot RAG schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ChatCitation(BaseModel):
    commit_hash: str
    file_path: Optional[str] = None
    date: Optional[str] = None
    relevance: str = ""


class ChatAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    session_id: Optional[str] = None


class ChatMessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    confidence: Optional[str] = None
    evidence_quality: Optional[str] = None
    citations: List[ChatCitation] = Field(default_factory=list)
    missing_evidence: List[str] = Field(default_factory=list)
    created_at: datetime


class ChatSessionResponse(BaseModel):
    id: str
    repository_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ChatSessionDetailResponse(ChatSessionResponse):
    messages: List[ChatMessageResponse] = Field(default_factory=list)


class ChatAskResponse(BaseModel):
    session_id: str
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
