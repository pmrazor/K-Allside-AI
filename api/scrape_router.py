from fastapi import APIRouter, HTTPException
from typing import List
from models.news_model import HeadlineArticle, GeminiSummaryResponse
from services.news_service import scrape_section_headlines, summarize_headlines_with_gemini, save_summarized_headlines_to_db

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


@router.get(
    "/section/{section_id}/summarize",
    response_model=GeminiSummaryResponse,
    summary="네이버 뉴스 헤드라인 주제별 요약 (Gemini)"
)
async def get_summarized_headlines(section_id: str):
    """
    네이버 뉴스 헤드라인을 스크레이핑한 후, Gemini API를 통해 주제별로 그룹화하여 반환합니다.
    """
    try:
        # 1. 헤드라인 스크레이핑
        headlines = await scrape_section_headlines(section_id)
        if not headlines:
            return {"grouped_headlines": []}

        # 2. Gemini API로 요약 요청
        summary = await summarize_headlines_with_gemini(headlines)

        # 3. DB 저장
        if summary.get("grouped_headlines"):
            await save_summarized_headlines_to_db(summary)

        return summary

    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))  # AI 응답 오류
    except Exception as e:
        # httpx 오류, 스크레이핑 오류 등
        raise HTTPException(status_code=500, detail=f"요청 처리 중 오류 발생: {e}")