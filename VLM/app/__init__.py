from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from app.routers import vlm

app = FastAPI(title="Sehhati AI Pipeline")

app.include_router(vlm.router)


@app.get("/")
async def root():
    return {"message": "Sehhati AI Pipeline is running"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/ping", response_class=PlainTextResponse)
async def ping():
    return "pong"
