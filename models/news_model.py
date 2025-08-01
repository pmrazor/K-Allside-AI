from pydantic import BaseModel, Field
from typing import List, Optional


class NewsArticle(BaseModel):
    """API가 반환할 개별 뉴스 기사의 데이터 구조"""

    article_id: str = Field(..., alias="articleId", description="원본 기사 코드")
    group_id: str = Field(..., alias="groupId", description="언론사 코드")
    title: str = Field(..., description="기사 제목")
    link_url: str = Field(..., alias="linkUrl", description="기사 링크 URL")
    image_url: str = Field(..., alias="imageUrl", description="기사 이미지 URL")
    service_time_for_more_api: str = Field(
        ...,
        alias="serviceTimeForMoreApi",
        description="페이지네이션을 위한 'before' 파라미터 값",
    )

    class Config:
        # 응답 시 snake_case(group_id)를 camelCase(groupId)로 변환해주는 설정 대신,
        # 입력(alias)과 출력 모두를 유연하게 처리하기 위해 allow_population_by_field_name을 사용
        populate_by_name = True


class HeadlineArticle(BaseModel):
    """네이버 섹션 헤드라인 스크레이핑 결과 모델"""

    title: str
    link: str
    image_url: Optional[str] = None  # 이미지가 없는 기사도 있을 수 있으므로 Optional


class GroupedArticle(BaseModel):
    """주제별로 그룹화된 개별 기사"""

    title: str
    link: str


class HeadlineGroup(BaseModel):
    """대표 주제와 기사 목록을 포함하는 그룹"""

    topic: str = Field(..., description="AI가 선정한 그룹의 대표 주제")
    articles: List[GroupedArticle]


class GeminiSummaryResponse(BaseModel):
    """Gemini API의 최종 요약 응답 모델"""

    grouped_headlines: List[HeadlineGroup]


class SummaryGroup(BaseModel):
    topic: str
    article_ids: List[int]


class GeminiSummaryCreationResponse(BaseModel):
    summaries: List[SummaryGroup]


class ArticleContentResponse(BaseModel):
    """기사 본문 스크레이핑 테스트 응답 모델"""

    url: str
    content: str
