import httpx
from typing import List, Optional
from db import get_db_pool
from bs4 import BeautifulSoup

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