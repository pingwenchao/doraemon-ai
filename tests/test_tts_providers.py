"""TTS 流式适配、Payload 构建、健康检查与试听接口测试 (#2)。"""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.voice.tts import (
    CosyVoiceHTTPProvider,
    GPTSoVITSHTTPProvider,
)


def test_cosyvoice_and_gptsovits_payloads():
    cv = CosyVoiceHTTPProvider(
        base_url="http://127.0.0.1:9880/",
        mode="zero_shot",
        prompt_audio="ref.wav",
        prompt_text="你好呀",
        stream=True,
    )
    p = cv.build_payload("测试一下")
    assert p == {
        "text": "测试一下",
        "mode": "zero_shot",
        "stream": True,
        "prompt_audio": "ref.wav",
        "prompt_text": "你好呀",
    }

    gs = GPTSoVITSHTTPProvider(
        base_url="http://127.0.0.1:9880",
        ref_audio_path="dora.wav",
        prompt_text="铜锣烧真好吃",
        prompt_lang="zh",
        text_lang="zh",
    )
    p2 = gs.build_payload("交给我吧")
    assert p2 == {
        "text": "交给我吧",
        "text_lang": "zh",
        "prompt_lang": "zh",
        "media_type": "wav",
        "ref_audio_path": "dora.wav",
        "prompt_text": "铜锣烧真好吃",
    }


@pytest.mark.asyncio
async def test_cosyvoice_streaming_chunks_and_offline_health():
    cv = CosyVoiceHTTPProvider(base_url="http://127.0.0.1:19999", stream=True)

    # 模拟流式 HTTP 响应分片
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {"content-type": "audio/wav"}

    async def _aiter_bytes():
        yield b"chunk1_"
        yield b"chunk2"

    mock_resp.aiter_bytes = _aiter_bytes

    mock_stream_ctx = AsyncMock()
    mock_stream_ctx.__aenter__.return_value = mock_resp
    mock_stream_ctx.__aexit__.return_value = None

    mock_client = MagicMock()
    mock_client.stream.return_value = mock_stream_ctx
    mock_client_ctx = AsyncMock()
    mock_client_ctx.__aenter__.return_value = mock_client
    mock_client_ctx.__aexit__.return_value = None

    with patch("backend.voice.tts.httpx.AsyncClient", return_value=mock_client_ctx):
        audio, mime = await cv.synthesize("你好")
        assert audio == b"chunk1_chunk2"
        assert mime == "audio/wav"

    # 离线健康检查优雅降级
    hc = await cv.health_check()
    assert hc["ok"] is False
    assert hc["provider"] == "cosyvoice"


def test_tts_health_and_test_endpoints(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        default_provider="ollama",
        tts_provider="none",
    )
    app = create_app(
        settings=settings,
        db_path=tmp_path / "tts_test.db",
        enable_reminder_loop=False,
    )
    with TestClient(app) as client:
        r_health = client.get("/api/tts/health")
        assert r_health.status_code == 200
        assert r_health.json()["provider"] == "none"

        r_test = client.post("/api/tts/test", json={"text": "测试"})
        assert r_test.status_code == 200
        assert r_test.json()["ok"] is False
