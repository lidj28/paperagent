"""Research workspace. None of the routes call models or send data off-device."""

import sqlite3
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.services import research_interests as interests
from src.services import research_memory as research
from src.services.database import get_database
from src.services.reading_progress import history, progress

router = APIRouter(prefix="/api/research", tags=["research"])


class Bookmark(BaseModel):
    page: int = Field(strict=True, ge=1)
    finished: StrictBool | None = None


@router.get("/reading/{session_id}")
def get_progress(session_id: str):
    item = progress(get_database(), session_id)
    if not item:
        raise HTTPException(404, "PDF 会话不存在")
    return item


@router.put("/reading/{session_id}")
def save_progress(session_id: str, request: Bookmark):
    try:
        item = progress(get_database(), session_id, request.page, request.finished)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not item:
        raise HTTPException(404, "PDF 会话不存在")
    return item


@router.get("/history")
def reading_history(
    state: Literal["all", "reading", "read"] = "all",
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return history(get_database(), state, limit, offset)


@contextmanager
def _store(*, write=False):
    try:
        with get_database()._connect() as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
    except KeyError as exc:
        raise HTTPException(404, exc.args[0]) from exc
    except research.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ResearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Id = Annotated[str, StringConstraints(min_length=1, max_length=300)]
Term = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Body = Annotated[str, StringConstraints(max_length=4000)]
Kind = Literal["excerpt", "note", "question", "finding"]


class ProjectInput(ResearchInput):
    name: str = Field(min_length=1, max_length=80)
    question: str = Field("", max_length=500)
    keywords: list[Term] = Field(default_factory=list, max_length=20)
    active: StrictBool | None = None

    @field_validator("keywords")
    @classmethod
    def unique_terms(cls, terms):
        dedup = {}
        for term in terms:
            dedup.setdefault(term.casefold(), term)
        return list(dedup.values())


class FocusInput(ResearchInput):
    project_id: Id | None
    automatic: StrictBool = False

    @model_validator(mode="after")
    def one_mode(self):
        if self.automatic and self.project_id:
            raise ValueError("不能同时指定手动课题和自动方向")
        return self


class InterestOptions(ResearchInput):
    enabled: StrictBool | None = None
    ignore: str | None = Field(None, pattern="^[0-9a-f]{24}$")
    restore: StrictBool = False


class Highlight(ResearchInput):
    left: float = Field(ge=0, lt=1, strict=True)
    top: float = Field(ge=0, lt=1, strict=True)
    width: float = Field(gt=0, le=1, strict=True)
    height: float = Field(gt=0, le=1, strict=True)

    @model_validator(mode="after")
    def within_page(self):
        if self.left + self.width > 1.000001 or self.top + self.height > 1.000001:
            raise ValueError("选区超出页面")
        return self


class NewMemory(ResearchInput):
    project_id: Id
    kind: Kind
    paper_id: Id | None = None
    session_id: Id | None = None
    page: int | None = Field(None, ge=1, strict=True)
    quote: str = Field("", max_length=4000)
    rects: list[Highlight] = Field(default_factory=list, max_length=200)
    run_id: Id | None = None
    finding_id: Id | None = None
    body: Body = ""


class EditMemory(ResearchInput):
    body: Body | None = None
    resolved: StrictBool | None = None


@router.get("/projects")
def projects():
    with _store() as conn:
        items = research.projects(conn)
        enabled, recommend, _ = interests.options(conn)
        active = next((p["id"] for p in items if p["active"]), None)
        return {
            "projects": items,
            "active_project_id": active,
            "automatic": enabled and recommend and not active,
            "automatic_enabled": enabled,
        }


@router.post("/projects")
def create_project(request: ProjectInput):
    with _store(write=True) as conn:
        return {"project": research.save_project(conn, None, **request.model_dump())}


@router.put("/projects/{project_id}")
def edit_project(project_id: str, request: ProjectInput):
    with _store(write=True) as conn:
        return {"project": research.save_project(conn, project_id, **request.model_dump())}


@router.delete("/projects/{project_id}")
def delete_project(project_id: str):
    with _store(write=True) as conn:
        if not conn.execute("DELETE FROM research_projects WHERE id=?", (project_id,)).rowcount:
            raise HTTPException(404, "课题不存在")
        return {"success": True}


@router.put("/focus")
def choose_focus(request: FocusInput):
    with _store(write=True) as conn:
        if request.automatic and not interests.options(conn)[0]:
            raise research.Conflict("请先在我的研究中开启自动提炼")
        research.focus(conn, request.project_id)
        if request.project_id is None:
            conn.execute("UPDATE research_options SET recommend=? WHERE id=1", (request.automatic,))
        return {"active_project_id": request.project_id}


@router.get("/interests")
def get_interests():
    return interests.overview(get_database())


@router.put("/interests")
def configure_interests(request: InterestOptions):
    with _store(write=True) as conn:
        interests.update_options(conn, **request.model_dump())
    return {"success": True}


@router.delete("/interests/quick-ask")
def clear_selection_signals():
    with _store(write=True) as conn:
        count = conn.execute("DELETE FROM research_signals").rowcount
    return {"removed": count}


@router.get("/memories")
def list_memories(
    project_id: str,
    kind: Kind | None = None,
    search: str = Query("", max_length=120),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with _store() as conn:
        return research.memories(conn, project_id, kind, search.strip(), limit, offset)


@router.get("/memories/{memory_id}")
def get_memory(memory_id: str):
    with _store() as conn:
        return {"memory": research.get_memory(conn, memory_id)}


@router.post("/memories")
def add_memory(request: NewMemory):
    with _store(write=True) as conn:
        return {"memory": research.create_memory(conn, **request.model_dump())}


@router.patch("/memories/{memory_id}")
def edit_memory(memory_id: str, request: EditMemory):
    with _store(write=True) as conn:
        return {"memory": research.update_memory(conn, memory_id, **request.model_dump())}


@router.delete("/memories/{memory_id}")
def delete_memory(memory_id: str):
    with _store(write=True) as conn:
        if not conn.execute("DELETE FROM research_memories WHERE id=?", (memory_id,)).rowcount:
            raise HTTPException(404, "这条研究记录已不存在")
        return {"success": True}
