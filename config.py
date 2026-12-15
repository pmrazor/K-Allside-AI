# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = ""  # .env 또는 환경 변수 DATABASE_URL
    gemini_api_key: str = ""  # .env 또는 환경 변수 GEMINI_API_KEY

    class Config:
        env_file = ".env"


settings = Settings()
