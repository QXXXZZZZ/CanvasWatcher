from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import routes
from app.db import AIToolConfirmation, Base, ChatConversation, ChatMessage, get_db
from app.services.ai_chat import conversation_title, list_conversations

START = datetime(2026, 9, 1, 12, tzinfo=UTC)


@pytest.fixture
def context():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        app = FastAPI()
        app.include_router(routes.router)

        def database():
            yield db

        app.dependency_overrides[get_db] = database
        yield db, app


def add_conversation(db: Session, messages: list[tuple[str, str]], minutes: int) -> str:
    conversation = ChatConversation(id=str(uuid4()), created_at=START, updated_at=START)
    db.add(conversation)
    for offset, (role, content) in enumerate(messages):
        db.add(ChatMessage(conversation_id=conversation.id, role=role, content=content,
                           created_at=START + timedelta(minutes=minutes, seconds=offset)))
    db.commit()
    return conversation.id


def test_title_collapses_whitespace_and_truncates():
    assert conversation_title("  When   is\n\tthe CS 101\r\nexam? ") == "When is the CS 101 exam?"
    assert conversation_title(" \n ") == "New chat"
    assert conversation_title(None) == "New chat"
    long = conversation_title("word " * 40)
    assert len(long) == 80 and long.endswith("…") and "  " not in long


@pytest.mark.asyncio
async def test_list_orders_by_latest_message_excludes_empty_and_counts(context):
    db, app = context
    older = add_conversation(db, [("user", "First   question\nabout HW"), ("assistant", "Answer")], minutes=0)
    newer = add_conversation(db, [("user", "Second"), ("tool", "get_today completed"),
                                  ("assistant", "Done"), ("user", "Follow-up")], minutes=30)
    add_conversation(db, [], minutes=60)  # no messages at all
    add_conversation(db, [("assistant", "orphan error")], minutes=90)  # no user message
    # Activity in the older conversation moves it to the top.
    db.add(ChatMessage(conversation_id=older, role="user", content="Later",
                       created_at=START + timedelta(hours=2)))
    db.commit()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/ai/chat/conversations")
    assert response.status_code == 200
    rows = response.json()["conversations"]
    assert [row["id"] for row in rows] == [older, newer]
    assert rows[0]["title"] == "First question about HW"
    assert rows[0]["message_count"] == 3
    assert rows[1]["title"] == "Second"
    assert rows[1]["message_count"] == 4
    assert datetime.fromisoformat(rows[0]["updated_at"]) == START + timedelta(hours=2)
    assert set(rows[0]) == {"id", "title", "updated_at", "message_count"}


def test_list_uses_one_query_and_caps_results(context):
    db, _app = context
    for index in range(55):
        add_conversation(db, [("user", f"Question {index}")], minutes=index)
    statements = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(db.get_bind(), "before_cursor_execute", listener)
    try:
        rows = list_conversations(db)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", listener)
    assert len(statements) == 1
    assert len(rows) == 50
    assert rows[0]["title"] == "Question 54"


@pytest.mark.asyncio
async def test_delete_removes_messages_and_confirmations(context):
    db, app = context
    doomed = add_conversation(db, [("user", "Delete me"), ("assistant", "Proposal")], minutes=0)
    kept = add_conversation(db, [("user", "Keep me")], minutes=5)
    db.add(AIToolConfirmation(id=str(uuid4()), conversation_id=doomed, tool_name="ignore_task",
                              arguments_json={"task_id": 1}, summary="Ignore task"))
    db.add(AIToolConfirmation(id=str(uuid4()), conversation_id=kept, tool_name="ignore_task",
                              arguments_json={"task_id": 2}, summary="Ignore task"))
    db.commit()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.delete(f"/api/ai/chat/conversations/{doomed}")
        assert response.status_code == 204
        assert response.content == b""
        assert (await client.get(f"/api/ai/chat/conversations/{doomed}")).status_code == 404
        listed = (await client.get("/api/ai/chat/conversations")).json()["conversations"]
    assert [row["id"] for row in listed] == [kept]
    db.expire_all()
    assert db.get(ChatConversation, doomed) is None
    assert db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.conversation_id == doomed)) == 0
    assert db.scalar(select(func.count()).select_from(AIToolConfirmation).where(AIToolConfirmation.conversation_id == doomed)) == 0
    assert db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.conversation_id == kept)) == 1
    assert db.scalar(select(func.count()).select_from(AIToolConfirmation).where(AIToolConfirmation.conversation_id == kept)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("conversation_id", [str(uuid4()), "not-a-uuid"])
async def test_delete_unknown_or_invalid_conversation_is_404(context, conversation_id):
    _db, app = context
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.delete(f"/api/ai/chat/conversations/{conversation_id}")
    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "CONVERSATION_NOT_FOUND", "message": "Conversation not found"}}
