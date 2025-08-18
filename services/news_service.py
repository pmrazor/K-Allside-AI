import httpx
import json
import asyncio
from datetime import datetime
from typing import List, Optional, Dict, Any
from db import get_db_pool
from bs4 import BeautifulSoup
import google.generativeai as genai
from config import settings

# --- 카테고리 정보를 메모리에 캐싱하여 DB 조회를 최소화 ---
_category_map_cache = {}

_media_map_cache = {}

async def _get_category_id_map() -> Dict[str, int]:
    """DB에서 카테고리 정보를 가져와 '이름:id' 형태의 딕셔너리로 만듭니다."""
    global _category_map_cache
    if _category_map_cache:
        return _category_map_cache

    db_pool = get_db_pool()
    query = "SELECT id, name FROM categories;"
    async with db_pool.acquire() as conn:
        records = await conn.fetch(query)

    # 네이버 섹션 이름은 대문자로 시작하므로, 소문자로 통일하여 저장
    _category_map_cache = {record["name"].lower(): record["id"] for record in records}
    # 네이버 URL의 'Politics' 같은 이름과 매칭되도록 추가
    _category_map_cache.update(
        {record["name"].lower().capitalize(): record["id"] for record in records}
    )
    _category_map_cache.update(
        {
            "politics": _category_map_cache.get("정치"),
            "economy": _category_map_cache.get("경제"),
            "society": _category_map_cache.get("사회"),
            "life/culture": _category_map_cache.get("생활/문화"),
            "it/science": _category_map_cache.get("it/과학"),
            "world": _category_map_cache.get("세계"),
        }
    )

    print("[완료] 카테고리 맵 캐시 생성 완료.")
    return _category_map_cache

async def _get_media_id_map() -> Dict[int, int]:
    """
    DB에서 media 정보를 가져와 'original_id:new_id' 형태의 딕셔너리로 만듭니다.
    크롤링 시 받아오는 groupId(기존 original_id)를 새로운 SERIAL id로 매핑하기 위함입니다.
    """
    global _media_map_cache
    if _media_map_cache:
        return _media_map_cache

    db_pool = get_db_pool()
    query = "SELECT id, original_id FROM media;"
    async with db_pool.acquire() as conn:
        records = await conn.fetch(query)

    # original_id -> new_id 매핑
    _media_map_cache = {record["original_id"]: record["id"] for record in records}
    print("[완료] 미디어 맵 캐시 생성 완료.")
    return _media_map_cache


async def _check_minimum_article_requirement(connection, category_id: int) -> bool:
    """
    해당 카테고리에서, 새로운 기사가 1개 에서 4개인 언론사가 있는지 확인합니다.
    True를 반환하면 '최소 요건 미달'로, 분석을 취소해야 함을 의미합니다.
    """
    query = """
            SELECT COUNT(*) as non_compliant_count
            FROM (SELECT 1 \
                  FROM media_news \
                  WHERE used = FALSE \
                    AND c_id = $1 \
                  GROUP BY m_id \
                  HAVING COUNT(*) > 0 \
                     AND COUNT(*) < 3) as subquery; \
            """
    result = await connection.fetchrow(query, category_id)

    # 카운트가 3 이상이면 True를 반환
    return result and result["non_compliant_count"] >= 3


async def get_all_categories() -> List[dict]:
    """DB에 있는 모든 카테고리 목록을 가져옵니다."""
    db_pool = get_db_pool()
    query = "SELECT id, name FROM categories ORDER BY id;"
    async with db_pool.acquire() as conn:
        records = await conn.fetch(query)
    return [dict(record) for record in records]


async def _generate_next_display_id(connection) -> int:
    """
    오늘 날짜의 마지막 display_id를 찾아 다음 번호를 생성합니다. (예: 20250726001)
    """
    # 1. 오늘 날짜를 숫자로 변환 (예: 20250726)
    today_val = int(datetime.now().strftime("%Y%m%d"))

    # 2. 오늘 날짜의 ID 범위를 계산 (예: 20250726000 ~ 20250727000)
    start_of_day_id = today_val * 1000
    end_of_day_id = (today_val + 1) * 1000

    # 3. DB에서 오늘 날짜의 마지막 ID를 숫자로 조회
    query = "SELECT display_id FROM summary WHERE display_id >= $1 AND display_id < $2 ORDER BY display_id DESC LIMIT 1;"
    last_id_record = await connection.fetchrow(query, start_of_day_id, end_of_day_id)
    # print("[체크 3] last_id :", last_id_record)

    if last_id_record and last_id_record["display_id"]:
        # 마지막 ID가 있으면, 그 숫자에 단순히 +1
        return last_id_record["display_id"] + 1
    else:
        # 오늘 첫 ID라면, 시작 번호에 +1
        return start_of_day_id + 1


