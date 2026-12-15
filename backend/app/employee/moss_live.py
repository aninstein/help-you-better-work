"""MOSS-Live 1.1. Only Mono's authorized replies are forwarded to playback."""

import asyncio
import json
import os
import uuid
from contextlib import suppress
from pathlib import Path

from websockets.asyncio.client import connect

from .volcengine_voice import SpeechError

ENDPOINT = "wss://api.mosi.cn/v1/realtime?model=moss-live-1.1"


def api_key():
    path = Path(os.getenv("MOSS_API_KEY_FILE") or ".runtime/secrets/moss-api-key")
    try:
        if path.is_file():
            return path.read_text().strip() or os.getenv("MOSS_API_KEY", "").strip()
    except (OSError, UnicodeError):
        return ""
    return os.getenv("MOSS_API_KEY", "").strip()


def configured():
    return bool(api_key())


def failure():
    return SpeechError("MOSS_UNAVAILABLE", "MOSS-Live 连接失败，请检查服务端密钥、额度和网络。")


async def receive(ws):
    frame = await ws.recv()
    if isinstance(frame, bytes):
        return frame
    event = json.loads(frame)
    if event.get("action") == "error" or (event.get("data") or {}).get("error"):
        raise failure()
    return event


async def session():
    key = api_key()
    if not key:
        raise SpeechError("MOSS_NOT_CONFIGURED", "请在服务端本地 .env 配置 MOSS_API_KEY。")
    ws = None
    try:
        async with asyncio.timeout(16):
            ws = await connect(
                ENDPOINT,
                additional_headers={"Authorization": "Bearer " + key},
                close_timeout=2,
                open_timeout=8,
            )
            for request, receipt in (
                ({"action": "attach_session", "delegation": {"type": "none"}}, "session_attached"),
                (
                    {
                        "action": "media.configure",
                        "playback": "server",
                        "input_audio": {"format": "pcm16"},
                        "output_audio": {"format": "mp3", "sample_rate": 24000},
                    },
                    "media.configured",
                ),
            ):
                await ws.send(json.dumps(request))
                while True:
                    event = await receive(ws)
                    if isinstance(event, dict) and event.get("action") == receipt:
                        if (
                            receipt == "media.configured"
                            and event["data"]["output_audio"]["format"] != "mp3"
                        ):
                            raise failure()
                        break
            return ws
    except BaseException as exc:
        if ws:
            await ws.close()
        if isinstance(exc, Exception):
            raise failure() from None
        raise


async def shutdown(ws):
    with suppress(Exception):
        async with asyncio.timeout(2):
            await ws.send(json.dumps({"action": "session.close"}))
            while True:
                event = await receive(ws)
                if isinstance(event, dict) and event.get("action") == "session.closed":
                    break
    await ws.close()


class MossASR:
    """Adapt final turn IDs to the call queue. Boundaries are approximate PCM offsets."""

    def __init__(self):
        self.socket = None
        self.session_id = uuid.uuid4().hex
        self.sent = 0
        self.finished = False

    async def open(self):
        self.socket = await session()

    async def send(self, pcm):
        self.sent += len(pcm)
        await self.socket.send(pcm)

    async def finish(self, pcm):
        if pcm:
            await self.send(pcm)
        # Allow the service to finalize the last utterance before closing.
        for _ in range(12):
            await self.socket.send(bytes(3200))
            await asyncio.sleep(0.1)
        self.finished = True
        await self.socket.send(json.dumps({"action": "session.close"}))

    async def close(self):
        if self.socket:
            if self.finished:
                await self.socket.close()
            else:
                await shutdown(self.socket)

    async def results(self):
        seen = set()
        start = 0
        while True:
            event = await receive(self.socket)
            if isinstance(event, bytes):
                # Ignore spontaneous replies. Only application-approved speech is played.
                continue
            action = event.get("action")
            if action == "session.closed":
                return
            if action not in ("input.transcript.updated", "input.transcript.done"):
                continue
            data = event["data"]
            text = data.get("text", "").strip()
            final = action == "input.transcript.done"
            turn = data.get("turn")
            if not text or (turn is not None and turn in seen):
                continue
            end = max(start + 1, self.sent // 32)
            utterance = {"text": text, "start_time": start, "end_time": end, "definite": final}
            if final:
                start = end
                if turn is not None:
                    seen.add(turn)
            yield {"result": {"text": text, "utterances": [utterance]}}, False


async def synthesize_stream(text):
    """Use a separate speech-only session so spontaneous audio cannot leak into a reply."""
    ws = await session()
    try:
        for index in range(0, len(text), 2000):
            await ws.send(
                json.dumps(
                    {
                        "action": "response.create",
                        "response": {"speech": text[index : index + 2000]},
                    }
                )
            )
            got_audio = False
            while True:
                frame = await asyncio.wait_for(receive(ws), 20)
                if isinstance(frame, bytes):
                    if frame:
                        got_audio = True
                        yield frame
                elif frame.get("action") == "response.audio.done":
                    if not got_audio:
                        raise failure()
                    break
                elif frame.get("action") in ("response.audio.stop", "session.closed"):
                    raise failure()
    except Exception:
        raise failure() from None
    finally:
        await shutdown(ws)
