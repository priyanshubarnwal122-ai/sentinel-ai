from fastapi import FastAPI
from app.routers import users, monitors
from app.database import engine
from app import models
from app.database import engine, Base
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="API Monitor",
    description="A service to monitor external APIs",
    version="1.0.0"
)

app.include_router(users.router)
app.include_router(monitors.router)


@app.get("/")
def root():
    return {"message": "API Monitor is running"}
