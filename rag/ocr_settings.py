"""The OCR settings, on their own so reading a PDF doesn't require the app's secrets.

`backend.config.Settings` includes these, so the application has one settings object.
"""

from pydantic import Field
from pydantic_settings import BaseSettings


class OcrSettings(BaseSettings):
    ocr_enabled: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = Field(default=300, ge=72, le=1200)
    ocr_max_pages: int = Field(default=100, ge=1)

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "case_sensitive": False, "extra": "ignore"}