async def save_articles_to_db(articles: List[dict], category_id: int):
    """가져온 기사들을 DB에 저장합니다."""
    if not articles or not category_id:
        return

    # === 수정된 부분: media 맵 사용 ===
    media_map = await _get_media_id_map()

    db_pool = get_db_pool()
    records_to_insert = []

    for art in articles:
        original_group_id = int(art.get("groupId"))
        # original_id를 새로운 SERIAL id로 매핑
        new_media_id = media_map.get(original_group_id)

        if new_media_id is None:
            print(f"[경고] groupId {original_group_id}에 해당하는 media를 찾을 수 없어 건너뜁니다.")
            continue

        records_to_insert.append((
            new_media_id,  # 새로운 SERIAL id 사용
            int(art.get("articleId")),
            category_id,  # c_id 추가
            art.get("title"),
            art.get("linkUrl"),
            art.get("imageUrl"),
            int(art.get("serviceTimeForMoreApi")),
        ))

    if records_to_insert:
        # INSERT 쿼리에 c_id 추가
        insert_query = """
                       INSERT INTO media_news (m_id, o_id, c_id, title, url, image_url, recent)
                       VALUES ($1, $2, $3, $4, $5, $6, $7) \
                       ON CONFLICT (m_id, o_id) DO NOTHING; \
                       """

        async with db_pool.acquire() as connection:
            await connection.executemany(insert_query, records_to_insert)

async def fetch_and_save_naver_news(
    code: str, part: str, before: Optional[str] = None
) -> List[dict]:
    """네이버 뉴스 속보를 크롤링하고, 카테고리 ID와 함께 DB에 저장합니다."""
    # 카테고리 맵 가져오기
    category_map = await _get_category_id_map()
    # URL의 part(Politics)를 소문자로 바꿔서 id 조회
    category_id = category_map.get(part.lower())

    if not category_id:
        print(f"[오류] '{part}'에 해당하는 카테고리를 찾을 수 없어 저장을 건너뜁니다.")
        return []

    base_url = f"https://media.naver.com/newsflash/{code}/{part}"
    params = {}
    if before:
        params["before"] = before

    headers = {"User-Agent": "Mozilla/5.0 ..."}  # User-Agent

    async with httpx.AsyncClient() as client:
        response = await client.get(
            base_url, params=params, headers=headers, timeout=10.0
        )
        response.raise_for_status()

    raw_data = response.json()
    article_list = raw_data.get("list", [])

    if article_list:
        # DB 저장 함수에 category_id 전달
        await save_articles_to_db(article_list, category_id)
        print(
            f"[완료] 총 {len(article_list)}개 기사에 대해 DB 저장 시도 완료 (카테고리: {part})."
        )

    return article_list


async def scrape_section_headlines(section_id: str) -> List[dict]:
    """
    네이버 뉴스 섹션 페이지를 스크레이핑하여 헤드라인 기사 제목 목록을 반환합니다.
    """
    url = f"https://news.naver.com/section/{section_id}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }

    async with httpx.AsyncClient() as client:
        response = await client.get(url, headers=headers)
        response.raise_for_status()

    soup = BeautifulSoup(response.text, "lxml")

    # ### 수정된 부분 ###
    # CSS 선택자를 더 구체적으로 변경하여 '헤드라인 뉴스' 섹션의 기사만 선택
    articles = soup.select(".as_section_headline li.sa_item")

    headlines = []
    for article in articles:
        title_tag = article.select_one(".sa_text_strong")
        title = title_tag.get_text(strip=True) if title_tag else "제목 없음"

        link_tag = article.select_one(".sa_text_title")
        link = link_tag["href"] if link_tag else "링크 없음"

        img_tag = article.select_one("img")
        image_url = (
            img_tag["data-src"] if img_tag and "data-src" in img_tag.attrs else None
        )

        headlines.append({"title": title, "link": link, "image_url": image_url})

    return headlines


async def summarize_headlines_with_gemini(headlines: List[dict]) -> dict:
    """
    스크레이핑한 헤드라인 목록을 Gemini API로 보내 주제별로 요약하고 JSON으로 받습니다.
    """
    # Gemini API 설정
    genai.configure(api_key=settings.gemini_api_key)

    # Gemini에 전달할 프롬프트(명령어) 작성
    prompt_text = """
    당신은 대한민국 최고의 정치권 뉴스 편집자입니다. 아래에 주어진 10개의 최신 뉴스 기사 제목과 링크 목록을 분석해 주세요.

    임무:
    1. 내용이 서로 연관된 기사들을 그룹으로 묶어주세요.
    2. 그 중 정치권에 관련된 내용만 남겨주세요
    3. 각 그룹의 핵심 내용을 가장 잘 나타내는 '대표 주제'를 한 문장으로 생성해 주세요. 존대 이런거 없이 진짜 뉴스처럼요.
    4. 아래의 JSON 출력 형식에 맞춰서 결과를 생성해 주세요. 다른 설명이나 텍스트 없이 오직 JSON 객체만 반환해야 합니다.

    입력 기사 목록:
    {headlines_str}

    JSON 출력 형식:
    {{
      "grouped_headlines": [
        {{
          "topic": "AI가 생성한 첫 번째 그룹의 대표 주제",
          "articles": [
            {{"title": "관련 기사 제목 1", "link": "관련 기사 링크 1"}},
            {{"title": "관련 기사 제목 2", "link": "관련 기사 링크 2"}}
          ]
        }},
        {{
          "topic": "AI가 생성한 두 번째 그룹의 대표 주제",
          "articles": [
            {{"title": "다른 관련 기사 제목 3", "link": "다른 관련 기사 링크 3"}}
          ]
        }}
      ]
    }}
    """.format(
        headlines_str=json.dumps(headlines, indent=2, ensure_ascii=False)
    )

    # Gemini 모델 생성 및 콘텐츠 생성
    model = genai.GenerativeModel("gemini-2.5-flash")
    response = await model.generate_content_async(prompt_text)

    # Gemini 응답에서 JSON 텍스트 추출 및 파싱
    try:
        # 응답 텍스트에서 ```json ``` 마크다운 블록 제거
        cleaned_response = (
            response.text.strip().replace("```json", "").replace("```", "").strip()
        )
        return json.loads(cleaned_response)
    except (json.JSONDecodeError, AttributeError) as e:
        print(f"Gemini 응답 파싱 실패: {e}")
        raise ValueError("AI로부터 유효한 JSON 응답을 받지 못했습니다.")


