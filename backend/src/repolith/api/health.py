from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from repolith.db.models import Project
from repolith.db.session import engine


router = APIRouter()


@router.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with engine().connect() as connection:
            connection.execute(select(Project.id).limit(1))
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503,
            detail="Database or project schema unavailable",
            headers={"Cache-Control": "no-store"},
        ) from error

    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}
