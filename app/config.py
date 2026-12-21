from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    database_url: str = "sqlite:///./dellivery.db"
    enable_eval_hooks: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
