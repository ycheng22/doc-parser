"""The FastAPI app: uvicorn docparser.service.api:app."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from docparser.service import logs
from docparser.service.db import migrate
from docparser.service.limits import BodyLimit
from docparser.service.routes import router
from docparser.service.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    logs.setup("api")
    migrate()
    yield


app = FastAPI(title="doc-parser", version="0.6.0", lifespan=lifespan)
app.add_middleware(BodyLimit)  # inside CORS, so a refusal still carries the CORS headers
if get_settings().cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
app.include_router(router)
