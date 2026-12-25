"""Authenticated CRUD for what the character remembers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.api import require_session
from ..memory.store import CATEGORIES, MemoryStore

router = APIRouter(
    prefix="/api/memory", tags=["memory"], dependencies=[Depends(require_session)]
)


class MemoryCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    category: str = Field("fact", max_length=40)


class MemoryUpdate(BaseModel):
    content: str | None = Field(None, min_length=1, max_length=2000)
    category: str | None = Field(None, max_length=40)


class MemorySearch(BaseModel):
    query: str = Field("", max_length=2000)
    limit: int = Field(5, ge=1, le=100)


def get_store(request: Request) -> MemoryStore:
    store = getattr(request.app.state, "memory_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="persistent memory is disabled")
    return store


@router.get("", summary="List saved memories")
def list_memories(request: Request, limit: int = 200) -> list[dict]:
    return [m.as_dict() for m in get_store(request).list(limit=limit)]


@router.post("", summary="Save a memory", status_code=201)
def create_memory(payload: MemoryCreate, request: Request) -> dict:
    store = get_store(request)
    if payload.category not in CATEGORIES:
        raise HTTPException(status_code=422, detail="unknown category")
    memory = store.add(payload.content, payload.category)
    if memory is None:
        raise HTTPException(
            status_code=422, detail="refused to store content that looks sensitive"
        )
    return memory.as_dict()


@router.post("/search", summary="Find memories relevant to a query")
def search_memories(payload: MemorySearch, request: Request) -> list[dict]:
    return [
        m.as_dict()
        for m in get_store(request).search(payload.query, limit=payload.limit)
    ]


@router.get("/{memory_id}", summary="Inspect one memory")
def get_memory(memory_id: int, request: Request) -> dict:
    memory = get_store(request).get(memory_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="memory not found")
    return memory.as_dict()


@router.patch("/{memory_id}", summary="Update a memory")
def update_memory(memory_id: int, payload: MemoryUpdate, request: Request) -> dict:
    store = get_store(request)
    if payload.category is not None and payload.category not in CATEGORIES:
        raise HTTPException(status_code=422, detail="unknown category")
    memory = store.update(memory_id, content=payload.content, category=payload.category)
    if memory is None:
        if store.get(memory_id) is None:
            raise HTTPException(status_code=404, detail="memory not found")
        raise HTTPException(status_code=422, detail="update refused")
    return memory.as_dict()


@router.delete("/{memory_id}", summary="Delete a memory")
def delete_memory(memory_id: int, request: Request) -> dict:
    if not get_store(request).delete(memory_id):
        raise HTTPException(status_code=404, detail="memory not found")
    return {"status": "ok"}


__all__ = ["router", "get_store", "CATEGORIES"]
