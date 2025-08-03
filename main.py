from fastapi import FastAPI
from contextlib import asynccontextmanager
import os

# 라우터
from api.news_router import router as news_router
from api.scrape_router import router as scrape_router
from api.tasks_router import router as tasks_router

# DB
from db import connect_to_db, close_db_connection

# 스케쥴러 라우터
from api.news_router import (
    router as news_router,
    start_news_scheduler,
    stop_news_scheduler,
)


# --- DB 라이프 스팬 ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    애플리케이션의 시작과 종료 시점에 실행될 로직을 관리합니다.
    """
    print(f"DATABASE_URL: {os.getenv('DATABASE_URL', 'NOT SET')}")
    print(f"GEMINI_API_KEY: {os.getenv('GEMINI_API_KEY', 'NOT SET')}")
    # --- 애플리케이션 시작 시 ---
    await connect_to_db()
    start_news_scheduler()

    yield  # 애플리케이션이 실행되는 시점

    # --- 애플리케이션 종료 시 ---
    await close_db_connection()
    stop_news_scheduler()


app = FastAPI(
    title="News Crawler API",
    description="뉴스 크롤러 api 입니다.",
    version="0.0.2",
    lifespan=lifespan,
)

app.include_router(news_router, prefix="/api/v1")
app.include_router(scrape_router, prefix="/api/v1")
app.include_router(tasks_router, prefix="/api/v1")


@app.get("/")
async def root():
    return {"message": "뉴스 크롤러 API 입니다."}
