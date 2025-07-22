import httpx
from fastapi import APIRouter, HTTPException
from typing import List, Optional

# 다른 폴더에 있는 모듈들을 가져오기
from models.news_model import NewsArticle
from services.news_service import fetch_naver_news

# APIRouter 인스턴스 생성
router = APIRouter(
    prefix="/news",  # 이 라우터의 모든 경로는 '/news'로 시작
    tags=["News"]     # FastAPI 문서에서 'News' 태그로 그룹화
)

@router.get(
    "/{code}/{part}",
    response_model=List[NewsArticle],
    summary="언론사 및 카테고리별 뉴스 조회"
)
async def get_news_route(
    code: str,
    part: str,
    before: Optional[str] = None
):
    """
    지정된 언론사(code)와 카테고리(part)의 뉴스를 크롤링합니다.

    - **code**: 언론사 코드 (예: '052' for YTN)
    - **part**: 뉴스 카테고리 (예: 'Politics')
    - **before**: (선택) 특정 시점 이전의 뉴스를 조회하기 위한 값
    """
    try:
        # 서비스 계층의 함수를 호출하여 데이터를 가져옴
        articles = await fetch_naver_news(code, part, before)
        return articles
    except httpx.RequestError as exc:
        # 네트워크 연결 관련 오류 처리
        raise HTTPException(status_code=503, detail=f"외부 서비스(네이버) 요청 실패: {exc}")
    except httpx.HTTPStatusError as exc:
        # 네이버 서버가 4xx 또는 5xx 오류를 반환했을 때 처리
        raise HTTPException(status_code=exc.response.status_code, detail=f"외부 서비스(네이버) 오류: {exc.response.text}")