async def save_summarized_headlines_to_db(summary: dict):
    """
    Gemini가 요약한 주제별 헤드라인을 DB에 저장합니다.
    """
    db_pool = get_db_pool()
    grouped_headlines = summary.get("grouped_headlines", [])

    if not grouped_headlines:
        return

    async with db_pool.acquire() as connection:
        # 각 주제(topic)별로 순회
        for group in grouped_headlines:
            topic_name = group.get("topic")
            articles = group.get("articles", [])

            if not topic_name or not articles:
                continue

            # 트랜잭션 시작: 주제와 기사들이 모두 저장되거나, 실패 시 모두 롤백됨
            async with connection.transaction():
                # 1. 주제(Topic)를 'headlines' 테이블에 삽입하고, 생성된 id를 반환받음
                # ON CONFLICT (name) DO NOTHING: 이미 있는 주제면 무시하고 넘어감
                # DO UPDATE SET name=EXCLUDED.name RETURNING id; : 이미 있는 주제라도 id를 받아오기 위한 구문
                insert_topic_query = """
                                     INSERT INTO headlines (name) \
                                     VALUES ($1) ON CONFLICT (name) DO \
                                     UPDATE SET name=EXCLUDED.name RETURNING id; \
                                     """
                # 위 쿼리가 실패(아무것도 안 함)하면 기존 id를 조회
                topic_id_record = await connection.fetchrow(
                    insert_topic_query, topic_name
                )
                if not topic_id_record:
                    topic_id_record = await connection.fetchrow(
                        "SELECT id FROM headlines WHERE name = $1", topic_name
                    )

                topic_id = topic_id_record["id"]

                # 2. 해당 주제에 속한 기사(Article)들을 'headlines_topic' 테이블에 삽입
                records_to_insert = [
                    (topic_id, article["title"], article["link"])
                    for article in articles
                ]

                insert_articles_query = """
                                        INSERT INTO headlines_topic (headline_id, name, url) \
                                        VALUES ($1, $2, $3) ON CONFLICT DO NOTHING; \
                                        """
                await connection.executemany(insert_articles_query, records_to_insert)

    print(
        f"[완료] 총 {len(grouped_headlines)}개의 주제와 관련 기사들을 DB에 저장 시도 완료."
    )


async def get_ready_headlines() -> List[dict]:
    """'READY' 상태의 헤드라인 주제들을 DB에서 가져옵니다."""
    db_pool = get_db_pool()
    query = "SELECT id, name FROM headlines WHERE queue = 'READY' ORDER BY created_time DESC;"
    async with db_pool.acquire() as connection:
        records = await connection.fetch(query)
    return [dict(record) for record in records]


async def get_candidate_articles(category_id: int) -> List[dict]:
    """모든 언론사의 '사용되지 않은' 최신 기사 20개씩을 가져옵니다."""
    db_pool = get_db_pool()
    async with db_pool.acquire() as connection:
        # 1. 최소 기사 수 요건 확인
        should_cancel = await _check_minimum_article_requirement(
            connection, category_id
        )
        if should_cancel:
            return None  # 취소 신호

        # 2. 요건을 통과하면 기사 가져오기
        query = """
            WITH RankedNews AS (
                SELECT
                    mn.id, mn.m_id, mn.title, mn.url, m.point,
                    ROW_NUMBER() OVER(PARTITION BY mn.m_id ORDER BY mn.recent DESC) as rn
                FROM media_news AS mn
                JOIN media AS m ON mn.m_id = m.id
                WHERE mn.used = FALSE AND mn.c_id = $1
            )
            SELECT id, m_id, title, url, point FROM RankedNews WHERE rn <= 20;
        """
        records = await connection.fetch(query, category_id)
    print(f"[보고] AI 분석을 위해 사용되지 않은 기사 {len(records)}개를 가져왔습니다.")
    return [dict(record) for record in records]


