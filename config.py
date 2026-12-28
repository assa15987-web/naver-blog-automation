from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv, set_key

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
POSTS_DIR = BASE_DIR / "posts"
PROFILE_DIR = BASE_DIR / "browser_profile"
DRAFTS_DIR = BASE_DIR / "generated_drafts"

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

DEFAULT_BLOG_TONE = (
    "정보 전달은 '~입니다/~합니다'로 깔끔하게, "
    "직접 겪은 후기·팁은 '~했어요!', '~있는데요', '~입니당', '일단 추천 !', '잘 오셨겠죠??'처럼 "
    "친근하고 생동감 있는 구어체와 감탄부호(!, !!, ??, ~)를 자연스럽게 섞어 쓰는 솔직·실용형 블로거 말투"
)


@dataclass
class AppConfig:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    naver_blog_id: str = ""
    blog_tone: str = DEFAULT_BLOG_TONE
    sticker_count: int = 2


def ensure_directories() -> None:
    POSTS_DIR.mkdir(exist_ok=True)
    PROFILE_DIR.mkdir(exist_ok=True)
    DRAFTS_DIR.mkdir(exist_ok=True)


def load_config() -> AppConfig:
    ensure_directories()
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    else:
        load_dotenv(override=True)

    raw_sticker = os.getenv("STICKER_COUNT", "2").strip()
    try:
        sticker_count = max(0, min(5, int(raw_sticker)))
    except ValueError:
        sticker_count = 2

    return AppConfig(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        naver_blog_id=os.getenv("NAVER_BLOG_ID", "").strip(),
        blog_tone=os.getenv("BLOG_TONE", DEFAULT_BLOG_TONE).strip() or DEFAULT_BLOG_TONE,
        sticker_count=sticker_count,
    )


def save_config(cfg: AppConfig) -> None:
    ensure_directories()
    if not ENV_PATH.exists():
        example_path = BASE_DIR / ".env.example"
        if example_path.exists():
            ENV_PATH.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            ENV_PATH.write_text("", encoding="utf-8")

    set_key(str(ENV_PATH), "GEMINI_API_KEY", cfg.gemini_api_key)
    set_key(str(ENV_PATH), "GEMINI_MODEL", cfg.gemini_model)
    set_key(str(ENV_PATH), "NAVER_BLOG_ID", cfg.naver_blog_id)
    set_key(str(ENV_PATH), "BLOG_TONE", cfg.blog_tone)
    set_key(str(ENV_PATH), "STICKER_COUNT", str(cfg.sticker_count))
