"""配置管理：从 .env 读取运行配置，支持安全的运行时更新与持久化。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "doraemon.db"

VALID_PROVIDERS = ("deepseek", "gemini", "ollama", "custom")
VALID_TTS_PROVIDERS = ("edge", "cosyvoice", "gptsovits", "none")
VALID_ASR_PROVIDERS = ("browser", "sensevoice")
VALID_WAKE_ENGINES = ("browser", "openwakeword")
VALID_MEMORY_BACKENDS = ("hybrid", "sqlite", "mem0")
VALID_AVATAR_MODES = ("svg", "3d", "live2d")

# 允许通过 API 更新并写入 .env 的字段映射：api_field -> (settings_attr, env_key)
CONFIG_FIELD_MAP: dict[str, tuple[str, str]] = {
    "default_provider": ("default_provider", "DEFAULT_PROVIDER"),
    "deepseek_api_key": ("deepseek_api_key", "DEEPSEEK_API_KEY"),
    "deepseek_base_url": ("deepseek_base_url", "DEEPSEEK_BASE_URL"),
    "deepseek_model": ("deepseek_model", "DEEPSEEK_MODEL"),
    "gemini_api_key": ("gemini_api_key", "GEMINI_API_KEY"),
    "gemini_base_url": ("gemini_base_url", "GEMINI_BASE_URL"),
    "gemini_model": ("gemini_model", "GEMINI_MODEL"),
    "ollama_base_url": ("ollama_base_url", "OLLAMA_BASE_URL"),
    "ollama_model": ("ollama_model", "OLLAMA_MODEL"),
    "custom_api_key": ("custom_api_key", "CUSTOM_API_KEY"),
    "custom_base_url": ("custom_base_url", "CUSTOM_BASE_URL"),
    "custom_model": ("custom_model", "CUSTOM_MODEL"),
    "custom_supports_vision": ("custom_supports_vision", "CUSTOM_SUPPORTS_VISION"),
    # TTS (#2)
    "tts_provider": ("tts_provider", "TTS_PROVIDER"),
    "edge_tts_voice": ("edge_tts_voice", "EDGE_TTS_VOICE"),
    "edge_tts_rate": ("edge_tts_rate", "EDGE_TTS_RATE"),
    "edge_tts_pitch": ("edge_tts_pitch", "EDGE_TTS_PITCH"),
    "cosyvoice_url": ("cosyvoice_url", "COSYVOICE_URL"),
    "cosyvoice_mode": ("cosyvoice_mode", "COSYVOICE_MODE"),
    "cosyvoice_prompt_audio": ("cosyvoice_prompt_audio", "COSYVOICE_PROMPT_AUDIO"),
    "cosyvoice_prompt_text": ("cosyvoice_prompt_text", "COSYVOICE_PROMPT_TEXT"),
    "cosyvoice_stream": ("cosyvoice_stream", "COSYVOICE_STREAM"),
    "gptsovits_url": ("gptsovits_url", "GPTSOVITS_URL"),
    "gptsovits_ref_audio": ("gptsovits_ref_audio", "GPTSOVITS_REF_AUDIO"),
    "gptsovits_prompt_text": ("gptsovits_prompt_text", "GPTSOVITS_PROMPT_TEXT"),
    "gptsovits_prompt_lang": ("gptsovits_prompt_lang", "GPTSOVITS_PROMPT_LANG"),
    "gptsovits_text_lang": ("gptsovits_text_lang", "GPTSOVITS_TEXT_LANG"),
    # ASR & VAD (#1)
    "asr_provider": ("asr_provider", "ASR_PROVIDER"),
    "sensevoice_model": ("sensevoice_model", "SENSEVOICE_MODEL"),
    "sensevoice_device": ("sensevoice_device", "SENSEVOICE_DEVICE"),
    "vad_enabled": ("vad_enabled", "VAD_ENABLED"),
    "vad_threshold": ("vad_threshold", "VAD_THRESHOLD"),
    "vad_silence_ms": ("vad_silence_ms", "VAD_SILENCE_MS"),
    # Wake word (#8)
    "wake_word_enabled": ("wake_word_enabled", "WAKE_WORD_ENABLED"),
    "wake_word_engine": ("wake_word_engine", "WAKE_WORD_ENGINE"),
    "wake_word_phrases": ("wake_word_phrases", "WAKE_WORD_PHRASES"),
    "wake_word_model_path": ("wake_word_model_path", "WAKE_WORD_MODEL_PATH"),
    "wake_word_threshold": ("wake_word_threshold", "WAKE_WORD_THRESHOLD"),
    # MCP (#3)
    "mcp_config_path": ("mcp_config_path", "MCP_CONFIG_PATH"),
    # Memory & Proactive (#4)
    "memory_backend": ("memory_backend", "MEMORY_BACKEND"),
    "proactive_care_enabled": ("proactive_care_enabled", "PROACTIVE_CARE_ENABLED"),
    "proactive_cooldown_minutes": ("proactive_cooldown_minutes", "PROACTIVE_COOLDOWN_MINUTES"),
    "dnd_start": ("dnd_start", "DND_START"),
    "dnd_end": ("dnd_end", "DND_END"),
    # Avatar (#6)
    "avatar_mode": ("avatar_mode", "AVATAR_MODE"),
    "avatar_model_url": ("avatar_model_url", "AVATAR_MODEL_URL"),
    # Hardware (#7)
    "device_auth_token": ("device_auth_token", "DEVICE_AUTH_TOKEN"),
    # General
    "user_nickname": ("user_nickname", "USER_NICKNAME"),
}

SECRET_FIELDS = {"deepseek_api_key", "gemini_api_key", "custom_api_key", "device_auth_token"}
BOOL_FIELDS = {
    "custom_supports_vision",
    "cosyvoice_stream",
    "vad_enabled",
    "wake_word_enabled",
    "proactive_care_enabled",
}
FLOAT_FIELDS = {"vad_threshold", "wake_word_threshold"}
INT_FIELDS = {"vad_silence_ms", "proactive_cooldown_minutes"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    default_provider: str = "deepseek"

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    gemini_model: str = "gemini-2.5-flash"

    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "qwen2.5:7b"

    custom_api_key: str = ""
    custom_base_url: str = ""
    custom_model: str = ""
    custom_supports_vision: bool = False

    # TTS (#2)
    tts_provider: str = "edge"
    edge_tts_voice: str = "zh-CN-XiaoyiNeural"
    edge_tts_rate: str = "+5%"
    edge_tts_pitch: str = "+8Hz"
    cosyvoice_url: str = "http://127.0.0.1:9880"
    cosyvoice_mode: str = "zero_shot"
    cosyvoice_prompt_audio: str = ""
    cosyvoice_prompt_text: str = ""
    cosyvoice_stream: bool = True
    gptsovits_url: str = "http://127.0.0.1:9880"
    gptsovits_ref_audio: str = ""
    gptsovits_prompt_text: str = ""
    gptsovits_prompt_lang: str = "zh"
    gptsovits_text_lang: str = "zh"

    # ASR & VAD (#1)
    asr_provider: str = "browser"
    sensevoice_model: str = "iic/SenseVoiceSmall"
    sensevoice_device: str = "cuda:0"
    vad_enabled: bool = False
    vad_threshold: float = 0.035
    vad_silence_ms: int = 1100

    # Wake word (#8)
    wake_word_enabled: bool = False
    wake_word_engine: str = "browser"
    wake_word_phrases: str = "哆啦A梦,哆啦a梦,蓝胖子,doraemon"
    wake_word_model_path: str = ""
    wake_word_threshold: float = 0.5

    # MCP (#3)
    mcp_config_path: str = "mcp_servers.json"

    # Memory & Proactive (#4)
    memory_backend: str = "hybrid"
    proactive_care_enabled: bool = True
    proactive_cooldown_minutes: int = 45
    dnd_start: str = "23:30"
    dnd_end: str = "08:00"

    # Avatar (#6)
    avatar_mode: str = "svg"
    avatar_model_url: str = ""

    # Hardware multi-device auth (#7)
    device_auth_token: str = ""

    user_nickname: str = "大雄"
    host: str = "127.0.0.1"
    port: int = 8765


def get_provider_config(
    settings: Settings, provider_name: str
) -> tuple[str, str, str, bool]:
    """返回 (api_key, base_url, model, supports_vision)。"""
    name = (provider_name or settings.default_provider).strip().lower()
    if name == "deepseek":
        return (
            settings.deepseek_api_key.strip(),
            settings.deepseek_base_url.strip().rstrip("/"),
            settings.deepseek_model.strip(),
            False,
        )
    if name == "gemini":
        return (
            settings.gemini_api_key.strip(),
            settings.gemini_base_url.strip().rstrip("/"),
            settings.gemini_model.strip(),
            True,
        )
    if name == "ollama":
        return (
            "ollama",
            settings.ollama_base_url.strip().rstrip("/"),
            settings.ollama_model.strip(),
            False,
        )
    if name == "custom":
        return (
            settings.custom_api_key.strip(),
            settings.custom_base_url.strip().rstrip("/"),
            settings.custom_model.strip(),
            bool(settings.custom_supports_vision),
        )
    raise ValueError(f"未知的模型提供商: {provider_name}")


def is_provider_configured(settings: Settings, provider_name: str) -> bool:
    name = provider_name.strip().lower()
    if name == "deepseek":
        return bool(settings.deepseek_api_key.strip())
    if name == "gemini":
        return bool(settings.gemini_api_key.strip())
    if name == "ollama":
        return bool(settings.ollama_base_url.strip() and settings.ollama_model.strip())
    if name == "custom":
        return bool(
            settings.custom_base_url.strip() and settings.custom_model.strip()
        )
    return False


def get_safe_status(settings: Settings) -> dict[str, Any]:
    """返回脱敏后的配置状态，绝不暴露原始 API Key。"""
    active = settings.default_provider.strip().lower()
    if active not in VALID_PROVIDERS:
        active = "deepseek"
    _, _, active_model, _ = get_provider_config(settings, active)
    return {
        "default_provider": active,
        "active_model": active_model,
        "user_nickname": settings.user_nickname,
        "providers": {
            "deepseek": {
                "label": "DeepSeek",
                "configured": is_provider_configured(settings, "deepseek"),
                "base_url": settings.deepseek_base_url,
                "model": settings.deepseek_model,
                "supports_vision": False,
            },
            "gemini": {
                "label": "Gemini",
                "configured": is_provider_configured(settings, "gemini"),
                "base_url": settings.gemini_base_url,
                "model": settings.gemini_model,
                "supports_vision": True,
            },
            "ollama": {
                "label": "Ollama (本地)",
                "configured": is_provider_configured(settings, "ollama"),
                "base_url": settings.ollama_base_url,
                "model": settings.ollama_model,
                "supports_vision": False,
            },
            "custom": {
                "label": "自定义 OpenAI",
                "configured": is_provider_configured(settings, "custom"),
                "base_url": settings.custom_base_url,
                "model": settings.custom_model,
                "supports_vision": bool(settings.custom_supports_vision),
            },
        },
        "tts": {
            "provider": settings.tts_provider,
            "edge_tts_voice": settings.edge_tts_voice,
            "edge_tts_rate": settings.edge_tts_rate,
            "edge_tts_pitch": settings.edge_tts_pitch,
            "cosyvoice_url": settings.cosyvoice_url,
            "cosyvoice_mode": settings.cosyvoice_mode,
            "cosyvoice_prompt_audio": settings.cosyvoice_prompt_audio,
            "cosyvoice_prompt_text": settings.cosyvoice_prompt_text,
            "cosyvoice_stream": bool(settings.cosyvoice_stream),
            "gptsovits_url": settings.gptsovits_url,
            "gptsovits_ref_audio": settings.gptsovits_ref_audio,
            "gptsovits_prompt_text": settings.gptsovits_prompt_text,
            "gptsovits_prompt_lang": settings.gptsovits_prompt_lang,
            "gptsovits_text_lang": settings.gptsovits_text_lang,
        },
        "asr": {
            "provider": settings.asr_provider,
            "sensevoice_model": settings.sensevoice_model,
            "sensevoice_device": settings.sensevoice_device,
        },
        "vad": {
            "enabled": bool(settings.vad_enabled),
            "threshold": float(settings.vad_threshold),
            "silence_ms": int(settings.vad_silence_ms),
        },
        "wake": {
            "enabled": bool(settings.wake_word_enabled),
            "engine": settings.wake_word_engine,
            "phrases": settings.wake_word_phrases,
            "model_path": settings.wake_word_model_path,
            "threshold": float(settings.wake_word_threshold),
        },
        "mcp_config_path": settings.mcp_config_path,
        "memory_backend": settings.memory_backend,
        "proactive": {
            "enabled": bool(settings.proactive_care_enabled),
            "cooldown_minutes": int(settings.proactive_cooldown_minutes),
            "dnd_start": settings.dnd_start,
            "dnd_end": settings.dnd_end,
        },
        "avatar": {
            "mode": settings.avatar_mode,
            "model_url": settings.avatar_model_url,
        },
        "device_auth_enabled": bool(settings.device_auth_token.strip()),
    }


def _upsert_env_file(env_path: Path, kv_updates: dict[str, str]) -> None:
    """安全更新 .env 文件，保留注释和无关行。"""
    if not kv_updates:
        return

    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = dict(kv_updates)
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            new_lines.append(f"{key}={remaining.pop(key)}")
        else:
            new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def update_runtime_config(
    settings: Settings,
    updates: dict[str, Any],
    persist_env: bool = True,
    env_path: Path = ENV_PATH,
) -> dict[str, Any]:
    """更新内存中的 Settings 并可选持久化至 .env。"""
    env_kv: dict[str, str] = {}

    for api_field, raw_value in updates.items():
        if api_field not in CONFIG_FIELD_MAP or raw_value is None:
            continue

        attr_name, env_key = CONFIG_FIELD_MAP[api_field]

        # 对密钥字段，空字符串表示保持原值不变（避免前端留空误清空）
        if api_field in SECRET_FIELDS and isinstance(raw_value, str):
            if raw_value.strip() == "":
                continue
            value: Any = raw_value.strip()
        elif api_field == "default_provider":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_PROVIDERS:
                raise ValueError(f"不支持的提供商: {candidate}")
            value = candidate
        elif api_field == "tts_provider":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_TTS_PROVIDERS:
                raise ValueError(f"不支持的 TTS 提供商: {candidate}")
            value = candidate
        elif api_field == "asr_provider":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_ASR_PROVIDERS:
                raise ValueError(f"不支持的 ASR 提供商: {candidate}")
            value = candidate
        elif api_field == "wake_word_engine":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_WAKE_ENGINES:
                raise ValueError(f"不支持的唤醒词引擎: {candidate}")
            value = candidate
        elif api_field == "memory_backend":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_MEMORY_BACKENDS:
                raise ValueError(f"不支持的记忆后端: {candidate}")
            value = candidate
        elif api_field == "avatar_mode":
            candidate = str(raw_value).strip().lower()
            if candidate not in VALID_AVATAR_MODES:
                raise ValueError(f"不支持的形象渲染模式: {candidate}")
            value = candidate
        elif api_field in BOOL_FIELDS:
            if isinstance(raw_value, bool):
                value = raw_value
            else:
                value = str(raw_value).strip().lower() in ("true", "1", "yes", "on")
        elif api_field in FLOAT_FIELDS:
            try:
                value = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{api_field} 必须是数字") from exc
        elif api_field in INT_FIELDS:
            try:
                value = int(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{api_field} 必须是整数") from exc
        else:
            value = str(raw_value).strip()

        setattr(settings, attr_name, value)
        env_kv[env_key] = (
            ("true" if value else "false") if isinstance(value, bool) else str(value)
        )

    if persist_env and env_kv:
        _upsert_env_file(env_path, env_kv)

    return get_safe_status(settings)


def load_settings() -> Settings:
    """加载配置（如果 .env 不存在则使用默认值和环境变量）。"""
    if ENV_PATH.exists():
        _ = dotenv_values(ENV_PATH)
    return Settings()
