from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.agent import run_agent  # noqa: E402
from app.database import get_history, init_db, list_notes, log_execution  # noqa: E402

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Cloud Agentic AI System",
    description="BSIT Part-IV System & Network Administration Assignment — Agentic AI hosted on Google Cloud.",
    version="1.0.0",
    lifespan=lifespan,
)


class AskRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=2000)


@app.get("/")
def serve_home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "cloud-agentic-ai"}


@app.post("/api/ask")
def ask_agent(payload: AskRequest):
    try:
        result = run_agent(payload.prompt.strip())
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc

    log_id = log_execution(
        user_prompt=payload.prompt.strip(),
        provider=result["provider"],
        model=result["model"],
        tool_used=result["tool_used"],
        tool_input=result["tool_input"],
        tool_output=result["tool_output"],
        agent_response=result["response"],
    )
    result["log_id"] = log_id
    return result


@app.get("/api/history")
def execution_history(limit: int = 20):
    safe_limit = max(1, min(limit, 100))
    return {"items": get_history(limit=safe_limit)}


@app.get("/api/notes")
def get_notes(limit: int = 20):
    safe_limit = max(1, min(limit, 100))
    return {"notes": list_notes(limit=safe_limit)}