async def mark_articles_as_used(article_ids: List[int]):
    """주어진 ID의 기사들의 used 상태를 TRUE로 변경합니다."""
    if not article_ids:
        return
    db_pool = get_db_pool()
    query = "UPDATE media_news SET used = TRUE WHERE id = ANY($1::bigint[]);"
    async with db_pool.acquire() as connection:
        await connection.execute(query, article_ids)
    print(f"[작업] 기사 {len(article_ids)}개의 상태를 'used=TRUE'로 변경했습니다.")


async def find_related_articles_with_gemini(
    topic: str, articles: List[dict]
) -> List[int]:
    """하나의 주제와 후보 기사 목록을 받아, 연관된 기사 ID 목록을 AI로 찾아냅니다."""
    genai.configure(api_key=settings.gemini_api_key)

    # Gemini에 전달할 프롬프트
    prompt = f"""
    당신은 문맥 이해 능력이 뛰어난 뉴스 분석 AI입니다.
    주어진 '주제'와 '후보 기사 목록'을 보고, '주제'와 내용상 직접적으로 관련된 기사를 모두 골라주세요.

    [주제]: {topic}

    [후보 기사 목록]:
    {json.dumps(articles, indent=2, ensure_ascii=False)}

    [요청사항]:
    '주제'와 관련된 기사들의 'id'만 추출하여 JSON 배열 형식으로 반환해 주세요.
    다른 설명 없이 오직 JSON 배열만 출력해야 합니다.
    만약 관련된 기사가 없다면 빈 배열 `[]`을 반환해 주세요.

    [출력 예시]: [123, 456, 789]
    """

    model = genai.GenerativeModel("gemini-2.5-flash")
    try:
        response = await model.generate_content_async(prompt)
        # 응답 텍스트에서 ```json ``` 마크다운 블록 제거
        cleaned_response = (
            response.text.strip().replace("```json", "").replace("```", "").strip()
        )
        related_ids = json.loads(cleaned_response)
        # 결과가 정수 리스트인지 한 번 더 확인
        if isinstance(related_ids, list) and all(
            isinstance(i, int) for i in related_ids
        ):
            return related_ids
        else:
            return []
    except (json.JSONDecodeError, AttributeError, ValueError) as e:
        print(f"[오류] Gemini 응답 처리 실패 (주제: {topic}): {e}")
        return []  # 오류 발생 시 빈 리스트 반환


async def update_headlines_status(headline_ids: List[int], status: str):
    """주어진 ID의 헤드라인들의 queue 상태를 변경합니다."""
    if not headline_ids:
        return
    db_pool = get_db_pool()
    query = "UPDATE headlines SET queue = $1 WHERE id = ANY($2::bigint[]);"
    async with db_pool.acquire() as connection:
        await connection.execute(query, status, headline_ids)


# async def process_and_find_related_news() -> Dict[int, List[int]]:
#     """
#     연관 기사 찾기 작업을 총괄하는 메인 서비스 함수.
#     """
#     # 1. 처리해야 할 주제 가져오기
#     ready_headlines = await get_ready_headlines()
#     if not ready_headlines:
#         print("💡 처리할 'READY' 상태의 헤드라인이 없습니다.")
#         return {}
#
#     # 2. AI에게 분석을 요청할 후보 기사 목록 가져오기
#     candidate_articles = await get_candidate_articles()
#     if not candidate_articles:
#         print("⚠️ 분석할 후보 기사가 DB에 없습니다.")
#         return {}
#
#     print(f"✅ 총 {len(ready_headlines)}개의 주제와 {len(candidate_articles)}개의 후보 기사로 분석을 시작합니다.")
#
#     final_results = {}
#     processed_ids = []
#
#     # 3. 각 주제별로 연관 기사 찾기 실행
#     for headline in ready_headlines:
#         headline_id = headline['id']
#         headline_name = headline['name']
#
#         print(f"▶️ 주제 '{headline_name}' (ID: {headline_id}) 분석 중...")
#         related_article_ids = await find_related_articles_with_gemini(headline_name, candidate_articles)
#
#         final_results[headline_id] = related_article_ids
#         processed_ids.append(headline_id)
#         print(f"✔️ 분석 완료. {len(related_article_ids)}개의 연관 기사를 찾았습니다.")
#
#     # 4. 작업 완료된 주제들의 상태를 'PROCESSED'로 변경
#     await update_headlines_status(processed_ids, 'PROCESSED')
#     print(f"🔄 총 {len(processed_ids)}개 주제의 상태를 'PROCESSED'로 변경했습니다.")
#
#     return final_results


