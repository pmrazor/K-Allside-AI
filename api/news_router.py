import httpx
from fastapi import APIRouter, HTTPException
from typing import List, Optional
from models.news_model import NewsArticle
from services.news_service import fetch_and_save_naver_news

router = APIRouter(
    prefix="/news",
    tags=["News"]
)

@router.get(
    "/{code}/{part}",
    response_model=List[NewsArticle],
    summary="언론사 및 카테고리별 뉴스 조회 및 저장"
)
async def get_news_route(code: str, part: str, before: Optional[str] = None):
    try:
        # 이름이 변경된 서비스 함수를 호출
        articles = await fetch_and_save_naver_news(code, part, before)
        return articles
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"외부 서비스(네이버) 요청 실패: {exc}")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=f"외부 서비스(네이버) 오류: {exc.response.text}")
    except Exception as e:
        # DB 관련 또는 기타 예외 처리
        raise HTTPException(status_code=500, detail=f"서버 내부 오류 발생: {e}")