from fastapi import FastAPI
from api.news_router import router as news_router

app = FastAPI(
    title="News Crawler API",
    description="테스트.",
    version="0.0.1"
)

app.include_router(news_router, prefix="/api/v1")

@app.get("/")
async def root():
    return {"message": "Hello World"}
