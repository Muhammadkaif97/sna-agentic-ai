import json
import os
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor


def get_connection():
    """Open a PostgreSQL connection using environment variables."""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "agentic_db"),
        user=os.getenv("DB_USER", "agentic_user"),
        password=os.getenv("DB_PASSWORD", ""),
    )


def init_db() -> None:
    """Create required tables if they do not exist."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_logs (
                    id SERIAL PRIMARY KEY,
                    user_prompt TEXT NOT NULL,
                    provider VARCHAR(32) NOT NULL,
                    model VARCHAR(80) NOT NULL,
                    tool_used VARCHAR(80),
                    tool_input JSONB,
                    tool_output JSONB,
                    agent_response TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_notes (
                    id SERIAL PRIMARY KEY,
                    title VARCHAR(120) NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
                """
            )
        conn.commit()


def log_execution(
    user_prompt: str,
    provider: str,
    model: str,
    tool_used: str | None,
    tool_input: dict[str, Any] | None,
    tool_output: dict[str, Any] | None,
    agent_response: str,
) -> int:
    """Save an agent interaction and return its row ID."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_logs
                    (user_prompt, provider, model, tool_used, tool_input, tool_output, agent_response)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id;
                """,
                (
                    user_prompt,
                    provider,
                    model,
                    tool_used,
                    json.dumps(tool_input) if tool_input is not None else None,
                    json.dumps(tool_output) if tool_output is not None else None,
                    agent_response,
                ),
            )
            log_id = cur.fetchone()[0]
        conn.commit()
    return log_id


def get_history(limit: int = 20) -> list[dict[str, Any]]:
    """Return recent agent execution logs ordered newest first."""
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, user_prompt, provider, model, tool_used, tool_input,
                       tool_output, agent_response, created_at
                FROM agent_logs
                ORDER BY created_at DESC
                LIMIT %s;
                """,
                (limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        if r.get("created_at"):
            r["created_at"] = r["created_at"].isoformat()
    return rows


def save_note(title: str, content: str) -> dict[str, Any]:
    """Insert a note into agent_notes."""
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO agent_notes (title, content)
                VALUES (%s, %s)
                RETURNING id, title, content, created_at;
                """,
                (title, content),
            )
            row = dict(cur.fetchone())
        conn.commit()
    if row.get("created_at"):
        row["created_at"] = row["created_at"].isoformat()
    return row


def list_notes(limit: int = 10) -> list[dict[str, Any]]:
    """Fetch recent notes."""
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, title, content, created_at
                FROM agent_notes
                ORDER BY created_at DESC
                LIMIT %s;
                """,
                (limit,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        if r.get("created_at"):
            r["created_at"] = r["created_at"].isoformat()
    return rows
