import ast
import operator
import os
import platform
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
import psutil

from app.database import list_notes, save_note

# Safe math operators for AST-based evaluation (avoids unsafe eval)
_ALLOWED_OPS: dict[type, Callable[..., Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPS:
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        return _ALLOWED_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPS:
        return _ALLOWED_OPS[type(node.op)](_safe_eval_node(node.operand))
    raise ValueError("Unsupported math expression")


def tool_get_server_status() -> dict[str, Any]:
    """Return live CPU, RAM, disk, and uptime statistics from the Linux VM."""
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    uptime_seconds = int(time.time() - psutil.boot_time())
    hours, rem = divmod(uptime_seconds, 3600)
    minutes, _ = divmod(rem, 60)
    return {
        "hostname": platform.node(),
        "os": f"{platform.system()} {platform.release()}",
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "cpu_cores": psutil.cpu_count(logical=True),
        "ram_used_mb": round(mem.used / (1024 * 1024), 1),
        "ram_total_mb": round(mem.total / (1024 * 1024), 1),
        "ram_percent": mem.percent,
        "disk_used_gb": round(disk.used / (1024**3), 2),
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "disk_percent": disk.percent,
        "uptime": f"{hours}h {minutes}m",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


def tool_calculate_math(expression: str) -> dict[str, Any]:
    """Safely evaluate a basic arithmetic expression."""
    cleaned = expression.strip().replace("^", "**")
    tree = ast.parse(cleaned, mode="eval")
    result = _safe_eval_node(tree.body)
    if result.is_integer():
        result_out: int | float = int(result)
    else:
        result_out = round(result, 6)
    return {"expression": expression, "result": result_out}


def tool_save_note(title: str, content: str) -> dict[str, Any]:
    """Persist a user note in PostgreSQL."""
    return save_note(title=title.strip()[:120], content=content.strip())


def tool_list_notes() -> dict[str, Any]:
    """Retrieve recent notes stored in PostgreSQL."""
    return {"notes": list_notes(limit=10)}


# Tool schemas in OpenAI/Groq function-calling format
OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_server_status",
            "description": "Check live CPU, RAM, disk usage, hostname, OS, and uptime of the cloud Linux VM.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_math",
            "description": "Safely evaluate an arithmetic math expression like '25 * 4 + 12' or '(100 / 5) ^ 2'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "Arithmetic expression to evaluate",
                    }
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_note",
            "description": "Save a short note into the PostgreSQL database.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short note title"},
                    "content": {"type": "string", "description": "Note body text"},
                },
                "required": ["title", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_notes",
            "description": "List the most recent notes saved in the PostgreSQL database.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

TOOL_DISPATCH: dict[str, Callable[..., dict[str, Any]]] = {
    "get_server_status": lambda args: tool_get_server_status(),
    "calculate_math": lambda args: tool_calculate_math(str(args.get("expression", ""))),
    "save_note": lambda args: tool_save_note(
        str(args.get("title", "Untitled Note")),
        str(args.get("content", "")),
    ),
    "list_notes": lambda args: tool_list_notes(),
}

SYSTEM_PROMPT = (
    "You are a concise cloud infrastructure Agentic AI assistant hosted on a Google Cloud Ubuntu VM. "
    "Use the available tools whenever a request asks about server health/status, math calculations, "
    "saving a note, or listing saved notes. Give clear, short answers."
)


def _call_groq(user_message: str) -> dict[str, Any]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    if not api_key:
        raise ValueError("GROQ_API_KEY is not configured in .env")

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    with httpx.Client(timeout=25.0) as client:
        resp = client.post(
            url,
            headers=headers,
            json={"model": model, "messages": messages, "tools": OPENAI_TOOLS, "tool_choice": "auto"},
        )
        resp.raise_for_status()
        assistant_msg = resp.json()["choices"][0]["message"]

        tool_calls = assistant_msg.get("tool_calls") or []
        if not tool_calls:
            return {
                "provider": "groq",
                "model": model,
                "tool_used": None,
                "tool_input": None,
                "tool_output": None,
                "response": assistant_msg.get("content", ""),
            }

        import json

        call = tool_calls[0]
        fn_name = call["function"]["name"]
        fn_args = json.loads(call["function"].get("arguments") or "{}")
        tool_result = TOOL_DISPATCH[fn_name](fn_args)

        messages.append(assistant_msg)
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call["id"],
                "name": fn_name,
                "content": json.dumps(tool_result),
            }
        )

        final_resp = client.post(url, headers=headers, json={"model": model, "messages": messages})
        final_resp.raise_for_status()
        final_text = final_resp.json()["choices"][0]["message"].get("content", "")

        return {
            "provider": "groq",
            "model": model,
            "tool_used": fn_name,
            "tool_input": fn_args,
            "tool_output": tool_result,
            "response": final_text,
        }


def _call_gemini(user_message: str) -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not configured in .env")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    function_declarations = [
        {
            "name": t["function"]["name"],
            "description": t["function"]["description"],
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    k: {"type": "STRING", "description": v.get("description", "")}
                    for k, v in t["function"]["parameters"]["properties"].items()
                },
                "required": t["function"]["parameters"]["required"],
            },
        }
        for t in OPENAI_TOOLS
    ]

    payload: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_message}]}],
        "tools": [{"function_declarations": function_declarations}],
    }

    with httpx.Client(timeout=25.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        parts = resp.json()["candidates"][0]["content"].get("parts", [])

        fn_call = next((p["functionCall"] for p in parts if "functionCall" in p), None)
        if not fn_call:
            text = "".join(p.get("text", "") for p in parts)
            return {
                "provider": "gemini",
                "model": model,
                "tool_used": None,
                "tool_input": None,
                "tool_output": None,
                "response": text,
            }

        fn_name = fn_call["name"]
        fn_args = fn_call.get("args") or {}
        tool_result = TOOL_DISPATCH[fn_name](fn_args)

        followup_payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [
                {"role": "user", "parts": [{"text": user_message}]},
                {"role": "model", "parts": [{"functionCall": fn_call}]},
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": fn_name,
                                "response": {"result": tool_result},
                            }
                        }
                    ],
                },
            ],
        }

        final_resp = client.post(url, json=followup_payload)
        final_resp.raise_for_status()
        final_parts = final_resp.json()["candidates"][0]["content"].get("parts", [])
        final_text = "".join(p.get("text", "") for p in final_parts)

        return {
            "provider": "gemini",
            "model": model,
            "tool_used": fn_name,
            "tool_input": fn_args,
            "tool_output": tool_result,
            "response": final_text,
        }


def run_agent(user_message: str) -> dict[str, Any]:
    """Dispatch the user instruction to the configured LLM provider with tool calling."""
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider == "groq":
        return _call_groq(user_message)
    return _call_gemini(user_message)
