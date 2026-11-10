from typing import Optional
import requests
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select

try:
    from .auth import require_current_user
    from .database import SessionLocal, Project, Paper
    from .services import search_openalex, search_scholarly_sources
except ImportError:
    from auth import require_current_user
    from database import SessionLocal, Project, Paper
    from services import search_openalex, search_scholarly_sources

app = FastAPI(title="ScholarScope API", version="0.1.0")

class ProjectCreate(BaseModel):
    name: str
    description: str = ""

class TheoryRequest(BaseModel):
    theory: str
    paper_ids: Optional[list[int]] = None

@app.get("/api/v1/health")
def health():
    return {"status": "ok", "app": "ScholarScope"}

@app.get("/api/v1/auth/me")
def current_user(user: dict = Depends(require_current_user)):
    return {"id": user["id"], "email": user.get("email")}

@app.get("/api/v1/projects")
def list_projects(user: dict = Depends(require_current_user)):
    db = SessionLocal()
    try:
        projects = db.scalars(select(Project).where(Project.owner_id == user["id"])).all()
        return [{"id": p.id, "name": p.name, "description": p.description} for p in projects]
    finally:
        db.close()

@app.post("/api/v1/projects", status_code=201)
def create_project(payload: ProjectCreate, user: dict = Depends(require_current_user)):
    db = SessionLocal()
    try:
        project = Project(owner_id=user["id"], name=payload.name.strip(), description=payload.description.strip())
        if not project.name:
            raise HTTPException(status_code=422, detail="Project name cannot be empty")
        db.add(project); db.commit(); db.refresh(project)
        return {"id": project.id, "name": project.name, "description": project.description}
    finally:
        db.close()

@app.get("/api/v1/papers/search")
def paper_search(query: str = Query(min_length=2), year_from: Optional[int] = None, year_to: Optional[int] = None):
    try:
        return search_openalex(query, year_from, year_to)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="OpenAlex is temporarily unavailable") from exc

@app.get("/api/v1/papers/search/federated")
def federated_paper_search(
    query: str = Query(min_length=2),
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
):
    results, errors, succeeded = search_scholarly_sources(
        query,
        ["OpenAlex", "Semantic Scholar"],
        year_from,
        year_to,
    )
    if not succeeded:
        raise HTTPException(status_code=502, detail=errors or ["No scholarly source was available"])
    return {"results": results, "sources": succeeded, "warnings": errors}
