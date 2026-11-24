import logging

logging.basicConfig(level=logging.INFO)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.router import router as auth_router
from app.classes.invite_router import router as invites_router
from app.classes.router import router as classes_router
from app.core.config import settings
from app.core.errors import register_error_handlers
from app.courses.router import router as courses_router
from app.schools.router import router as schools_router
from app.student.router import router as student_router

app = FastAPI(title="LearnSphere")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


register_error_handlers(app)

app.include_router(auth_router)
app.include_router(schools_router)
app.include_router(classes_router)
app.include_router(invites_router)
app.include_router(courses_router)
app.include_router(student_router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
