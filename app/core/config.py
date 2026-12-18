from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PEXELS_API_KEY: str = ""
    YOUTUBE_CLIENT_ID: str = ""
    YOUTUBE_CLIENT_SECRET: str = ""
    YOUTUBE_REFRESH_TOKEN: str = ""
    INTERNAL_API_KEY: str = ""
    CHANNEL_NAME: str = "MyChannel"
    DB_PATH: str = "app/db/shorts.db"
    MEDIA_CACHE_DIR: str = "/tmp/pexels_cache"
    OUTPUT_DIR: str = "/tmp/shorts_output"
    SCHEDULER_ENABLED: bool = True
    SCHEDULE_TIMES: str = "00:00,04:48,09:36,14:24,19:12"
    SERIES_SLOT_TIME: str = "12:10"
    SCHEDULE_TIMEZONE: str = "Asia/Kolkata"
    SCHEDULE_UPLOAD: bool = True
    SCHEDULE_NICHES: str = "horror,mystery"
    SCHEDULE_MISFIRE_GRACE_SECONDS: int = Field(default=3600, ge=60, le=86400)
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    APP_URL: str = ""
    YOUTUBE_API_KEY: str = ""
    YOUTUBE_CHANNEL_HANDLE: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_STORY_MODEL: str = "gemini-3.5-flash"
    GEMINI_CHECK_MODEL: str = "gemini-2.5-flash-lite"
    AI_STILLS_ENABLED: bool = False
    AI_STILL_MODEL: str = "gemini-2.5-flash-image"
    THUMBNAILS_ENABLED: bool = True
    CLOUDFLARE_ACCOUNT_ID: str = ""
    CLOUDFLARE_API_TOKEN: str = ""
    CLOUDFLARE_IMAGE_MODEL: str = "@cf/black-forest-labs/flux-1-schnell"
    GDRIVE_SERVICE_ACCOUNT_JSON: str = ""
    GDRIVE_FOLDER_ID: str = ""
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    MAKE_WEBHOOK_URL: str = ""


settings = Settings()
