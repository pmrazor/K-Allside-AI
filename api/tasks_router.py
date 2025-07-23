from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Dict, List
from services.news_service import get_candidate_articles, generate_summary_with_gemini, save_summary_to_db, process_synthesis_tasks
from models.news_model import GeminiSummaryResponse

router = APIRouter(
    prefix="/tasks",
    tags=["Background Tasks"]
)

# @router.post(
#     "/find-related-news",
#     summary="주제별 연관 기사 검색 및 처리 (AI)",
#     response_model=Dict[int, List[int]]
# )
# async def run_find_related_news_task():
#     """
#     'READY' 상태인 모든 헤드라인 주제에 대해,
#     DB에 있는 최신 기사들 중 내용상 연관된 기사를 AI로 찾아냅니다.
#     작업이 완료된 주제는 'PROCESSED' 상태로 변경됩니다.
#     """
#     try:
#         # 서비스 계층의 메인 함수를 호출하여 모든 로직을 수행
#         related_articles_map = await process_and_find_related_news()
#         return related_articles_map
#     except Exception as e:
#         # 서비스 로직에서 발생한 모든 예외를 처리
#         raise HTTPException(status_code=500, detail=f"작업 처리 중 오류 발생: {str(e)}")
#
# @router.get(
#     "/cluster-recent-news",
#     summary="최신 기사 클러스터링 및 주제 생성 (AI)",
#     response_model=GeminiSummaryResponse
# )
#
# async def run_cluster_recent_news_task():
#     """
#     DB에 저장된 모든 언론사의 최신 기사들을 종합하여,
#     AI가 비슷한 내용끼리 그룹화하고 각 그룹의 대표 주제를 생성하여 반환합니다.
#     """
#     try:
#         # 1. DB에서 분석할 모든 최신 기사 가져오기
#         candidate_articles = await get_candidate_articles()
#         if not candidate_articles:
#             return {"grouped_headlines": []}
#
#         # 2. AI에게 클러스터링 및 주제 생성 요청
#         clustered_result = await cluster_articles_with_gemini(candidate_articles)
#         return clustered_result
#
#     except ValueError as e:
#         raise HTTPException(status_code=502, detail=str(e))
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"작업 처리 중 오류 발생: {str(e)}")

@router.post(
    "/generate-summary",
    summary="최신 기사 분석 및 주제별 요약 생성/저장",
)
async def run_generate_summary_task():
    """
    DB의 최신 기사들을 종합, AI로 주제별 요약을 생성하고 DB에 저장합니다.
    - 그룹별로 언론사당 1개의 대표 기사만 선정합니다.
    - 생성된 주제와 기사 연결 정보는 summary, summary_topic 테이블에 저장됩니다.
    """
    try:
        # 1. 분석 대상 기사 목록 가져오기
        candidate_articles = await get_candidate_articles()
        if not candidate_articles:
            return {"message": "분석할 최신 기사가 없습니다."}

        # 2. AI를 통해 요약 생성
        summary_data = await generate_summary_with_gemini(candidate_articles)
        if not summary_data.get("summaries"):
            return {"message": "AI가 요약을 생성하지 못했습니다.", "data": summary_data}

        # 3. 생성된 요약을 DB에 저장
        saved_count = await save_summary_to_db(summary_data)

        return {
            "message": f"요약 생성 및 저장 완료. 총 {saved_count}개의 주제가 처리되었습니다.",
            "data": summary_data
        }

    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"작업 처리 중 오류 발생: {str(e)}")

@router.post(
    "/synthesize-perspectives",
    summary="주제별 다각적 관점 요약 생성 및 저장"
)
async def run_synthesize_perspectives_task():
    """
    'READY' 상태인 모든 요약 주제에 대해, 관련 기사 본문을 모두 스크레이핑하고
    AI를 통해 보수/중도/진보적 관점의 요약을 생성하여 DB에 저장합니다.
    """
    try:
        result = await process_synthesis_tasks()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"작업 처리 중 오류 발생: {str(e)}")

