import httpx
from fastapi import APIRouter, HTTPException
from typing import List, Optional
from models.news_model import NewsArticle
from services.news_service import fetch_and_save_naver_news
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
import asyncio

router = APIRouter(prefix="/news", tags=["News"])

# 전역 스케줄러 인스턴스
_scheduler = None

# 뉴스 소스 및 카테고리 정의 (3자리 문자열로 수정)
NEWS_SOURCES = [
    ("028", "한겨레", 0),
    ("032", "경향신문", 0),
    ("437", "JTBC", 1),
    ("001", "연합뉴스", 1),
    ("214", "MBC", 1),
    ("052", "YTN", 2),
    ("056", "KBS", 2),
    ("055", "SBS", 2),
    ("025", "중앙일보", 3),
    ("469", "한국일보", 3),
    ("023", "조선일보", 4),
    ("020", "동아일보", 4),
]

CATEGORIES = ["Politics", "Economy", "Society", "World"]

# 서버 URL 설정
BASE_URL = "http://localhost:8001/api/v1"


async def call_tasks_api(endpoint: str, method: str = "POST"):
    """Tasks 라우터의 API 호출 (타임아웃 개선)"""
    try:
        # 타임아웃을 엔드포인트별로 다르게 설정
        if endpoint == "generate-summary":
            timeout_seconds = 600.0  # 10분
        elif endpoint == "synthesize-perspectives":
            timeout_seconds = 900.0  # 15분 (더 오래 걸릴 수 있음)
        else:
            timeout_seconds = 300.0  # 5분 (기본)

        print(f"[스케쥴러] {endpoint} API 호출 시작 (타임아웃: {timeout_seconds}초)")

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            if method.upper() == "POST":
                response = await client.post(f"{BASE_URL}/tasks/{endpoint}")
            else:
                response = await client.get(f"{BASE_URL}/tasks/{endpoint}")

            if response.status_code == 200:
                result = response.json()
                print(f"[성공] {endpoint} API 호출 성공")
                return result
            else:
                print(
                    f"[실패] {endpoint} API 호출 실패: {response.status_code} - {response.text}"
                )
                return None

    except httpx.TimeoutException:
        print(f"[오류] {endpoint} API 호출 타임아웃 ({timeout_seconds}초)")

        # 타임아웃이어도 백그라운드에서 실행 중일 수 있음
        if endpoint in ["generate-summary", "synthesize-perspectives"]:
            print(f"[알림] {endpoint}가 백그라운드에서 실행 중일 수 있습니다.")
            # 추가 대기 후 다음 단계 진행 신호 반환
            await asyncio.sleep(30)  # 30초 추가 대기
            return "timeout_but_continue"

        return None
    except Exception as e:
        print(f"[실패] {endpoint} API 호출 중 오류: {e}")
        return None