# async def cluster_articles_with_gemini(articles: List[dict]) -> dict:
#     """
#     주어진 기사 목록 전체를 AI로 분석하여 주제별로 그룹화(클러스터링)합니다.
#     """
#     # title과 link만 추출하여 AI에게 전달 (id는 필요 없음)
#     articles_for_prompt = [{"title": article["title"], "link": article["url"]} for article in articles]
#
#     genai.configure(api_key=settings.gemini_api_key)
#
#     prompt = f"""
#     당신은 수많은 뉴스를 분석하여 핵심 트렌드를 파악하는 최고의 정치권 데이터 분석가입니다.
#     아래에 주어진 최신 뉴스 기사 목록을 전체적으로 분석해 주세요.
#
#     [임무]:
#     1. 내용과 맥락이 유사한 기사들을 서로 묶어 3~10개의 주요 그룹으로 분류해 주세요. 그룹 갯수보단 정확성과 연관성에 집중해주세요.
#     2. 각 그룹의 핵심 내용을 가장 잘 요약하는 '대표 주제'를 생성해 주세요.
#     3. 중요도가 낮거나 어떤 그룹에도 속하지 않는 기사들은 결과에 포함하지 않아도 됩니다. 비 정치권 뉴스도 포함 안해도 됩니다.
#     4. 속보가 자주 언급되면 대표 주제 앞에 [속보]를 붙여주세요.
#     5. 결과는 반드시 지정된 JSON 형식으로만 응답해 주세요. 다른 부가 설명은 절대 추가하지 마세요.
#
#     [분석할 기사 목록]:
#     {json.dumps(articles_for_prompt, indent=2, ensure_ascii=False)}
#
#     [JSON 출력 형식]:
#     {{
#       "grouped_headlines": [
#         {{
#           "topic": "AI가 생성한 첫 번째 그룹의 대표 주제",
#           "articles": [
#             {{"title": "관련 기사 제목 1", "link": "관련 기사 링크 1"}},
#             {{"title": "관련 기사 제목 2", "link": "관련 기사 링크 2"}}
#           ]
#         }},
#         {{
#           "topic": "AI가 생성한 두 번째 그룹의 대표 주제",
#           "articles": [
#             {{"title": "다른 관련 기사 제목 3", "link": "다른 관련 기사 링크 3"}}
#           ]
#         }}
#       ]
#     }}
#     """
#
#     model = genai.GenerativeModel('gemini-2.5-flash')
#     try:
#         response = await model.generate_content_async(prompt)
#         cleaned_response = response.text.strip().replace("```json", "").replace("```", "").strip()
#         return json.loads(cleaned_response)
#     except (json.JSONDecodeError, AttributeError, ValueError) as e:
#         print(f"Gemini 클러스터링 응답 처리 실패: {e}")
#         raise ValueError("AI로부터 유효한 JSON 형식의 클러스터링 결과를 받지 못했습니다.")


async def generate_summary_with_gemini(
    articles: List[dict], category_name: str
) -> dict:
    """
    기사 목록을 분석하여, 언론사별 1개 기사 규칙을 적용한 주제별 요약을 생성합니다.
    """
    articles_for_prompt = [
        {"id": a["id"], "m_id": a["m_id"], "title": a["title"], "point": a["point"]}
        for a in articles
    ]

    genai.configure(api_key=settings.gemini_api_key)

    prompt = f"""
    당신은 '{category_name}' 분야의 수많은 뉴스를 분석하여 핵심 트렌드를 파악하는 최고의 데이터 분석가입니다.
    아래에 주어진 최신 뉴스 기사 목록을 전체적으로 분석해 주세요.

    [분석할 기사 목록]:
    {json.dumps(articles_for_prompt, indent=2, ensure_ascii=False)}

    [임무]:
    1. 내용과 맥락이 유사한 기사들을 서로 묶어 3~10개의 주요 그룹으로 분류해 주세요. 그룹 갯수보단 정확성과 연관성에 집중해주세요.
    2. 각 그룹의 핵심 내용을 가장 잘 요약하는 '대표 주제'를 생성해 주세요.
    3. 각 '주제'를 대표하는 기사를 선정할 때, **반드시 언론사(`m_id`)별로 단 하나의 기사만 포함**해야 합니다. 만약 같은 언론사의 여러 기사가 한 주제에 해당한다면, 가장 대표적인 제목의 기사 하나만 고르세요.
    4. 중요도가 낮거나 어떤 그룹에도 속하지 않는 기사들은 결과에 포함하지 않아도 됩니다. 비 정치권 뉴스도 포함 안해도 됩니다.
    5. 연관기사가 3개 미만으로 나오는 것들은 결과에 포함시키지 말아주세요.
    6. 연관기사가 3개 이상일 땐, 포인트가 0~1, 2, 3~4인 기사가 하나씩은 있나 확인해주세요, 없는 주제면 포함 안해도 됩니다. (포인트 확인만 합니다, 그룹당 기사가 1개여야 한다는 얘기가 아닙니다)
    7. 속보가 3번 이상 언급 되면 대표 주제 앞에 [속보]를 붙여주세요.
    8. 결과는 아래의 'JSON 출력 형식'을 완벽하게 준수해야 하며, 다른 어떤 설명도 덧붙이지 마세요. 저 형식만 준수해주세요.

    [JSON 출력 형식]:
    {{
      "summaries": [
        {{
          "topic": "AI가 생성한 대표 주제 1",
          "article_ids": [101, 205, 301]
        }},
        {{
          "topic": "AI가 생성한 대표 주제 2",
          "article_ids": [105, 402, 503]
        }}
      ]
    }}
    """

    model = genai.GenerativeModel("gemini-2.5-flash")
    try:
        response = await model.generate_content_async(prompt)
        cleaned_response = (
            response.text.strip().replace("```json", "").replace("```", "").strip()
        )
        return json.loads(cleaned_response)
    except (json.JSONDecodeError, AttributeError, ValueError) as e:
        print(f"[오류] Gemini 요약 생성 응답 처리 실패: {e}")
        raise ValueError("AI로부터 유효한 JSON 형식의 요약 결과를 받지 못했습니다.")


