import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.logging import configure_logging
from app.modules.interview.router import resume_unfinished_reports
from app.modules.interview.router import router as interview_router
from app.modules.knowledge.router import resume_unfinished_processing
from app.modules.knowledge.router import router as knowledge_router
from app.modules.resume.router import resume_unfinished_analyses
from app.modules.resume.router import router as resume_router
from app.modules.voice.router import router as voice_router

configure_logging()
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting %s (env=%s)", settings.app_name, settings.app_env)
    resume_unfinished_processing()
    resume_unfinished_analyses()
    resume_unfinished_reports()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check():
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "status": "healthy",
            "app": settings.app_name,
            "env": settings.app_env,
        },
    }


app.include_router(resume_router, prefix="/api/resumes", tags=["resumes"])
app.include_router(interview_router, prefix="/api/interviews", tags=["interviews"])
app.include_router(voice_router, prefix="/api", tags=["voice"])
app.include_router(knowledge_router, prefix="/api", tags=["knowledge"])


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.status_code,
            "message": str(exc.detail),
            "data": None,
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    # Internal error details help while developing but must not leak to users elsewhere.
    message = f"Server error: {exc}" if settings.is_development else "服务器内部错误，请稍后重试"
    return JSONResponse(
        status_code=500,
        content={
            "code": 500,
            "message": message,
            "data": None,
        },
    )
