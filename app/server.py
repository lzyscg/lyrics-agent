"""Local-only FastAPI surface and SSE replay."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .config import public_role_config
from .orchestrator import CaseManager
from .portable_config import PortableModelOverride
from .provenance import LITE_ROOT


def validate_bind_host(host: str) -> str:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Pi Swimlane Lite 只允许绑定 loopback")
    return host


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentRoleInput(StrictInput):
    model: str = Field(min_length=3)
    thinking: str = Field(min_length=2)


class AgentConfigInput(StrictInput):
    supervisor: AgentRoleInput
    generator: AgentRoleInput
    reviewer: AgentRoleInput


class CaseInput(StrictInput):
    reference_lyrics: str = Field(min_length=1)
    golden_line: str = Field(min_length=1)
    style: str = "山歌民歌"
    requirements: str = ""
    forbidden_words: str = ""
    max_repairs: int = 3
    agent_config: AgentConfigInput | None = None


class TemplateCaseInput(StrictInput):
    template_id: str = Field(min_length=1)
    template_version: str | None = None
    inputs: dict[str, object]
    max_repairs: int = 3
    agent_config: AgentConfigInput | None = None


class ContinueInput(BaseModel):
    target: str
    instruction: str = Field(min_length=1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_bind_host(os.environ.get("PI_SWIMLANE_HOST", "127.0.0.1"))
    app.state.manager = CaseManager(
        os.environ.get("PI_SWIMLANE_DATA_DIR"),
        model_override=PortableModelOverride.from_environ(os.environ),
    )
    await app.state.manager.recover_orphans()
    yield


app = FastAPI(title="Pi Song Swimlane Lite", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=LITE_ROOT / "static"), name="static")


def manager(request: Request) -> CaseManager:
    return request.app.state.manager


def _require_instance_token(provided: str | None) -> None:
    expected = os.environ.get("PI_INSTANCE_TOKEN", "")
    if not expected or not provided or not secrets.compare_digest(expected, provided):
        # Keep the endpoint indistinguishable from an absent route and never
        # reflect the provided/expected secret.
        raise HTTPException(404, "Not Found")


@app.get("/api/health")
async def health(request: Request):
    mgr = manager(request)
    provenance = mgr.provenance
    return {
        "ok": True,
        "app_id": "pi-song-swimlane-lite",
        "pi_version": provenance["pi_version"],
        "git_commit": provenance["git_commit"],
        "portable": bool(provenance.get("portable", False)),
        "release_version": provenance.get("release_version"),
        "instance_id": os.environ.get("PI_INSTANCE_ID"),
    }


@app.post("/api/runtime/drain")
async def begin_runtime_drain(
    request: Request,
    instance_token: str | None = Header(default=None, alias="X-Pi-Instance-Token"),
):
    _require_instance_token(instance_token)
    running = await manager(request).begin_drain()
    return {"running_case_ids": running}


@app.post("/api/runtime/cancel-drain")
async def cancel_runtime_drain(
    request: Request,
    instance_token: str | None = Header(default=None, alias="X-Pi-Instance-Token"),
):
    _require_instance_token(instance_token)
    await manager(request).cancel_drain()
    return {"accepting_cases": True}


@app.get("/api/cases")
async def recent_cases(request: Request):
    return manager(request).recent()


@app.get("/api/models")
async def models(request: Request):
    mgr = manager(request)
    try:
        catalog = await asyncio.to_thread(mgr.model_catalog.snapshot)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Pi 模型目录不可用") from exc
    override = mgr.model_override
    if override is not None:
        matching = next(
            (
                item
                for item in catalog.get("models", [])
                if isinstance(item, dict) and item.get("model_id") == override.model_id
            ),
            None,
        )
        if (
            matching is None
            or not matching.get("configured")
            or not matching.get("thinking")
        ):
            raise HTTPException(503, "便携包配置的模型当前不可用")
        return {
            "models": [matching],
            "configured_providers": ["opencode"],
            "thinking_levels": catalog.get("thinking_levels", []),
            "defaults": override.selection(mgr.profile.roles),
            "selection_locked": True,
            "portable_config": override.public(),
        }
    return {
        **catalog,
        "defaults": public_role_config(mgr.profile.roles),
        "selection_locked": False,
        "portable_config": {"enabled": False},
    }


@app.get("/api/templates")
async def templates(request: Request, include_development: bool = False):
    return manager(request).template_registry.public_catalog(
        include_development=include_development
    )


@app.get("/api/templates/{template_id}")
async def template_detail(template_id: str, request: Request):
    record = manager(request).template_registry.records.get(template_id)
    if record is None or record.status != "active":
        raise HTTPException(404, "模板不存在或未激活")
    return record.public()


@app.get("/api/templates/{template_id}/versions/{version}")
async def template_version(template_id: str, version: str, request: Request):
    record = manager(request).template_registry.records.get(template_id)
    item = record.versions.get(version) if record and record.status == "active" else None
    if item is None or item.status != "active":
        raise HTTPException(404, "模板版本不存在或未激活")
    return item.public_runtime_summary()


@app.post("/api/cases")
async def create_case(payload: CaseInput, request: Request):
    try:
        case = await manager(request).create_case(payload.model_dump())
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return case.public_state()


@app.post("/api/template-cases")
async def create_template_case(payload: TemplateCaseInput, request: Request):
    try:
        case = await manager(request).create_template_case(payload.model_dump())
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return case.public_state()


@app.get("/api/cases/{case_id}")
async def get_case(case_id: str, request: Request):
    case = manager(request).cases.get(case_id)
    if not case:
        raise HTTPException(404, "Case 不存在")
    return case.public_state()


@app.get("/api/cases/{case_id}/journal")
async def get_journal(case_id: str, request: Request):
    case = manager(request).cases.get(case_id)
    if not case:
        raise HTTPException(404, "Case 不存在")
    return case.journal.events


@app.get("/api/cases/{case_id}/events")
async def events(
    case_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int = 0,
):
    case = manager(request).cases.get(case_id)
    if not case:
        raise HTTPException(404, "Case 不存在")
    cursor = int(last_event_id or after or 0)

    async def stream():
        queue = case.journal.subscribe()
        try:
            for event in case.journal.replay_after(cursor):
                yield _sse(event)
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                    yield _sse(event)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                if await request.is_disconnected():
                    break
        finally:
            case.journal.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _sse(event: dict) -> str:
    return f"id: {event['event_id']}\nevent: journal\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/cases/{case_id}/stop")
async def stop(case_id: str, request: Request):
    try:
        stopped = await manager(request).stop_current(case_id)
    except KeyError as exc:
        raise HTTPException(404, "Case 不存在") from exc
    return {"stopped": stopped}


@app.post("/api/cases/{case_id}/cancel")
async def cancel(case_id: str, request: Request):
    try:
        await manager(request).cancel_case(case_id)
    except KeyError as exc:
        raise HTTPException(404, "Case 不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"cancelled": True}


@app.post("/api/cases/{case_id}/continue")
async def continue_case(case_id: str, payload: ContinueInput, request: Request):
    try:
        await manager(request).manual_continue(case_id, payload.target, payload.instruction)
    except KeyError as exc:
        raise HTTPException(404, "Case 不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"continued": True}


@app.get("/api/ph-cases")
async def ph_cases():
    fixture_path = LITE_ROOT / "fixtures" / "ph_cases.json"
    try:
        result = json.loads(fixture_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(500, "内置测试案例不可用") from exc
    if not isinstance(result, list) or not all(
        isinstance(item, dict)
        and all(isinstance(item.get(field), str) and item[field].strip() for field in ("id", "reference_lyrics", "golden_line", "style"))
        for item in result
    ):
        raise HTTPException(500, "内置测试案例格式无效")
    return result


def _index_file() -> FileResponse:
    return FileResponse(LITE_ROOT / "static" / "index.html")


@app.get("/")
@app.get("/tasks")
@app.get("/tasks/new")
@app.get("/cases/{case_id}")
@app.get("/templates")
@app.get("/templates/{template_id}")
async def ui_shell(case_id: str | None = None, template_id: str | None = None):
    return _index_file()
