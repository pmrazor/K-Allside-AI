# config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://<user>:<password>@<host>:<port>/postgres"
    gemini_api_key: str = "dd"

    class Config:
        env_file = ".env"


settings = Settings()
