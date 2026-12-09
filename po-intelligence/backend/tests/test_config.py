"""Tests for application settings."""

from app.core.config import Settings


def test_cors_origin_list_parses_comma_separated() -> None:
    """CORS origins string splits into a clean list."""
    settings = Settings(cors_origins="http://localhost:3001, http://127.0.0.1:3001")
    assert settings.cors_origin_list == [
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]


def test_default_ollama_model_is_local_qwen() -> None:
    """Default extraction model must be the configured local Ollama model."""
    settings = Settings()
    assert settings.ollama_extraction_model == "qwen3:14b"
    assert settings.ollama_temperature == 0.0
    assert settings.ollama_thinking is False


def test_auth_stub_defaults() -> None:
    """Stub auth provides a usable default admin user."""
    settings = Settings()
    assert settings.auth_stub_user_role == "admin"
    assert settings.auth_stub_user_id
