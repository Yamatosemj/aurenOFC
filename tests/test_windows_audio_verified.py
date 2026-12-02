"""Endpoint Core Audio sintetico; nenhum teste acessa o dispositivo real."""

from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from types import SimpleNamespace

import pytest

from core.harness import AurenHarness
from core.permission_manager import PermissionLevel, PermissionManager
from core.tool_result import ToolResult
from tools import windows_audio
from tools import dispatcher
from tools.dispatcher import executar_ferramenta
from voice.speech_response import SpeechResponseFormatter


@pytest.fixture
def endpoint(monkeypatch):
    state = {
        "volume": 0.37,
        "mute": False,
        "post_volume": None,
        "post_mute": None,
        "set_volume_calls": 0,
        "set_mute_calls": 0,
        "fail_get_volume": False,
        "fail_get_mute": False,
        "fail_after_volume_set": False,
        "fail_after_mute_set": False,
        "set_volume_hr": 0,
        "set_mute_hr": 0,
        "set_volume_raise": False,
        "set_mute_raise": False,
        "handles": [],
    }

    class FakeContext:
        def __enter__(self):
            self.handle = object()
            state["handles"].append(self.handle)
            return self.handle

        def __exit__(self, *_args):
            return False

    def call(handle, index, _restype, _argtypes, *args):
        assert handle is state["handles"][-1]
        if index == windows_audio._AUDIO_ENDPOINT_METHOD_GET_MASTER_VOLUME_SCALAR:
            if state["fail_get_volume"] or (
                state["fail_after_volume_set"] and state["set_volume_calls"]
            ):
                raise OSError("leitura do volume falhou")
            ctypes.cast(args[0], ctypes.POINTER(ctypes.c_float)).contents.value = state["volume"]
            return 0
        if index == windows_audio._AUDIO_ENDPOINT_METHOD_GET_MUTE:
            if state["fail_get_mute"] or (
                state["fail_after_mute_set"] and state["set_mute_calls"]
            ):
                raise OSError("leitura do mudo falhou")
            ctypes.cast(args[0], ctypes.POINTER(wintypes.BOOL)).contents.value = state["mute"]
            return 0
        if index == windows_audio._AUDIO_ENDPOINT_METHOD_SET_MASTER_VOLUME_SCALAR:
            state["set_volume_calls"] += 1
            if state["set_volume_raise"]:
                raise OSError("envio do volume falhou")
            if state["set_volume_hr"]:
                return state["set_volume_hr"]
            state["volume"] = (
                state["post_volume"] if state["post_volume"] is not None else float(args[0].value)
            )
            return 0
        if index == windows_audio._AUDIO_ENDPOINT_METHOD_SET_MUTE:
            state["set_mute_calls"] += 1
            if state["set_mute_raise"]:
                raise OSError("envio do mudo falhou")
            if state["set_mute_hr"]:
                return state["set_mute_hr"]
            state["mute"] = state["post_mute"] if state["post_mute"] is not None else bool(args[0].value)
            return 0
        raise AssertionError(index)

    monkeypatch.setattr(windows_audio, "_AudioEndpointContext", FakeContext)
    monkeypatch.setattr(windows_audio, "_audio_com_call", call)
    monkeypatch.setattr(windows_audio, "os", SimpleNamespace(name="nt"))
    return state


@pytest.mark.parametrize("tool,args", [
    ("obter_audio_windows", ()),
    ("definir_volume_windows", (37,)),
    ("definir_mudo_windows", (True,)),
])
def test_pytest_blocks_unstubbed_real_endpoint(monkeypatch, tool, args):
    monkeypatch.setattr(windows_audio, "os", SimpleNamespace(name="nt"))
    with pytest.raises(pytest.fail.Exception, match="Endpoint de audio real bloqueado"):
        getattr(windows_audio, tool)(*args)


def test_query_returns_structured_observation(endpoint):
    result = windows_audio.obter_audio_windows()
    assert isinstance(result, ToolResult) and result.ok
    assert result.message == "Volume atual: 37%. Mudo: desativado."
    assert result.data["estado"] == "observado"
    assert result.data["percentual_observado"] == 37
    assert result.data["mudo_observado"] is False
    assert len(endpoint["handles"]) == 1


