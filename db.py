import asyncpg
from config import settings
import sys

pool: asyncpg.Pool = None


async def connect_to_db():
    """애플리케이션 시작 시 DB 커넥션 풀 생성"""
    global pool
    try:
        pool = await asyncpg.create_pool(
            dsn=settings.database_url, min_size=1, max_size=10
        )
        print("[DB] DB 커넥션 풀 생성 완료.")
    except Exception as e:
        print(f"❌ DB 연결 실패: {e}")
        sys.exit(1)  # 연결 실패 시 프로그램 종료


async def close_db_connection():
    """애플리케이션 종료 시 DB 커넥션 풀 해제"""
    global pool
    if pool:
        await pool.close()
        print("[DB] DB 커넥션 풀 해제 완료.")


def get_db_pool() -> asyncpg.Pool:
    """
    생성된 DB 커넥션 풀을 반환하는 함수.
    pool이 아직 생성되지 않았다면 에러를 발생시킨다.
    """
    if pool is None:
        raise RuntimeError("데이터베이스 커넥션 풀이 초기화되지 않았습니다.")
    return pool
