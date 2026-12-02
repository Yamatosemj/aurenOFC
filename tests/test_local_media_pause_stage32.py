"""Pausa textual deterministica, sem provider nem efeito real de midia."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from core.harness import AurenHarness
from core.harness_runtime import SessionContext
from core.intent_verification import proposta_simples_exata
from core.local_decision import LocalDecisionEngine
from core.permission_manager import PermissionLevel, PermissionManager
from core.session import SessionContextManager
from core.task_manager import TaskState
from core.task_trace import TaskTraceStore
from core.tool_result import ToolResult
from tools import fast_paths, windows_media
from tools.dispatcher import executar_ferramenta


@pytest.mark.parametrize("phrase", [
    "pausa", "Pause!", "pausar", "Pausa a musica, por favor!",
    "Auren, pause a midia agora", "por favor pause a reproducao",
    "dê uma pausa na faixa", "coloque o vídeo em pausa",
    "quero que você pause a música", "pause a música que está tocando",
])
def test_unambiguous_pause_phrases_use_local_choice(phrase):
    decision = LocalDecisionEngine().choice(phrase)
    assert decision.choice == "pause_media"
    assert decision.arguments == {"acao": "pausar"}
    proposals = fast_paths.planejar_comando_rapido(phrase)
    assert len(proposals) == 1
    assert proposals[0].name == "controle_midia_windows"
    assert json.loads(proposals[0].arguments) == {"acao": "pausar"}
    assert proposta_simples_exata(phrase, proposals, [])


@pytest.mark.parametrize("phrase", [
    "nao pause a musica", "nao quero que pause a musica",
    "voce pode pausar a musica?", "como pausar a musica?",
    "pausa a musica?", "alternar play/pause", "play pause",
    "toque a musica", "retome a reproducao", "pare a musica",
    "pausa a musica ou toque outra", "pause a musica e abra o navegador",
    "pause a musica do Spotify", '"pause a musica"',
    "Auren, não pause a mídia", "pode pausar a música",
])
def test_other_phrases_are_not_deterministic_pause_orders(phrase):
    assert LocalDecisionEngine().choice(phrase).choice != "pause_media"


@pytest.mark.parametrize("phrase", [
    "“pausa a música”", "‘pause a música’", "«pause a música»",
    "＂pause a música＂", "pausa a música？", "pausa a música﹖",
    "pausa a música؟", "¿pausa a música", "pausa a música‽",
])
def test_unicode_quotes_and_questions_cannot_authorize_local_pause(phrase):
    proposal = SimpleNamespace(name="controle_midia_windows", arguments='{"acao":"pausar"}')
    assert LocalDecisionEngine().choice(phrase).choice != "pause_media"
    assert fast_paths.planejar_comando_rapido(phrase) == []
    assert not proposta_simples_exata(phrase, [proposal], [])


def _harness(tmp_path, monkeypatch, manager, provider_calls):
    monkeypatch.setattr(
        "core.harness._create_chat_session",
        lambda: SessionContext("chat-sintetico", tmp_path / "chat.log"),
    )
    monkeypatch.setattr("core.harness._write_log", lambda *_args, **_kwargs: None)
    store = TaskTraceStore(tmp_path / "trace.sqlite3")

    def no_provider(*_args, **_kwargs):
        provider_calls.append("provider")
        raise AssertionError("provider nao deve ser chamado")

    def no_verifier(*_args, **_kwargs):
        provider_calls.append("verificador")
        raise AssertionError("verificador nao deve ser chamado")

    dispatch = lambda item: executar_ferramenta(item, manager, None)
    harness = AurenHarness(
        criar_resposta=no_provider,
        executar_ferramenta=dispatch,
        mostrar_uso=lambda: None,
        obter_chamadas=lambda _response: [],
        comando_rapido=lambda phrase: fast_paths.comando_rapido(phrase, dispatch),
        iniciar_tarefa=manager.iniciar_tarefa,
        apos_tarefa=None,
        fechar=lambda: None,
        verificar_intencao=no_verifier,
        planejar_atalho=fast_paths.planejar_comando_rapido,
        permission_manager=manager,
        context=SessionContextManager(),
        trace_store=store,
    )
    return harness, store


@pytest.mark.parametrize("result,expected_state,expected_task_state", [
    (ToolResult.success("Pausa confirmada.", data={"estado": "pausa_confirmada", "comando_enviado": True}),
     "Pausa confirmada.", TaskState.COMPLETED),
    (ToolResult.success("A midia ja estava pausada.", data={"estado": "ja_pausada", "comando_enviado": False}),
     "A midia ja estava pausada.", TaskState.COMPLETED),
    (ToolResult.failure("A pausa nao foi confirmada.", error_code="media_state_unknown",
                        data={"estado": "desconhecido", "comando_enviado": True}),
     "A pausa nao foi confirmada.", TaskState.FAILED),
    (ToolResult.failure("Mais de uma sessao esta reproduzindo.", error_code="media_session_ambiguous",
                        data={"estado": "falha"}),
     "Mais de uma sessao esta reproduzindo.", TaskState.FAILED),
])
def test_harness_pause_uses_dispatcher_once_without_provider(
    tmp_path, monkeypatch, result, expected_state, expected_task_state,
):
    monkeypatch.delenv("AUREN_EXPERIMENT_CAPABILITY_AUDIO", raising=False)
    effects = []
    monkeypatch.setattr(windows_media, "pausar_midia_windows", lambda: effects.append(1) or result)
    manager = PermissionManager()
    provider_calls = []
    harness, store = _harness(tmp_path, monkeypatch, manager, provider_calls)

    handled, response = harness.processar_mensagem("Pausa a musica, por favor!")

    text = response if isinstance(response, str) else response.output_text
    assert handled is True
    assert expected_state in text
    assert len(effects) == 1
    assert provider_calls == []
    snapshot = harness.current_task()
    assert snapshot.state is expected_task_state
    trace = store.get_task(snapshot.task_id)
    assert trace["model_rounds"] == 0
    assert [span for span in store.get_spans(snapshot.task_id) if span["category"] == "provider"] == []


def test_permission_block_stops_pause_without_provider(tmp_path, monkeypatch):
    effects = []
    monkeypatch.setattr(windows_media, "pausar_midia_windows", lambda: effects.append(1))
    manager = PermissionManager()
    manager.policy["windows.audio.control"] = PermissionLevel.BLOCKED
    provider_calls = []
    harness, store = _harness(tmp_path, monkeypatch, manager, provider_calls)

    handled, response = harness.processar_mensagem("pause a musica")

    text = response if isinstance(response, str) else response.output_text
    assert handled is True
    assert "ACAO NAO EXECUTADA" in text
    assert effects == []
    assert provider_calls == []
    assert harness.current_task().state is TaskState.FAILED
    assert store.get_task(harness.current_task().task_id)["model_rounds"] == 0


def test_executor_exception_is_terminal_without_provider_or_retry(tmp_path, monkeypatch):
    effects = []

    def broken_pause():
        effects.append(1)
        raise RuntimeError("falha sintetica apos a tentativa")

    monkeypatch.setattr(windows_media, "pausar_midia_windows", broken_pause)
    manager = PermissionManager()
    provider_calls = []
    harness, store = _harness(tmp_path, monkeypatch, manager, provider_calls)

    handled, response = harness.processar_mensagem("pause a música")

    text = response if isinstance(response, str) else response.output_text
    assert handled is True
    assert "Falha ao executar" in text
    assert effects == [1]
    assert provider_calls == []
    assert harness.current_task().state is TaskState.FAILED
    assert store.get_task(harness.current_task().task_id)["model_rounds"] == 0
