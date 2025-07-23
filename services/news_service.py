import httpx
import json
from typing import List, Optional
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