async def save_summary_to_db(summary_data: dict, category_id: int):
    """생성된 요약 데이터를 summary 및 summary_topic 테이블에 저장합니다."""
    db_pool = get_db_pool()
    summaries = summary_data.get("summaries", [])
    if not summaries:
        return 0

    saved_topics_count = 0
    async with db_pool.acquire() as connection:
        for summary_group in summaries:
            topic_name = summary_group.get("topic")
            article_ids = summary_group.get("article_ids", [])

            if not topic_name or not article_ids:
                continue

            async with connection.transaction():
                # 1. 먼저 주제(name)로 기존 데이터가 있는지 확인합니다.
                summary_id_record = await connection.fetchrow(
                    "SELECT id FROM summary WHERE name = $1", topic_name
                )

                if summary_id_record:
                    # 2. 데이터가 있으면, 기존 id를 사용합니다.
                    summary_id = summary_id_record["id"]
                else:
                    # 3. 데이터가 없으면, 그때 display_id를 생성하고 새로 INSERT 합니다.
                    display_id = await _generate_next_display_id(connection)
                    insert_topic_query = """
                                         INSERT INTO summary (name, c_id, display_id) \
                                         VALUES ($1, $2, $3)
                                         RETURNING id; \
                                         """
                    new_summary_record = await connection.fetchrow(
                        insert_topic_query, topic_name, category_id, display_id
                    )
                    if not new_summary_record:
                        continue  # INSERT 실패 시 건너뛰기
                    summary_id = new_summary_record["id"]

                saved_topics_count += 1

                # summary_topic 테이블에 기사 id 연결
                records_to_insert = [
                    (summary_id, article_id) for article_id in article_ids
                ]
                insert_articles_query = "INSERT INTO summary_topic (s_id, n_id) VALUES ($1, $2) ON CONFLICT DO NOTHING;"
                await connection.executemany(insert_articles_query, records_to_insert)

    return saved_topics_count


