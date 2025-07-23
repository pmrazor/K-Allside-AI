from fastapi import FastAPI
from contextlib import asynccontextmanager
# 라우터
from api.news_router import router as news_router
from api.scrape_router import router as scrape_router
from api.tasks_router import router as tasks_router
# DB
from db import connect_to_db, close_db_connection

# --- DB 라이프 스팬 ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    애플리케이션의 시작과 종료 시점에 실행될 로직을 관리합니다.
    """
    # --- 애플리케이션 시작 시 ---
    await connect_to_db()

    yield  # 애플리케이션이 실행되는 시점

    # --- 애플리케이션 종료 시 ---
    await close_db_connection()
app = FastAPI(
    title="News Crawler API",
    description="테스트.",
    version="0.0.1",
    lifespan=lifespan
)

app.include_router(news_router, prefix="/api/v1")
app.include_router(scrape_router, prefix="/api/v1")
app.include_router(tasks_router, prefix="/api/v1")

@app.get("/")
async def root():
    return {"message": "Hello World"}
