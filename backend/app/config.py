from functools import lru_cache
import os
from pathlib import Path


class Settings:
    app_name = "天择新财经跨专业综合实训平台"
    app_secret = os.getenv("APP_SECRET", "tianzexin-dev-secret")
    database_url = os.getenv(
        "DATABASE_URL",
        "mysql+pymysql://platform:platform123@db:3306/training_platform?charset=utf8mb4",
    )
    upload_dir = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
    token_ttl_hours = int(os.getenv("TOKEN_TTL_HOURS", "24"))


@lru_cache
def get_settings() -> Settings:
    return Settings()

