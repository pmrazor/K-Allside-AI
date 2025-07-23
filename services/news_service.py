import httpx
import json
from typing import List, Optional, Dict
from db import get_db_pool
from bs4 import BeautifulSoup
import google.generativeai as genai
from config import settings

async def save_articles_to_db(articles: List[dict]):
    """가져온 기사들을 DB에 저장합니다."""
    if not articles:
        return

    db_pool = get_db_pool()

    records_to_insert = [
        (
            int(art.get("groupId")),
            int(art.get("articleId")),
            art.get("title"),
            art.get("linkUrl"),
            art.get("imageUrl"),
            int(art.get("serviceTimeForMoreApi")),
        )
        for art in articles
    ]

    insert_query = """
                   INSERT INTO media_news (m_id, o_id, title, url, image_url, recent)
                   VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (m_id, o_id) DO NOTHING; \
                   """

    async with db_pool.acquire() as connection:
        # executemany는 반환값이 없으므로 result 변수에 저장할 필요가 없습니다.
        await connection.executemany(insert_query, records_to_insert)


async def fetch_and_save_naver_news(code: str, part: str, before: Optional[str] = None) -> List[dict]:
    """
    네이버 뉴스 속보를 크롤링하고, 결과를 DB에 저장한 후, 원본 기사 리스트를 반환합니다.
    """
    base_url = f"https://media.naver.com/newsflash/{code}/{part}"
    params = {}
    if before:
        params["before"] = before

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
    }

    async with httpx.AsyncClient() as client:
        response = await client.get(base_url, params=params, headers=headers, timeout=10.0)
        response.raise_for_status()

    raw_data = response.json()
    article_list = raw_data.get("list", [])

    if article_list:
        # DB 저장 함수를 호출합니다.
        await save_articles_to_db(article_list)
        # 로그 메시지를 수정합니다. (실제 삽입된 개수 카운트 로직 삭제)
        print(f"✅ 총 {len(article_list)}개 기사에 대해 DB 저장 시도 완료. (중복 기사는 제외됨)")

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
        link = link_tag['href'] if link_tag else "링크 없음"

        img_tag = article.select_one("img")
        image_url = img_tag['data-src'] if img_tag and 'data-src' in img_tag.attrs else None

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
    """.format(headlines_str=json.dumps(headlines, indent=2, ensure_ascii=False))

    # Gemini 모델 생성 및 콘텐츠 생성
    model = genai.GenerativeModel('gemini-2.5-flash')
    response = await model.generate_content_async(prompt_text)

    # Gemini 응답에서 JSON 텍스트 추출 및 파싱
    try:
        # 응답 텍스트에서 ```json ``` 마크다운 블록 제거
        cleaned_response = response.text.strip().replace("```json", "").replace("```", "").strip()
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
                topic_id_record = await connection.fetchrow(insert_topic_query, topic_name)
                if not topic_id_record:
                    topic_id_record = await connection.fetchrow("SELECT id FROM headlines WHERE name = $1", topic_name)

                topic_id = topic_id_record['id']

                # 2. 해당 주제에 속한 기사(Article)들을 'headlines_topic' 테이블에 삽입
                records_to_insert = [
                    (topic_id, article['title'], article['link'])
                    for article in articles
                ]

                insert_articles_query = """
                                        INSERT INTO headlines_topic (headline_id, name, url) \
                                        VALUES ($1, $2, $3) ON CONFLICT DO NOTHING; \
                                        """
                await connection.executemany(insert_articles_query, records_to_insert)

    print(f"✅ 총 {len(grouped_headlines)}개의 주제와 관련 기사들을 DB에 저장 시도 완료.")


async def get_ready_headlines() -> List[dict]:
    """'READY' 상태의 헤드라인 주제들을 DB에서 가져옵니다."""
    db_pool = get_db_pool()
    query = "SELECT id, name FROM headlines WHERE queue = 'READY' ORDER BY created_time DESC;"
    async with db_pool.acquire() as connection:
        records = await connection.fetch(query)
    return [dict(record) for record in records]


async def get_candidate_articles() -> List[dict]:
    """모든 언론사의 최신 기사 10개씩을 DB에서 가져와 후보군으로 만듭니다."""
    db_pool = get_db_pool()
    # 쿼리문을 수정하여 media 테이블과 JOIN하고 point를 함께 선택
    query = """
        WITH RankedNews AS (
            SELECT
                mn.id,
                mn.m_id,
                mn.title,
                mn.url,
                m.point, -- media 테이블의 point 컬럼 추가
                ROW_NUMBER() OVER(PARTITION BY mn.m_id ORDER BY mn.recent DESC) as rn
            FROM
                media_news AS mn
            JOIN
                media AS m ON mn.m_id = m.id
        )
        SELECT id, m_id, title, url, point FROM RankedNews WHERE rn <= 10;
    """
    async with db_pool.acquire() as connection:
        records = await connection.fetch(query)
    return [dict(record) for record in records]

async def find_related_articles_with_gemini(topic: str, articles: List[dict]) -> List[int]:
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

    model = genai.GenerativeModel('gemini-1.5-flash-latest')
    try:
        response = await model.generate_content_async(prompt)
        # 응답 텍스트에서 ```json ``` 마크다운 블록 제거
        cleaned_response = response.text.strip().replace("```json", "").replace("```", "").strip()
        related_ids = json.loads(cleaned_response)
        # 결과가 정수 리스트인지 한 번 더 확인
        if isinstance(related_ids, list) and all(isinstance(i, int) for i in related_ids):
            return related_ids
        else:
            return []
    except (json.JSONDecodeError, AttributeError, ValueError) as e:
        print(f"Gemini 응답 처리 실패 (주제: {topic}): {e}")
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


async def generate_summary_with_gemini(articles: List[dict]) -> dict:
    """
    기사 목록을 분석하여, 언론사별 1개 기사 규칙을 적용한 주제별 요약을 생성합니다.
    """
    # AI에게는 id, m_id, title만 필요
    articles_for_prompt = [
        {"id": a["id"], "m_id": a["m_id"], "title": a["title"], "point": a["point"]}
        for a in articles
    ]

    genai.configure(api_key=settings.gemini_api_key)

    prompt = f"""
    당신은 수많은 뉴스를 분석하여 핵심 트렌드를 파악하는 최고의 정치권 데이터 분석가입니다.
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
    7. 속보가 자주 언급되면 대표 주제 앞에 [속보]를 붙여주세요.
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

    model = genai.GenerativeModel('gemini-2.5-flash')
    try:
        response = await model.generate_content_async(prompt)
        cleaned_response = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(cleaned_response)
    except (json.JSONDecodeError, AttributeError, ValueError) as e:
        print(f"Gemini 요약 생성 응답 처리 실패: {e}")
        raise ValueError("AI로부터 유효한 JSON 형식의 요약 결과를 받지 못했습니다.")


# --- 3. 새로운 DB 저장 함수 추가 ---
async def save_summary_to_db(summary_data: dict):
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
                # summary 테이블에 주제 삽입 및 id 반환
                insert_topic_query = "INSERT INTO summary (name) VALUES ($1) ON CONFLICT (name) DO NOTHING RETURNING id;"
                summary_id_record = await connection.fetchrow(insert_topic_query, topic_name)

                # 이미 존재하여 삽입되지 않은 경우, 기존 id를 조회
                if not summary_id_record:
                    summary_id_record = await connection.fetchrow("SELECT id FROM summary WHERE name = $1", topic_name)

                if not summary_id_record: continue

                summary_id = summary_id_record['id']
                saved_topics_count += 1

                # summary_topic 테이블에 기사 id 연결
                records_to_insert = [(summary_id, article_id) for article_id in article_ids]
                insert_articles_query = "INSERT INTO summary_topic (s_id, n_id) VALUES ($1, $2) ON CONFLICT DO NOTHING;"
                await connection.executemany(insert_articles_query, records_to_insert)

    return saved_topics_count