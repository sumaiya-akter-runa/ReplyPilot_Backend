from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from .config import settings
from .database import Base, SessionLocal, engine
from .routers import ai, auth, business, dashboard, faqs, leads, orders, products


@asynccontextmanager
async def lifespan(app: FastAPI):
    # MVP: create tables on startup. Switch to Alembic migrations before real customer data.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="ReplyPilot AI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"], allow_headers=["*"],
)

for r in (auth, business, products, faqs, leads, ai, orders, dashboard):
    app.include_router(r.router, prefix="/api")


@app.get("/health", tags=["0 - Health"])
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok", "ai_provider": settings.ai_provider}