async def scheduled_news_parsing():
    """10분마다 실행되는 뉴스 파싱 및 후속 작업 함수"""
    print("=== 자동 뉴스 파싱 시작 ===")

    total_articles = 0
    successful_requests = 0
    failed_requests = 0

    # 1단계: 뉴스 파싱
    for source_code, source_name, group in NEWS_SOURCES:
        for category in CATEGORIES:
            try:
                print(f"파싱 중: {source_name}({source_code}) - {category}")

                # 각 카테고리를 1번씩 파싱
                for attempt in range(1):
                    try:
                        articles = await fetch_and_save_naver_news(
                            source_code, category
                        )
                        total_articles += len(articles)
                        successful_requests += 1
                        print(f"  시도 {attempt + 1}: {len(articles)}개 기사 수집")
                        await asyncio.sleep(1)

                    except Exception as e:
                        failed_requests += 1
                        print(f"  시도 {attempt + 1} 실패: {e}")
                        await asyncio.sleep(2)

                await asyncio.sleep(2)

            except Exception as e:
                print(
                    f"[오류] {source_name}({source_code}) - {category} 전체 실패: {e}"
                )
                continue

    print(f"=== 뉴스 파싱 완료 ===")
    print(
        f"[알림] 총 {total_articles}개 기사 수집 (성공: {successful_requests}, 실패: {failed_requests})"
    )

    # 2단계: 요약 생성 (generate-summary)
    print("=== 2단계: 요약 생성 시작 ===")
    summary_result = await call_tasks_api("generate-summary", "POST")

    # 결과에 따른 처리
    if summary_result is not None and summary_result != "timeout_but_continue":
        print("[성공] 2단계 완료: 요약 생성 성공")
        print(f"요약 결과: {summary_result}")
        proceed_to_next = True
    elif summary_result == "timeout_but_continue":
        print(
            "[오류] 2단계 타임아웃: 하지만 백그라운드 실행 중으로 추정하여 다음 단계 진행"
        )
        proceed_to_next = True
    else:
        print("[실패] 2단계 실패: 요약 생성 실패")
        proceed_to_next = False

    if proceed_to_next:
        # 3단계 실행 전 대기 (generate-summary 완료 대기)
        if summary_result == "timeout_but_continue":
            print("[스케쥴러] generate-summary 완료 대기 중... (2분)")
            await asyncio.sleep(120)  # 2분 대기
        else:
            print("[스케쥴러] 잠시 대기 후 3단계 실행...")
            await asyncio.sleep(30)  # 30초 대기

        # 3단계: 다각적 관점 요약 생성
        print("=== 3단계: 다각적 관점 요약 생성 시작 ===")
        synthesis_result = await call_tasks_api("synthesize-perspectives", "POST")

        if synthesis_result is not None and synthesis_result != "timeout_but_continue":
            print("[성공] 3단계 완료: 다각적 관점 요약 생성 성공")
            print(f"관점 요약 결과: {synthesis_result}")
            print("[완료] 전체 파이프라인 완료!")
        elif synthesis_result == "timeout_but_continue":
            print("[알림] 3단계 타임아웃: 백그라운드에서 실행 중")
            print("[완료] 파이프라인 완료 (3단계 백그라운드 실행 중)")
        else:
            print("[실패] 3단계 실패: 다각적 관점 요약 생성 실패")
            print("[알림] 2단계는 완료되었으나 3단계 실패")
    else:
        print("[알림] 2단계 실패로 3단계 건너뜀")
    print("[완료] 모든 파이프라인 완료")


def get_scheduler():
    """스케줄러 인스턴스 반환 (싱글톤 패턴)"""
    global _scheduler
    if _scheduler is None:
        try:
            _scheduler = AsyncIOScheduler()
        except Exception as e:
            print(f"스케줄러 초기화 오류: {e}")
            return None
    return _scheduler


def start_news_scheduler():
    """뉴스 스케줄러 시작"""
    scheduler = get_scheduler()

    # 기존 job이 있다면 제거
    if scheduler.get_job("auto_news_pipeline"):
        scheduler.remove_job("auto_news_pipeline")

    # 새 job 추가
    scheduler.add_job(
        scheduled_news_parsing,
        trigger=IntervalTrigger(minutes=30),
        id="auto_news_pipeline",
        replace_existing=True,
    )

    if not scheduler.running:
        scheduler.start()
        print("[스케쥴러] 뉴스 자동 파이프라인 스케줄러 시작됨 (30분 간격)")
        print("[알림] 실행 순서: 뉴스파싱 → 요약생성 → 관점요약생성")


def stop_news_scheduler():
    """뉴스 스케줄러 중지"""
    global _scheduler
    try:
        if _scheduler is not None and _scheduler.running:
            _scheduler.shutdown()
            _scheduler = None  # 스케줄러 인스턴스 초기화
            print("[알림] 뉴스 파이프라인 스케줄러 중지됨")
        else:
            print("[알림] 스케줄러가 실행 중이 아닙니다")
    except Exception as e:
        print(f"[오류] 스케줄러 중지 중 오류 발생: {e}")
        _scheduler = None  # 오류 발생시에도 초기화


# 기존 라우터 엔드포인트
@router.get(
    "/{code}/{part}",
    response_model=List[NewsArticle],
    summary="언론사 및 카테고리별 뉴스 조회 및 저장",
)
async def get_news_route(code: str, part: str, before: Optional[str] = None):
    try:
        articles = await fetch_and_save_naver_news(code, part, before)
        return articles
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503, detail=f"외부 서비스(네이버) 요청 실패: {exc}"
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=exc.response.status_code,
            detail=f"외부 서비스(네이버) 오류: {exc.response.text}",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 내부 오류 발생: {e}")


# 스케줄러 제어 엔드포인트들
@router.post("/scheduler/start")
async def start_scheduler_endpoint():
    """스케줄러 시작"""
    try:
        start_news_scheduler()
        return {"message": "뉴스 파이프라인 스케줄러가 시작되었습니다"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"스케줄러 시작 실패: {e}")


@router.post("/scheduler/stop")
async def stop_scheduler_endpoint():
    """스케줄러 중지"""
    try:
        stop_news_scheduler()
        return {"message": "뉴스 파이프라인 스케줄러가 중지되었습니다"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"스케줄러 중지 실패: {e}")


