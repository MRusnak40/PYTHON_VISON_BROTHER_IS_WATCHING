"""Omezený kontrakt úkolů pro budoucího lokálního Codex agenta. Nic nespouští.

Stav je jen v paměti jednoho procesu; restart/reload jej zahodí.
Schválení eviduje souhlas s konkrétním návrhem, neaplikuje změny souborů.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
from secrets import compare_digest
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .camera_analysis import analysis_contract
from .codex_usage import UsageReport, record_usage, require_usage, usage_status


class BoundedTaskRoute(APIRoute):
    """Omezí tělo před JSON dekódováním, nejen velikost již vytvořeného modelu."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            if request.method == "POST":
                buffer = bytearray()
                async for chunk in request.stream():
                    if len(buffer) + len(chunk) > 1024 * 1024:
                        raise HTTPException(413, "Telo pozadavku presahuje 1 MiB.")
                    buffer.extend(chunk)
                body = bytes(buffer)

                async def receive():
                    return {"type": "http.request", "body": body, "more_body": False}

                request = Request(request.scope, receive=receive)
            return await handler(request)

        return bounded


router = APIRouter(prefix="/coding/tasks", tags=["Coding tasks"], route_class=BoundedTaskRoute)
bearer = HTTPBearer(auto_error=False)
PROJECT_ID = r"^[a-z0-9][a-z0-9_-]{0,63}$"
TaskStatus = Literal["queued", "in_progress", "awaiting_review", "approved", "rejected", "failed"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TaskCreate(StrictModel):
    project_id: str = Field(pattern=PROJECT_ID)
    prompt: str = Field(min_length=1, max_length=12000)

    @field_validator("prompt")
    @classmethod
    def require_prompt(cls, value):
        if not value.strip():
            raise ValueError("Prompt nesmi byt prazdny.")
        return value


class TaskResult(StrictModel):
    run_id: UUID
    outcome: Literal["completed", "failed"]
    summary: str = Field(min_length=1, max_length=8000)
    diff: str = Field(default="", max_length=120000)
    changed_files: tuple[str, ...] = Field(default=(), max_length=128)
    base_revision: str | None = Field(default=None, pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")

    @field_validator("changed_files")
    @classmethod
    def require_relative_files(cls, values):
        for value in values:
            path = PurePosixPath(value)
            if (not value or len(value) > 240 or path.is_absolute()
                    or "\\" in value or ":" in value or "\x00" in value
                    or any(part in ("", ".", "..") for part in value.split("/"))
                    or path.parts[0] in (".git", ".codex", ".aws")):
                raise ValueError("Zmenene soubory musi byt relativni cesty uvnitr povoleneho projektu.")
        if len(set(values)) != len(values):
            raise ValueError("Zmenene soubory se nesmi opakovat.")
        return values

    @model_validator(mode="after")
    def require_diff_metadata(self):
        if bool(self.diff.strip()) != bool(self.changed_files):
            raise ValueError("Diff a seznam zmenenych souboru musi byt dodane spolecne.")
        if self.diff.strip() and self.base_revision is None:
            raise ValueError("Navrh zmen musi obsahovat vychozi Git revizi.")
        return self


class TaskDecision(StrictModel):
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approve", "reject"]


class TaskSummary(StrictModel):
    id: UUID
    project_id: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime


class CodingTask(TaskSummary):
    prompt: str
    run_id: UUID | None = None
    result: TaskResult | None = None
    result_sha256: str | None = None
    decided_at: datetime | None = None


# Bez nové databáze/služby. Zámek chrání atomické claim/result/decision v jednom procesu.
tasks: dict[UUID, CodingTask] = {}
tasks_lock = Lock()
MAX_TASKS = 100


def _configuration():
    owner = os.environ.get("CODING_API_OWNER_TOKEN", "")
    agent = os.environ.get("CODING_API_AGENT_TOKEN", "")
    try:
        projects = json.loads(os.environ.get("CODING_API_PROJECTS", "[]"))
        if (not isinstance(projects, list) or not projects
                or any(not isinstance(item, str) or not re.fullmatch(PROJECT_ID, item) for item in projects)
                or len(owner) < 32 or len(agent) < 32
                or compare_digest(owner.encode(), agent.encode())):
            raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(503, "Coding API neni bezpecne nakonfigurovane.") from None
    return owner, agent, frozenset(projects)


def _principal(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    owner, agent, _ = _configuration()
    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials.encode()
        if compare_digest(token, owner.encode()):
            return "owner"
        if compare_digest(token, agent.encode()):
            return "agent"
    raise HTTPException(401, "Je vyzadovana platna autentizace.", headers={"WWW-Authenticate": "Bearer"})


def _owner(role: Annotated[str, Depends(_principal)]):
    if role != "owner":
        raise HTTPException(403, "Tuto operaci smi provest pouze vlastnik.")


def _agent(role: Annotated[str, Depends(_principal)]):
    if role != "agent":
        raise HTTPException(403, "Tuto operaci smi provest pouze lokalni agent.")


usage_router = APIRouter(prefix="/coding", tags=["Codex usage"], route_class=BoundedTaskRoute)


@usage_router.get("/usage", dependencies=[Depends(_principal)])
def get_usage():
    return usage_status()


@usage_router.post("/usage", dependencies=[Depends(_agent)])
def update_usage(payload: UsageReport):
    return record_usage(payload)


@usage_router.get("/camera-analysis-contract", dependencies=[Depends(_agent), Depends(require_usage)])
def get_camera_analysis_contract():
    return analysis_contract()


def _get_task(task_id):
    # Volat pod tasks_lock; zrušení projektu v konfiguraci znepřístupní i jeho úkoly.
    task = tasks.get(task_id)
    if task is None or task.project_id not in _configuration()[2]:
        raise HTTPException(404, "Ukol nebyl nalezen.")
    return task


@router.post("", response_model=CodingTask, status_code=201,
             dependencies=[Depends(_owner), Depends(require_usage)])
def create_task(payload: TaskCreate):
    if payload.project_id not in _configuration()[2]:
        raise HTTPException(403, "Projekt neni povoleny.")
    now = datetime.now(timezone.utc)
    with tasks_lock:
        if len(tasks) >= MAX_TASKS:
            raise HTTPException(429, "Kapacita docasneho uloziste ukolu byla naplnena.")
        task = CodingTask(id=uuid4(), project_id=payload.project_id, prompt=payload.prompt,
                          status="queued", created_at=now, updated_at=now)
        tasks[task.id] = task
        return task


@router.get("", response_model=list[TaskSummary], dependencies=[Depends(_principal)])
def list_tasks(status: TaskStatus | None = None):
    projects = _configuration()[2]
    with tasks_lock:
        return [task for task in tasks.values()
                if task.project_id in projects and (status is None or task.status == status)]


@router.get("/{task_id}", response_model=CodingTask, dependencies=[Depends(_principal)])
def get_task(task_id: UUID):
    with tasks_lock:
        return _get_task(task_id)


@router.post("/{task_id}/claim", response_model=CodingTask,
             dependencies=[Depends(_agent), Depends(require_usage)])
def claim_task(task_id: UUID):
    with tasks_lock:
        task = _get_task(task_id)
        if task.status != "queued":
            raise HTTPException(409, "Ukol uz neni ve fronte.")
        updated = task.model_copy(update={"status": "in_progress", "run_id": uuid4(),
                                          "updated_at": datetime.now(timezone.utc)})
        tasks[task_id] = updated
        return updated


@router.post("/{task_id}/result", response_model=CodingTask, dependencies=[Depends(_agent)])
def submit_result(task_id: UUID, payload: TaskResult):
    canonical = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    with tasks_lock:
        task = _get_task(task_id)
        if task.run_id != payload.run_id:
            raise HTTPException(409, "Vysledek nepatri k tomuto prevzeti ukolu.")
        if task.result_sha256 == digest:
            return task  # Opakované doručení stejného výsledku nic nepřepíše.
        if task.status != "in_progress":
            raise HTTPException(409, "Vysledek uz nelze zmenit.")
        updated = task.model_copy(update={"status": "awaiting_review" if payload.outcome == "completed" else "failed",
                                          "result": payload, "result_sha256": digest,
                                          "updated_at": datetime.now(timezone.utc)})
        tasks[task_id] = updated
        return updated


@router.post("/{task_id}/decision", response_model=CodingTask, dependencies=[Depends(_owner)])
def decide_task(task_id: UUID, payload: TaskDecision):
    with tasks_lock:
        task = _get_task(task_id)
        if task.result_sha256 != payload.result_sha256:
            raise HTTPException(409, "Rozhodnuti neodpovida prohlizenemu vysledku.")
        status = "approved" if payload.decision == "approve" else "rejected"
        if task.status == status:
            return task
        if task.status != "awaiting_review":
            raise HTTPException(409, "Ukol neni pripraveny ke schvaleni.")
        now = datetime.now(timezone.utc)
        updated = task.model_copy(update={"status": status, "decided_at": now, "updated_at": now})
        tasks[task_id] = updated
        return updated
