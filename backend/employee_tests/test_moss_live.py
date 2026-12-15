import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.employee import moss_live
from app.employee.volcengine_voice import SpeechError


@pytest.fixture(autouse=True)
def isolate_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("MOSS_API_KEY_FILE", str(tmp_path / "key"))


def test_key_rotation(tmp_path, monkeypatch):
    monkeypatch.delenv("MOSS_API_KEY", raising=False)
    assert not moss_live.configured()
    (tmp_path / "key").write_text("temporary-test-value")
    assert moss_live.configured()
    (tmp_path / "key").write_text("")
    assert not moss_live.configured()


def socket(monkeypatch, events):
    ws = AsyncMock()
    ws.recv.side_effect = [
        json.dumps({"action": "session_attached"}),
        json.dumps({"action": "media.configured", "data": {"output_audio": {"format": "mp3"}}}),
        *(json.dumps(e) if isinstance(e, dict) else e for e in events),
        json.dumps({"action": "session.closed"}),
    ]
    monkeypatch.setenv("MOSS_API_KEY", "test-only")
    monkeypatch.setattr(moss_live, "connect", AsyncMock(return_value=ws))
    return ws


def test_moss_transcription(monkeypatch):
    done = {"action": "input.transcript.done", "data": {"text": "Mono，谁负责？", "turn": "1"}}
    ws = socket(
        monkeypatch,
        [
            {"action": "input.transcript.updated", "data": {"text": "Mono"}},
            b"unrequested speech",
            done,
            done,
        ],
    )

    async def run():
        stream = moss_live.MossASR()
        await stream.open()
        await stream.send(bytes(3200))
        packets = [packet["result"]["utterances"][0] async for packet, last in stream.results()]
        assert [u["definite"] for u in packets] == [False, True]
        assert packets[-1]["text"] == "Mono，谁负责？"
        assert packets[-1]["end_time"] == 100
        assert ws.send.await_args_list[-1].args == (bytes(3200),)
        assert "test-only" not in str(ws.send.await_args_list)
        assert (
            moss_live.connect.await_args.kwargs["additional_headers"]["Authorization"]
            == "Bearer test-only"
        )

    asyncio.run(run())


def test_moss_tts(monkeypatch):
    end = {"action": "response.audio.done"}
    ws = socket(monkeypatch, [b"mp3", end, b"tail", end])

    async def run():
        assert [b async for b in moss_live.synthesize_stream("好" * 2001)] == [b"mp3", b"tail"]

    asyncio.run(run())
    actions = [json.loads(c.args[0]) for c in ws.send.await_args_list]
    assert [a["action"] for a in actions] == [
        "attach_session",
        "media.configure",
        "response.create",
        "response.create",
        "session.close",
    ]
    assert [len(a["response"]["speech"]) for a in actions[2:4]] == [2000, 1]


def test_missing_key_never_connects(monkeypatch):
    monkeypatch.delenv("MOSS_API_KEY", raising=False)
    monkeypatch.setattr(moss_live, "connect", AsyncMock())
    with pytest.raises(SpeechError, match="MOSS_NOT_CONFIGURED"):
        asyncio.run(moss_live.session())
    moss_live.connect.assert_not_called()
