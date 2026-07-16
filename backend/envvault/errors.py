"""Shared Admin_API error helpers.

Implements the `get_or_404` helper referenced by design.md's "Error
Handling" section: every Admin_API resource lookup raises HTTP 404 with
`{"message": "..."}` through this one function, so the not-found error
shape is consistent across resource types (Req 1.6, 2.7, 3.9, 7.4, 7.9).
"""

from __future__ import annotations

from typing import TypeVar

from fastapi import HTTPException
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


def get_or_404(db_session: Session, model: type[ModelT], entity_id: str, message: str) -> ModelT:
    """Return the `model` row with primary key `entity_id`, or raise 404.

    Raises `HTTPException(404, detail={"message": message})` if no row
    with that primary key exists, so every Admin_API resource lookup
    produces the identical `{"message": "..."}` not-found shape.
    """

    entity = db_session.get(model, entity_id)
    if entity is None:
        raise HTTPException(status_code=404, detail={"message": message})
    return entity
