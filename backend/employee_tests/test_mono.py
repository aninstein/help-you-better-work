"""Offline routing and speech-contract tests, no microphone or provider credentials."""

import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.employee import repository, voice_stream
from app.employee.memory_context import assemble
from app.employee.mono import MonoCall, Turn, notes
from app.employee.web import Input


@pytest.mark.parametrize(
    "text",
    [
        "我们问问 Mono 吧",
        "让 Mono 帮我查一下",
        "Mono 的答案是多少？",
        "Mono是哪个团队做的？",
        "Mono 说了什么？",
        "Mono，别查了",
        "Mono，不用帮我了",
        "Mono 已经完成了吗？",
        "monopoly 的规则是什么？",
        "他说，Mono 帮忙查数据",
        "小王，今天的收入是多少？",
        "刚才叫的是谁，问问 Mono",
        "Mono，大家怎么看？",
        "Mono，你好厉害",
    ],
)
def test_bystander(text):
    assert MonoCall().route(text) == Turn()


@pytest.mark.parametrize(
    "text",
    [
        "嘿，ＭＯＮＯ，帮我查昨天的收入",
        "Mo No 总结一下",
        "莫诺，列出待办",
        "谁负责上线，Mono？",
        "Mono，刚才定了什么？",
        "Mono这个指标是多少",
        "Mono，把刚刚的决定整理成表格。",
        "Hey Mono, check sales",
        "Mono，查一下",
    ],
)
def test_addressed(text):
    assert MonoCall().route(text).request


def test_one_shot_wake():
    call = MonoCall()
    assert call.route("Mono！", at=1, speaker="a").wake
    assert not call.route("查一下", at=2, speaker="b").request
    assert not call.route("查一下", at=3, speaker="a").request
    assert call.route("Mono", at=4).wake
    assert not call.route("查一下", at=8.1).request
    assert call.route("Mono，在吗？", at=10, end=12).wake
    assert call.route("查一下", at=15, end=24).request
    assert not call.route("查一下", at=25).request


def test_drafts_in_current_context():
    text = "决定周五上线。小王负责回归。收入增长了15%。谁来验收？"
    cards = notes(text)
    assert {c["topic"] for c in cards} == {"决定", "待办", "时间", "数据", "待确认"}
    assert all(c["draft"] in text for c in cards)
    message = assemble(
        "owner",
        [dict(id="1", role="participant", text=text, revision=1, metadata={"notes": cards})],
        dict(id="2", text="Mono，谁负责？"),
    )
    assert "候选原话：小王负责回归" in message
    assert "候选原话：收入" not in message


@pytest.fixture
def submit(monkeypatch):
    from app.employee import answer_policy

    conn = MagicMock()
    conn.execute.return_value.mappings.return_value.first.return_value = None
    conn.execute.return_value.first.return_value = None
    monkeypatch.setattr(repository, "transaction", lambda: nullcontext(conn))
    monkeypatch.setattr(
        repository,
        "thread_access",
        lambda *a, **kw: ({"id": "t", "next_seq": 1, "title": "通话"}, {"owner_user_id": "u"}),
    )
    monkeypatch.setattr(answer_policy, "match_input", lambda *a: None)
    run = MagicMock(return_value={"id": "r", "status": "queued"})
    monkeypatch.setattr(repository, "queue_run", run)

    def accept(text):
        body = Input.model_validate({"input": {"kind": "transcript", "text": text}})
        return repository.submit_input(
            {"id": "u"}, "t", body, "key", mono_turn=MonoCall().route(text)
        )

    return accept, run, conn


def test_record_without_run(submit):
    accept, run, _ = submit
    result = accept("小陈负责测试")
    assert result["input_record"]["metadata"]["notes"][0]["topic"] == "待办"
    assert not result["run_id"] and not result["acknowledgement"]
    assert accept("Mono")["acknowledgement"]["text"] == "我在。"
    run.assert_not_called()


def test_duration_and_queue(submit):
    accept, run, conn = submit
    short = accept("Mono，查一下销量")
    assert short["estimated_seconds"] <= 10 and short["acknowledgement"]["locale"] == "zh"
    long = accept("Mono，分析销量趋势并生成报告")
    assert long["estimated_seconds"] > 10 and long["acknowledgement"]["locale"] == "zh-long"
    conn.execute.return_value.first.return_value = ("busy",)
    assert accept("Mono，查一下销量")["estimated_seconds"] > 10
    assert run.call_count == 3


