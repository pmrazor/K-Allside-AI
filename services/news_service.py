import httpx
from typing import List, Optional


async def fetch_naver_news(code: str, part: str, before: Optional[str] = None) -> List[dict]:
    """
    네이버 뉴스 속보 API에 요청을 보내고 원본 기사 리스트(list of dicts)를 반환합니다.
    오류 발생 시 httpx 예외를 발생시킵니다.
    """
    base_url = f"https://media.naver.com/newsflash/{code}/{part}"
    params = {}
    if before:
        params["before"] = before

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3"
    }

    async with httpx.AsyncClient() as client:
        # 예외 처리는 이 함수를 호출하는 쪽(라우터)에서 담당하도록 함
        response = await client.get(base_url, params=params, headers=headers, timeout=10.0)
        response.raise_for_status()  # HTTP 오류 발생 시 예외 발생

    raw_data = response.json()
    return raw_data.get("list", [])