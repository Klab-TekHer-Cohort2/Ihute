"""Database-free FastAPI app for local assistant and classifier testing."""

from fastapi import FastAPI

from africastalking_routes import router as africastalking_router
from assistant_routes import router as assistant_router
from predict_routes import router as predict_router
from voice_routes import router as voice_router

app = FastAPI(title="IHUTE AI Services")
app.include_router(assistant_router)
app.include_router(africastalking_router)
app.include_router(predict_router)
app.include_router(voice_router)