def test_cloud_repeated_packets_and_partial_do_not_trigger(monkeypatch):
    sent, turns = [], []
    done = asyncio.Event()

    class Stream:
        session_id = "s"

        def __init__(self, user):
            pass

        async def open(self):
            pass

        async def finish(self, data):
            pass

        async def close(self):
            pass

        async def results(self):
            first = dict(text="大家下周再看", start_time=0, end_time=500, definite=True)
            second = dict(text="Mono，查一下销量", start_time=600, end_time=1800)
            for definite in (False, True, True):
                yield (
                    {
                        "result": {
                            "text": second["text"],
                            "utterances": [first, dict(second, definite=definite)],
                        }
                    },
                    False,
                )
            done.set()
            await finish.wait()

    finish = asyncio.Event()

    class Socket:
        async def send_json(self, data):
            sent.append(data)

        async def receive(self):
            await done.wait()
            while len(turns) < 2:
                await asyncio.sleep(0.001)
            finish.set()
            return {"type": "websocket.disconnect"}

        async def close(self):
            pass

    def submit(*args, mono_turn):
        turns.append(mono_turn)
        return {"run_id": "r" if mono_turn.request else None, "record_id": "rec"}

    actor = {"id": "u", "auth_version": 1}
    monkeypatch.setattr(voice_stream, "VolcASR", Stream)
    monkeypatch.setattr(voice_stream.auth, "session_user", lambda request: actor)
    monkeypatch.setattr(repository, "submit_input", submit)
    request = SimpleNamespace(query_params={"mode": "mono"})
    asyncio.run(
        asyncio.wait_for(voice_stream.cloud_session(Socket(), request, actor, thread_id="t"), 3)
    )
    assert [bool(t.request) for t in turns] == [False, True]
    assert all(not event.get("activity") for event in sent)


def test_prediction_requires_verbatim_evidence(monkeypatch):
    from app.employee import mono_prediction

    client = MagicMock()
    monkeypatch.setattr(mono_prediction, "json_client", lambda: client)
    client.invoke.return_value.content = '{"question":"新版代号是什么？","quote":"代号是飞鸟"}'
    assert mono_prediction.predict("新版代号是蓝天") is None
    card = mono_prediction.predict("新版代号是飞鸟")
    assert card["draft"] == "代号是飞鸟"
    message = assemble(
        "owner",
        [
            dict(
                id="1",
                role="participant",
                text="新版代号是飞鸟",
                revision=1,
                metadata={"notes": [card]},
            )
        ],
        dict(id="2", text="Mono，新版的代号是什么？"),
    )
    assert "候选原话：代号是飞鸟" in message


def test_prediction_is_bounded(monkeypatch):
    from app.employee import mono_prediction

    enrich = MagicMock()
    monkeypatch.setattr(mono_prediction, "enrich", enrich)

    async def run():
        predictions = mono_prediction.Predictions()
        for role in ("user", "participant", "participant"):
            predictions.offer({}, {"input_record": {"role": role, "text": "小王会负责新版的测试"}})
        await predictions.task
        predictions.offer(
            {}, {"input_record": {"role": "participant", "text": "小李负责数据库的部署"}}
        )

    asyncio.run(run())
    enrich.assert_called_once()


def test_local_socket_routes_audio(monkeypatch):
    from fastapi.testclient import TestClient

    from app.employee import voice
    from app.employee.web import app

    actor = {"id": "u", "auth_version": 1}
    monkeypatch.setattr(voice.auth, "origin_check", lambda request: None)
    monkeypatch.setattr(voice.auth, "session_user", lambda request: actor)
    monkeypatch.setattr(voice, "transaction", lambda: nullcontext(None))
    monkeypatch.setattr(repository, "thread_access", lambda *a, **kw: None)
    monkeypatch.setattr(voice.cloud_voice, "provider", lambda *args: "local")
    monkeypatch.setattr(voice, "publish_file", lambda *a: None)
    turns = []

    def accept(*args, mono_turn):
        turns.append(mono_turn)
        return {"run_id": "run" if mono_turn.request else None, "record_id": "rec"}

    monkeypatch.setattr(repository, "submit_input", accept)
    phrases = iter(["会议开始", "Mono", "查下销量"])
    monkeypatch.setattr(voice, "transcribe_bytes", lambda content: next(phrases))
    with TestClient(app).websocket_connect(
        "/api/v1/threads/t/voice?mode=mono", headers={"Origin": "http://testserver"}
    ) as socket:
        assert socket.receive_json()["provider"] == "local"
        for expected in (None, None, "run"):
            socket.send_bytes(b"\x00\x20" * 5000)
            socket.send_json({"type": "audio.commit"})
            for _ in range(4):
                data = socket.receive_json()
                if data["type"] == "transcript.final":
                    break
                assert data["type"] in {"transcript.processing", "transcript.queued"}
            assert data["run_id"] == expected
    assert turns[1].wake