async def scrape_article_content(url: str) -> str:
    """
    개별 네이버 뉴스 기사 URL을 받아 본문 내용을 스크레이핑하여 텍스트로 반환합니다.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers, timeout=10)
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "lxml")

        # 기사 본문을 포함하는 가장 구체적인 ID인 'dic_area'를 선택
        article_body = soup.select_one("article#dic_area")

        if article_body:
            # .get_text()를 사용하여 모든 HTML 태그를 제거하고 텍스트만 추출
            # separator=" " : 줄바꿈(<br>) 등을 공백으로 변환하여 단어가 붙는 것을 방지
            # strip=True : 문단 앞뒤의 불필요한 공백 제거
            return article_body.get_text(separator=" ", strip=True)
        else:
            return ""  # 기사 본문을 찾지 못한 경우 빈 문자열 반환

    except httpx.RequestError as e:
        print(f"HTTP 요청 오류 발생 (URL: {url}): {e}")
        return ""
    except Exception as e:
        print(f"알 수 없는 오류 발생 (URL: {url}): {e}")
        return ""


async def get_ready_summaries() -> List[dict]:
    """'READY' 상태의 요약 주제들을 DB에서 가져옵니다."""
    db_pool = get_db_pool()
    query = (
        "SELECT id, name FROM summary WHERE queue = 'READY' ORDER BY created_time DESC;"
    )
    async with db_pool.acquire() as conn:
        records = await conn.fetch(query)
    return [dict(record) for record in records]


async def get_articles_for_summary(summary_id: int) -> List[dict]:
    """
    하나의 주제 ID에 연결된 모든 기사의 상세 정보(제목, URL, 언론사, 포인트)를 가져옵니다.
    """
    db_pool = get_db_pool()
    # ### 수정된 부분 1: SELECT 절에 mn.title 추가 ###
    query = """
        SELECT mn.title, mn.url, m.name as media_name, m.point
        FROM summary_topic st
        JOIN media_news mn ON st.n_id = mn.id
        JOIN media m ON mn.m_id = m.id
        WHERE st.s_id = $1;
    """
    async with db_pool.acquire() as conn:
        records = await conn.fetch(query, summary_id)
    return [dict(record) for record in records]


async def get_perspectives_with_gemini(topic: str, articles_data: List[dict]) -> dict:
    """
    주제와 기사 데이터 묶음을 받아, 3가지 관점의 요약을 생성합니다.
    articles_data: [{'media_name': '...', 'point': ..., 'content': '...'}]
    """
    genai.configure(api_key=settings.gemini_api_key)

    prompt = f"""
        당신은 대한민국 정치/사회 이슈에 대한 깊이 있는 통찰력을 가진 최고 수준의 언론 분석가입니다.
        주어진 [대표 주제]와 그에 관련된 여러 언론사의 [관련 기사 데이터]를 종합적으로 분석해 주세요.

        [대표 주제]: {topic}

        [관련 기사 데이터]:
        각 기사는 제목(title), 링크(url), 언론사(media_name), 정치성향 점수(point: 0(진보)~4(보수)), 기사 본문(content)으로 구성되어 있습니다.
        {json.dumps(articles_data, indent=2, ensure_ascii=False)}

        [임무]:
        위 데이터를 기반으로 [대표 주제]에 대한 다음 세 가지 관점의 요약문을 각각 300 ~ 500자 내외로 생성해 주세요. 그리고 가장 주요한 태그 3개를 반환해 주세요.
        필요하다면, "(언론사명 인용)"과 같은 형식으로 기사 내에서 언급된 내용과 의견을 명시하고 출처를 밝혀, 신뢰도를 높일 수 있습니다.
        혹시 언론사 내용을 인용한다면 마크다운을 이용해서 [언론사명](해당기사 url)(언론사명 인용) 이렇게 하이퍼링크로 언론사명에 출처 기사 url을 꼭 연결해주세요.
        글 내용을 적을 땐, 정치 성향적 언론들은 같이 언급은 가급적 피하고, 글 전체의 논조에 어느 정도의 정치 성향 늬앙스만 포함 시켜주세요.
        1.  **보수적 관점의 요약**: 'point'가 높은 언론사들의 논조를 중심으로 사안을 분석하고 요약합니다.
        2.  **중도적 관점의 요약**: 양측의 주장을 객관적으로 전달하며 사실 관계를 중심으로 균형 잡힌 시각을 제시합니다.
        3.  **진보적 관점의 요약**: 'point'가 낮은 언론사들의 논조를 중심으로 사안을 분석하고 요약합니다.
        4.  태그: 모든 언론의 내용을 종합하여 가장 주요해 보이는 태그 3개를 선정하여 반환합니다, 태그는 가능한 사람 이름, 주요 기관명, 사건 이름 등의 이름으로 반환합니다(ex) 홍길동, 국정원, 검찰개혁).

        [출력 형식]:
        반드시 아래의 키를 가진 JSON 형식으로만 응답해야 합니다. 구조변경이나, 다른 설명은 절대 포함하지 마세요.
        {{
          "conservative_summary": "보수적 관점의 요약 내용...",
          "moderate_summary": "중도적 관점의 요약 내용...",
          "progressive_summary": "진보적 관점의 요약 내용..."
          "tags": ["태그1", "태그2", "태그3"]
        }}
        중요: 반드시 위 4개 키(conservative_summary, moderate_summary, progressive_summary, tags)를 모두 포함해야 합니다.
        """
    model = genai.GenerativeModel("gemini-2.5-flash")
    try:
        response = await model.generate_content_async(prompt)
        cleaned_response = (
            response.text.strip().replace("```json", "").replace("```", "").strip()
        )
        return json.loads(cleaned_response)
    except (json.JSONDecodeError, AttributeError, ValueError) as e:
        print(f"[오류] Gemini 다각적 요약 응답 처리 실패 (주제: {topic}): {e}")
        raise ValueError("AI로부터 유효한 JSON 형식의 요약 결과를 받지 못했습니다.")


async def save_perspectives_and_update_status(summary_id: int, perspectives: dict):
    """
    생성된 3가지 관점의 요약을 summary_description에 저장하고,
    원래 summary 테이블의 상태를 'PROCESSED'로 변경합니다.
    """
    db_pool = get_db_pool()

    # 1. summary_description 테이블에 요약 내용 삽입 또는 업데이트
    # ON CONFLICT(s_id) DO UPDATE: 이미 해당 주제에 대한 요약이 있으면 새로 덮어쓰고, 없으면 새로 삽입합니다. (재실행 가능)
    insert_query = """
                   INSERT INTO summary_description (s_id, summary_conservative, summary_moderate, summary_progressive)
                   VALUES ($1, $2, $3, $4) ON CONFLICT (s_id) DO \
                   UPDATE SET
                       summary_conservative = EXCLUDED.summary_conservative, \
                       summary_moderate = EXCLUDED.summary_moderate, \
                       summary_progressive = EXCLUDED.summary_progressive, \
                       updated_time = CURRENT_TIMESTAMP; \
                   """

    # 2. summary 테이블의 상태를 'PROCESSED'로 변경, 그리고 업데이트 타임 시간 업데이트
    update_query = """
                   UPDATE summary
                   SET queue        = 'PROCESSED', \
                       tags = $2,
                       updated_time = CURRENT_TIMESTAMP
                   WHERE id = $1; \
                   """

    async with db_pool.acquire() as conn:
        # 두 작업을 하나의 트랜잭션으로 묶어 원자성을 보장합니다.
        async with conn.transaction():
            await conn.execute(
                insert_query,
                summary_id,
                perspectives.get("conservative_summary"),
                perspectives.get("moderate_summary"),
                perspectives.get("progressive_summary"),
            )
            await conn.execute(
                update_query,
                summary_id,
                perspectives.get("tags", []),  # 태그가 없으면 빈 배열
            )


async def process_synthesis_tasks():
    """다각적 요약 생성 작업을 총괄하는 메인 서비스 함수."""
    ready_summaries = await get_ready_summaries()
    if not ready_summaries:
        print("[알림] 처리할 'READY' 상태의 요약 주제가 없습니다.")
        return {
            "message": "처리할 'READY' 상태의 요약 주제가 없습니다.",
            "processed_count": 0,
        }

    processed_count = 0
    for summary in ready_summaries:
        summary_id = summary["id"]
        topic_name = summary["name"]
        print(f"[작업] 주제 '{topic_name}' (ID: {summary_id}) 다각적 요약 생성 시작...")

        try:
            articles_meta = await get_articles_for_summary(summary_id)
            if not articles_meta:
                print(f"[경고] ID {summary_id}에 연결된 기사가 없어 건너뜁니다.")
                continue

            scrape_tasks = [
                scrape_article_content(article["url"]) for article in articles_meta
            ]
            article_contents = await asyncio.gather(*scrape_tasks)

            # ### 수정된 부분 2: AI에 보낼 데이터에 모든 정보 포함 ###
            articles_for_ai = []
            for i, article_meta in enumerate(articles_meta):
                articles_for_ai.append(
                    {
                        "title": article_meta["title"],
                        "url": article_meta["url"],
                        "media_name": article_meta["media_name"],
                        "point": article_meta["point"],
                        "content": article_contents[i],
                    }
                )

            perspectives = await get_perspectives_with_gemini(
                topic_name, articles_for_ai
            )

            await save_perspectives_and_update_status(summary_id, perspectives)
            print(f"[완료] ID {summary_id} 주제 처리 및 DB 저장 완료.")
            processed_count += 1
        except Exception as e:
            print(f"[오류] ID {summary_id} 처리 중 오류 발생: {e}")
            db_pool = get_db_pool()
            async with db_pool.acquire() as conn:
                await conn.execute(
                    "UPDATE summary SET queue = 'FAILED' WHERE id = $1;", summary_id
                )

    return {
        "message": f"총 {processed_count}개의 주제에 대한 다각적 요약 생성을 완료했습니다.",
        "processed_count": processed_count,
    }


async def process_summary_generation_by_category() -> Dict[str, Any]:
    """카테고리별로 순회하며 AI 요약 생성 작업을 총괄합니다."""

    # 1. 모든 카테고리 정보 가져오기
    all_categories = await get_all_categories()
    if not all_categories:
        return {"message": "처리할 카테고리가 DB에 없습니다."}

    overall_results = {}
    total_saved_count = 0

    # 2. 각 카테고리별로 작업 반복
    for category in all_categories:
        cat_id = category["id"]
        cat_name = category["name"]
        print(f"\n--- [ {cat_name} ] 카테고리 분석 시작 ---")

        # 3. 해당 카테고리의 분석 대상 기사 가져오기
        candidate_articles = await get_candidate_articles(cat_id)

        if candidate_articles is None:
            print(
                f"[알림]️ 최소 기사 수(5개) 미달 언론사가 있어 '{cat_name}' 카테고리 분석을 취소합니다."
            )
            overall_results[cat_name] = {
                "message": "최소 기사 수 요건 미달로 분석 취소"
            }
            continue

        if not candidate_articles:
            print(f"[알림] 분석할 새 기사가 없어 건너뜁니다.")
            overall_results[cat_name] = {
                "message": "분석할 새 기사가 없습니다.",
                "data": {},
            }
            continue

        # 4. 가져온 기사들을 'used'로 처리
        article_ids_to_mark = [article["id"] for article in candidate_articles]
        await mark_articles_as_used(article_ids_to_mark)

        # 5. AI 요약 생성
        summary_data = await generate_summary_with_gemini(candidate_articles, cat_name)
        if not summary_data.get("summaries"):
            print(f"[알림] AI가 생성한 요약이 없습니다.")
            overall_results[cat_name] = {
                "message": "AI가 요약을 생성하지 못했습니다.",
                "data": summary_data,
            }
            continue

        # 6. DB에 저장
        saved_count = await save_summary_to_db(summary_data, cat_id)
        total_saved_count += saved_count
        print(f"[완료] '{cat_name}' 카테고리 요약 {saved_count}개 저장 완료.")
        overall_results[cat_name] = {
            "message": "요약 생성 및 저장 완료",
            "data": summary_data,
        }

    print(
        f"\n--- 모든 카테고리 분석 완료. 총 {total_saved_count}개의 주제가 처리되었습니다. ---"
    )
    return overall_results
