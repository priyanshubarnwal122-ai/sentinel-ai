"""
SentinelAI — API Monitoring & Incident Management Platform.

Application entry point. Responsibilities:
- Creates all database tables on startup (development mode).
- Registers all API routers with their prefix/tag configuration.
- Exposes a root health-check endpoint.

For production, table creation should be handled by Alembic migrations,
not ``Base.metadata.create_all``. The call here is kept for local development
convenience.
"""
from fastapi import FastAPI

from app.database import Base, engine
from app.routers import auth, monitors, users

# ---------------------------------------------------------------------------
# Create all tables (dev convenience — replace with Alembic in production)
# ---------------------------------------------------------------------------
Base.metadata.create_all(bind=engine)

# ---------------------------------------------------------------------------
# Application instance
# ---------------------------------------------------------------------------
app = FastAPI(
    title="SentinelAI",
    description=(
        "API Monitoring & Incident Management Platform. "
        "Monitor external endpoints, track uptime, and manage incidents."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(monitors.router)


# ---------------------------------------------------------------------------
# Root health check
# ---------------------------------------------------------------------------
@app.get("/", tags=["Health"])
def root() -> dict:
    """Basic health check — confirms the application is running."""
    return {"status": "ok", "service": "SentinelAI"}