@pytest.mark.parametrize("observed,confirmed", [(0.370000004, True), (0.3749, True), (0.3751, False)])
def test_volume_readback_accounts_for_rounding(endpoint, observed, confirmed):
    endpoint["post_volume"] = observed
    result = windows_audio.definir_volume_windows(37)
    assert isinstance(result, ToolResult)
    assert result.ok is confirmed
    assert result.data["percentual_solicitado"] == 37
    assert result.data["percentual_observado"] == (37 if confirmed else 38)
    assert result.data["comando_enviado"] is True
    assert result.data["estado"] == ("confirmado" if confirmed else "divergente")
    assert endpoint["set_volume_calls"] == 1
    assert len(endpoint["handles"]) == 1


@pytest.mark.parametrize("requested,observed,confirmed", [(True, True, True), (False, False, True), (True, False, False)])
def test_mute_readback_matches_requested_state(endpoint, requested, observed, confirmed):
    endpoint["post_mute"] = observed
    result = windows_audio.definir_mudo_windows(requested)
    assert isinstance(result, ToolResult)
    assert result.ok is confirmed
    assert result.data["mudo_solicitado"] is requested
    assert result.data["mudo_observado"] is observed
    assert result.data["estado"] == ("confirmado" if confirmed else "divergente")
    assert endpoint["set_mute_calls"] == 1
    assert len(endpoint["handles"]) == 1


@pytest.mark.parametrize("tool,flag", [
    ("obter_audio_windows", "fail_get_volume"),
    ("obter_audio_windows", "fail_get_mute"),
    ("definir_volume_windows", "fail_after_volume_set"),
    ("definir_mudo_windows", "fail_after_mute_set"),
])
def test_read_failures_never_claim_success(endpoint, tool, flag):
    endpoint[flag] = True
    args = {"obter_audio_windows": (), "definir_volume_windows": (37,), "definir_mudo_windows": (True,)}[tool]
    result = getattr(windows_audio, tool)(*args)
    assert isinstance(result, ToolResult) and not result.ok
    assert result.data["estado"] == ("desconhecido" if tool != "obter_audio_windows" else "falha")
    if tool == "obter_audio_windows" and flag == "fail_get_mute":
        assert result.data["percentual_observado"] == 37
        assert result.data["mudo_observado"] is None
    if tool != "obter_audio_windows":
        assert result.data["comando_enviado"] is True
        assert result.error_code == "audio_state_unknown"


@pytest.mark.parametrize("tool,flag,args", [
    ("definir_volume_windows", "set_volume_hr", (37,)),
    ("definir_mudo_windows", "set_mute_hr", (True,)),
    ("definir_volume_windows", "set_volume_raise", (37,)),
    ("definir_mudo_windows", "set_mute_raise", (True,)),
])
def test_set_failure_after_attempt_is_unknown(endpoint, tool, flag, args):
    endpoint[flag] = True
    result = getattr(windows_audio, tool)(*args)
    assert result.error_code == "audio_state_unknown"
    assert result.data["comando_enviado"] is True


def test_invalid_volume_readback_is_unknown(endpoint):
    endpoint["post_volume"] = float("nan")
    result = windows_audio.definir_volume_windows(37)
    assert result.error_code == "audio_state_unknown"
    assert result.data["percentual_observado"] is None
    assert result.data["comando_enviado"] is True


def test_unavailable_endpoint_and_invalid_inputs(monkeypatch):
    class Unavailable:
        def __enter__(self):
            raise OSError("sem endpoint")

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(windows_audio, "_AudioEndpointContext", Unavailable)
    monkeypatch.setattr(windows_audio, "os", SimpleNamespace(name="nt"))
    assert windows_audio.obter_audio_windows().error_code == "audio_endpoint_unavailable"
    volume = windows_audio.definir_volume_windows(37)
    assert volume.error_code == "audio_endpoint_unavailable"
    assert volume.data["comando_enviado"] is False
    assert windows_audio.definir_volume_windows(101).error_code == "volume_invalid"
    assert windows_audio.definir_mudo_windows("sim").error_code == "mute_state_invalid"
    permission = PermissionManager()
    item = SimpleNamespace(name="definir_volume_windows", arguments='{"percentual":37}')
    assert executar_ferramenta(item, permission, None).error_code == "audio_endpoint_unavailable"
    # Nenhum comando foi enviado: uma nova tentativa continua permitida.
    assert executar_ferramenta(item, permission, None).error_code == "audio_endpoint_unavailable"