@router.get("/scheduler/status")
async def get_scheduler_status():
    """스케줄러 상태 확인"""
    scheduler = get_scheduler()
    jobs = scheduler.get_jobs()
    return {
        "scheduler_running": scheduler.running if scheduler else False,
        "jobs_count": len(jobs) if jobs else 0,
        "jobs": (
            [{"id": job.id, "next_run": str(job.next_run_time)} for job in jobs]
            if jobs
            else []
        ),
    }


@router.post("/pipeline/run-now")
async def run_pipeline_now():
    """전체 파이프라인을 즉시 실행 (테스트용)"""
    try:
        await scheduled_news_parsing()
        return {"message": "전체 파이프라인 실행 완료"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"파이프라인 실행 중 오류: {e}")


@router.post("/news-only/run-now")
async def run_news_parsing_only():
    """뉴스 파싱만 즉시 실행 (테스트용)"""
    try:
        print("=== 뉴스 파싱만 실행 ===")
        total_articles = 0
        success_count = 0
        error_count = 0

        for source_code, source_name, group in NEWS_SOURCES:
            for category in CATEGORIES:
                print(f"📰 처리 중: {source_name}({source_code}) - {category}")

                try:
                    for attempt in range(1):
                        try:
                            print(f"  🔄 시도 {attempt + 1}")
                            # 🔥 수정: category.lower() → category (대문자 그대로)
                            articles = await fetch_and_save_naver_news(
                                source_code, category
                            )

                            article_count = len(articles) if articles else 0
                            total_articles += article_count
                            success_count += 1

                            print(
                                f"  ✅ 시도 {attempt + 1}: {article_count}개 기사 수집"
                            )
                            await asyncio.sleep(1)

                        except Exception as e:
                            error_count += 1
                            print(f"  ❌ 시도 {attempt + 1} 실패: {e}")
                            await asyncio.sleep(2)

                    await asyncio.sleep(2)

                except Exception as e:
                    print(
                        f"❌ {source_name}({source_code}) - {category} 전체 실패: {e}"
                    )
                    error_count += 1
                    continue

        result = {
            "message": f"뉴스 파싱 완료: {total_articles}개 기사 수집",
            "total_articles": total_articles,
            "success_count": success_count,
            "error_count": error_count,
        }

        print(f"📊 최종 결과: {result}")
        return result

    except Exception as e:
        import traceback

        print(f"❌ 전체 오류: {e}")
        print(f"상세 오류: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"뉴스 파싱 중 오류: {e}")


# 별도 엔드포인트로 테스트
@router.post("/debug/test-service")
async def test_service_directly_post():
    try:
        print("🔍 서비스 함수 직접 테스트 (POST)")
        articles = await fetch_and_save_naver_news("028", "Politics")
        return {
            "success": True,
            "count": len(articles) if articles else 0,
            "articles": articles[:3] if articles else [],
            "type": str(type(articles)),
        }
    except Exception as e:
        import traceback

        return {"success": False, "error": str(e), "traceback": traceback.format_exc()}


@router.post("/debug/simple-synthesis-test")
async def simple_synthesis_test():
    """가장 간단한 synthesis 테스트"""
    print("🔍 간단한 synthesis 테스트 시작")

    try:
        result = await call_tasks_api("synthesize-perspectives", "POST")
        return {
            "test_completed": True,
            "result": result,
            "result_type": str(type(result)),
        }
    except Exception as e:
        import traceback

        return {
            "test_completed": False,
            "error": str(e),
            "traceback": traceback.format_exc(),
        }


async def call_tasks_api_debug(endpoint: str, method: str = "POST"):
    """디버깅용 API 호출"""
    try:
        print(f"[DEBUG] {endpoint} 호출 시작")

        # 매우 짧은 타임아웃으로 테스트
        timeout_seconds = 60.0  # 1분만

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            print(f"[DEBUG] 클라이언트 생성됨")

            url = f"{BASE_URL}/tasks/{endpoint}"
            print(f"[DEBUG] URL: {url}")

            if method.upper() == "POST":
                print(f"[DEBUG] POST 요청 전송 중...")
                response = await client.post(url)
            else:
                response = await client.get(url)

            print(f"[DEBUG] 응답 받음: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                print(f"[DEBUG] 성공: {len(str(result))} 글자")
                return result
            else:
                print(f"[DEBUG] 실패: {response.text[:100]}...")
                return None

    except Exception as e:
        print(f"[DEBUG] 예외: {e}")
        return None
