"""User-defined document types (templates): classification label + extraction fields, no code needed."""

import re

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import record
from app.db import get_db
from app.intelligence.schemas import DOC_TYPES
from app.models import DocumentType
from app.schemas import DocumentTypeIn, DocumentTypeOut
from app.security.auth import require
from app.security.rbac import User

router = APIRouter(prefix="/api/document-types", tags=["document types"])


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60]


@router.get("", response_model=list[DocumentTypeOut])
def list_types(db: Session = Depends(get_db), _: User = Depends(require("documents:read"))):
    return db.scalars(select(DocumentType).order_by(DocumentType.name)).all()


@router.get("/builtin")
def builtin(_: User = Depends(require("documents:read"))):
    return DOC_TYPES


@router.post("", response_model=DocumentTypeOut, status_code=201)
def create_type(body: DocumentTypeIn, db: Session = Depends(get_db), user: User = Depends(require("doctypes:manage"))):
    key = slugify(body.name)
    if not key or key in DOC_TYPES:
        raise HTTPException(422, f"'{body.name}' clashes with a built-in type; choose another name")
    if db.scalar(select(DocumentType.id).where(DocumentType.key == key)):
        raise HTTPException(409, "A document type with this name already exists")
    t = DocumentType(key=key, name=body.name.strip(), description=body.description, keywords=[k.strip() for k in body.keywords if k.strip()],
                     fields=[f.model_dump() for f in body.fields], enabled=body.enabled, created_by=user.username)
    db.add(t)
    db.commit()
    record(db, user, "doctype.create", key, {"fields": [f.name for f in body.fields]})
    return t


@router.put("/{type_id}", response_model=DocumentTypeOut)
def update_type(type_id: str, body: DocumentTypeIn, db: Session = Depends(get_db), user: User = Depends(require("doctypes:manage"))):
    t = db.get(DocumentType, type_id)
    if t is None:
        raise HTTPException(404, "Document type not found")
    t.name, t.description, t.enabled = body.name.strip(), body.description, body.enabled
    t.keywords = [k.strip() for k in body.keywords if k.strip()]
    t.fields = [f.model_dump() for f in body.fields]
    db.commit()
    record(db, user, "doctype.update", t.key)
    return t


@router.delete("/{type_id}", status_code=204)
def delete_type(type_id: str, db: Session = Depends(get_db), user: User = Depends(require("doctypes:manage"))):
    t = db.get(DocumentType, type_id)
    if t is None:
        raise HTTPException(404, "Document type not found")
    db.delete(t)
    db.commit()
    record(db, user, "doctype.delete", t.key)
    return Response(status_code=204)