@pytest.mark.parametrize("name,args", [
    ("definir_volume_windows", '{"percentual":37}'),
    ("definir_mudo_windows", '{"ativado":true}'),
])
def test_dispatcher_blocks_retry_only_after_uncertain_attempt(endpoint, name, args):
    if name == "definir_volume_windows":
        endpoint["fail_after_volume_set"] = True
    else:
        endpoint["fail_after_mute_set"] = True
    permission = PermissionManager()
    item = SimpleNamespace(name=name, arguments=args)
    first = executar_ferramenta(item, permission, None)
    second = executar_ferramenta(item, permission, None)
    assert first.error_code == "audio_state_unknown"
    assert second.error_code == "permission_denied"
    assert endpoint["set_volume_calls"] + endpoint["set_mute_calls"] == 1
    restored = PermissionManager()
    restored.restore_limits(permission.checkpoint_limits())
    assert restored.nivel_da_acao(name, json.loads(args))[0] is PermissionLevel.BLOCKED
    restored.iniciar_tarefa()
    assert restored.nivel_da_acao(name, json.loads(args))[0] is PermissionLevel.AUTO


@pytest.mark.parametrize("name,args,post_key,post_value", [
    ("definir_volume_windows", '{"percentual":37}', "post_volume", 0.5),
    ("definir_mudo_windows", '{"ativado":true}', "post_mute", False),
])
def test_dispatcher_blocks_retry_after_observed_divergence(endpoint, name, args, post_key, post_value):
    endpoint[post_key] = post_value
    permission = PermissionManager()
    item = SimpleNamespace(name=name, arguments=args)
    first = executar_ferramenta(item, permission, None)
    second = executar_ferramenta(item, permission, None)
    assert first.error_code == "audio_state_mismatch"
    assert first.data["estado"] == "divergente"
    assert second.error_code == "permission_denied"
    assert endpoint["set_volume_calls"] + endpoint["set_mute_calls"] == 1


def test_dispatcher_exception_after_authorization_is_conservative(monkeypatch):
    attempts = []

    def broken(_args, _memory, _context):
        attempts.append(1)
        raise RuntimeError("falha depois de iniciar o envio")

    monkeypatch.setitem(dispatcher.TOOL_HANDLERS, "definir_volume_windows", broken)
    permission = PermissionManager()
    item = SimpleNamespace(name="definir_volume_windows", arguments='{"percentual":37}')
    first = executar_ferramenta(item, permission, None)
    second = executar_ferramenta(item, permission, None)
    assert first.error_code == "audio_state_unknown"
    assert first.data["comando_enviado"] is None
    assert second.error_code == "permission_denied"
    assert attempts == [1]


def test_dispatcher_keeps_contract_and_audio_reply_format(endpoint):
    permission = PermissionManager()
    item = SimpleNamespace(name="definir_volume_windows", arguments='{"percentual":37}')
    result = executar_ferramenta(item, permission, None)
    assert result.ok and result.tool_name == item.name
    assert result.message == "Volume definido para 37%."
    assert json.loads(result.for_model())["dados"]["percentual_observado"] == 37
    text = AurenHarness._mensagem_conclusao_local("defina o volume em 37%", item.name, result.for_model())
    assert text == result.message
    spoken = SpeechResponseFormatter.formatar(objetivo="defina o volume em 37%", texto=text,
        snapshot=SimpleNamespace(objective="defina o volume em 37%", result=text,
            steps=(SimpleNamespace(tool=item.name, result=result.for_model()),)))
    assert spoken == "Volume ajustado para 37%."


def test_spoken_failure_does_not_claim_adjustment():
    result = ToolResult.failure(
        "Volume divergente: solicitado 37%, observado 50%.",
        error_code="audio_state_mismatch", data={"estado": "divergente"},
        tool_name="definir_volume_windows",
    )
    spoken = SpeechResponseFormatter.formatar(
        objetivo="defina o volume em 37%", texto=result.message,
        snapshot=SimpleNamespace(objective="defina o volume em 37%", result=result.message,
            steps=(SimpleNamespace(tool="definir_volume_windows", result=result.for_model()),)),
    )
    assert spoken == result.message
