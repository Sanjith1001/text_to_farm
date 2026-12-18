from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'farm.db').as_posix()}"
    # Short-term memory: LangGraph checkpoints (chat history, draft, pending question) per session.
    # Empty = keep in RAM only (tests).
    memory_db_path: str = (BACKEND_DIR / "memory.db").as_posix()
    history_keep_messages: int = 10      # recent messages kept word for word
    summarize_after_messages: int = 16   # beyond this, older messages are folded into a summary
    max_user_facts: int = 30             # long-term facts kept per user (oldest dropped)

    groq_api_key: str = ""
    groq_model_router: str = "openai/gpt-oss-20b"
    groq_model_responder: str = "openai/gpt-oss-120b"
    groq2_api_key: str = ""  # "Groq 2": second key, same models as Groq

    gemini_api_key: str = ""
    gemini_model_router: str = "gemini-3.1-flash-lite"
    gemini_model_responder: str = "gemini-3.1-flash-lite"

    default_llm_provider: str = "groq"
    llm_timeout_seconds: float = 60.0


settings = Settings()
