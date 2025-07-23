from fastapi import APIRouter, HTTPException
from typing import List
from models.news_model import HeadlineArticle
from services.news_service import scrape_section_headlines

router = APIRouter(
    prefix="/scrape",
    tags=["Scraping"]
)

@router.get(
    "/section/{section_id}",
    response_model=List[HeadlineArticle],
    summary="네이버 뉴스 섹션 헤드라인 스크레이핑"
)
async def get_scraped_headlines(section_id: str):
    """
    네이버 뉴스 섹션 페이지를 스크레이핑하여 헤드라인 기사의 제목, 링크, 이미지 URL을 반환합니다.

    - **section_id**: 뉴스 섹션 ID (예: 100=정치, 101=경제, 102=사회)
    """
    try:
        headlines = await scrape_section_headlines(section_id)
        return headlines
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"스크레이핑 중 오류 발생: {e}")