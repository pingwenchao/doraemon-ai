"""SenseVoice 标签解析、EnergyVAD 端点检测与唤醒词引擎测试 (#1, #8)。"""

from pathlib import Path
import struct

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.voice.asr import parse_sensevoice_output
from backend.voice.vad import EnergyVAD, SileroVADProvider
from backend.voice.wake import match_wake_phrase, parse_wake_phrases


def _make_pcm16_frame(amplitude: int, samples: int = 320) -> bytes:
    # 生成简单方波避免零过零率或零能量
    vals = [amplitude if (i // 8) % 2 == 0 else -amplitude for i in range(samples)]
    return struct.pack(f"<{samples}h", *vals)


def test_parse_sensevoice_rich_output():
    res = parse_sensevoice_output("<|zh|><|HAPPY|><|Laughter|>今天写代码真开心！")
    assert res["language"] == "zh"
    assert res["emotion"] == "happy"
    assert res["events"] == ["Laughter"]
    assert res["text"] == "今天写代码真开心！"

    sad = parse_sensevoice_output("<|en|><|SAD|><|Sigh|> I am tired.")
    assert sad["language"] == "en"
    assert sad["emotion"] == "sad"
    assert sad["events"] == ["Sigh"]
    assert sad["text"] == "I am tired."


def test_energy_vad_and_silero_fallback():
    vad = EnergyVAD(threshold=0.05, min_speech_frames=2, silence_frames=3)
    quiet = _make_pcm16_frame(100)
    loud = _make_pcm16_frame(8000)

    assert vad.process_frame(quiet)["event"] == "none"
    assert vad.process_frame(loud)["event"] == "none"
    assert vad.process_frame(loud)["event"] == "speech_start"
    assert vad.state == "speaking"

    assert vad.process_frame(quiet)["event"] == "none"
    assert vad.process_frame(quiet)["event"] == "none"
    assert vad.process_frame(quiet)["event"] == "speech_end"
    assert vad.state == "idle"

    silero = SileroVADProvider(threshold=0.05, min_speech_frames=1, silence_frames=1)
    assert silero.process_frame(loud)["event"] == "speech_start"
    assert silero.backend_name in ("silero", "energy")


def test_wake_phrase_matching():
    phrases = parse_wake_phrases("哆啦A梦, 蓝胖子, doraemon, 哆啦a梦")
    assert phrases == ["哆啦A梦", "蓝胖子", "doraemon"]

    hit, cmd = match_wake_phrase("嘿，哆啦a梦，现在几点啦？", phrases)
    assert hit is True
    assert cmd == "现在几点啦？"

    hit2, cmd2 = match_wake_phrase("Doraemon! tell me a joke", phrases)
    assert hit2 is True
    assert cmd2 == "tell me a joke"

    hit3, cmd3 = match_wake_phrase("今天天气真不错", phrases)
    assert hit3 is False
    assert cmd3 == ""


def test_wake_status_endpoint(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        default_provider="ollama",
        tts_provider="none",
        wake_word_phrases="哆啦A梦,蓝胖子",
    )
    app = create_app(
        settings=settings,
        db_path=tmp_path / "wake_test.db",
        enable_reminder_loop=False,
    )
    with TestClient(app) as client:
        resp = client.get("/api/wake/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["phrases"] == ["哆啦A梦", "蓝胖子"]
        assert "openwakeword_installed" in data
