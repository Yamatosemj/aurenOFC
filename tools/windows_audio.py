from __future__ import annotations

import ctypes
import math
import os
from ctypes import wintypes

from core.tool_result import ToolResult


_AUDIO_CLSID_MMDEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"

_AUDIO_IID_MMDEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"

_AUDIO_IID_ENDPOINT_VOLUME = "{5CDF2C82-841E-4546-9722-0CF74078229A}"

_AUDIO_CLSCTX_ALL = 0x17

_AUDIO_E_RENDER = 0

_AUDIO_E_CONSOLE = 0

_AUDIO_HRESULT_S_OK = 0x00000000

_AUDIO_HRESULT_S_FALSE = 0x00000001

_AUDIO_COM_RELEASE_INDEX = 2

_AUDIO_ENDPOINT_METHOD_SET_MASTER_VOLUME_SCALAR = 7

_AUDIO_ENDPOINT_METHOD_GET_MASTER_VOLUME_SCALAR = 9

_AUDIO_ENDPOINT_METHOD_SET_MUTE = 14

_AUDIO_ENDPOINT_METHOD_GET_MUTE = 15

def _audio_guid(texto):
    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", wintypes.BYTE * 8),
        ]

    guid = GUID()
    ole32 = ctypes.windll.ole32
    ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(GUID)]
    ole32.CLSIDFromString.restype = wintypes.LONG
    hr = ole32.CLSIDFromString(texto, ctypes.byref(guid))
    if hr != 0:
        raise OSError(f"CLSIDFromString falhou: HRESULT=0x{hr & 0xFFFFFFFF:08X}")
    return guid

def _audio_com_call(interface_ptr, index, restype, argtypes, *args):
    if not interface_ptr:
        raise OSError("Interface COM de audio invalida.")

    func_type = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    vtable = ctypes.cast(
        interface_ptr,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents
    func = func_type(
        restype,
        ctypes.c_void_p,
        *argtypes,
    )(vtable[index])
    return func(interface_ptr, *args)

def _audio_release(interface_ptr):
    if not interface_ptr:
        return
    try:
        _audio_com_call(
            interface_ptr,
            _AUDIO_COM_RELEASE_INDEX,
            ctypes.c_long,
            [],
        )
    except Exception:
        pass

class _AudioEndpointContext:
    def __enter__(self):
        if os.name != "nt":
            raise OSError("Controle de audio so esta disponivel no Windows.")

        self.ole32 = ctypes.windll.ole32
        self.ole32.CoInitialize.argtypes = [ctypes.c_void_p]
        self.ole32.CoInitialize.restype = ctypes.c_long
        self.ole32.CoUninitialize.argtypes = []
        self.ole32.CoUninitialize.restype = None
        self.ole32.CoCreateInstance.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        self.ole32.CoCreateInstance.restype = ctypes.c_long

        self.initialized_hr = int(self.ole32.CoInitialize(None))
        if self.initialized_hr not in (_AUDIO_HRESULT_S_OK, _AUDIO_HRESULT_S_FALSE):
            raise OSError(
                f"CoInitialize falhou: HRESULT=0x{self.initialized_hr & 0xFFFFFFFF:08X}"
            )

        self.enumerator = ctypes.c_void_p()
        clsid = _audio_guid(_AUDIO_CLSID_MMDEVICE_ENUMERATOR)
        iid_enumerator = _audio_guid(_AUDIO_IID_MMDEVICE_ENUMERATOR)
        hr = self.ole32.CoCreateInstance(
            ctypes.byref(clsid),
            None,
            _AUDIO_CLSCTX_ALL,
            ctypes.byref(iid_enumerator),
            ctypes.byref(self.enumerator),
        )
        if hr != 0:
            self.close()
            raise OSError(f"CoCreateInstance do enumerador falhou: HRESULT=0x{hr & 0xFFFFFFFF:08X}")

        self.device = ctypes.c_void_p()
        hr = _audio_com_call(
            self.enumerator,
            4,
            ctypes.c_long,
            [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)],
            _AUDIO_E_RENDER,
            _AUDIO_E_CONSOLE,
            ctypes.byref(self.device),
        )
        if hr != 0:
            self.close()
            raise OSError(f"GetDefaultAudioEndpoint falhou: HRESULT=0x{hr & 0xFFFFFFFF:08X}")

        self.endpoint = ctypes.c_void_p()
        iid_endpoint = _audio_guid(_AUDIO_IID_ENDPOINT_VOLUME)
        hr = _audio_com_call(
            self.device,
            3,
            ctypes.c_long,
            [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
            ctypes.byref(iid_endpoint),
            _AUDIO_CLSCTX_ALL,
            None,
            ctypes.byref(self.endpoint),
        )
        if hr != 0:
            self.close()
            raise OSError(f"Ativacao do endpoint de audio falhou: HRESULT=0x{hr & 0xFFFFFFFF:08X}")

        return self.endpoint

    def close(self):
        _audio_release(getattr(self, "endpoint", None))
        _audio_release(getattr(self, "device", None))
        _audio_release(getattr(self, "enumerator", None))
        if getattr(self, "initialized_hr", None) in (_AUDIO_HRESULT_S_OK, _AUDIO_HRESULT_S_FALSE):
            try:
                self.ole32.CoUninitialize()
            except Exception:
                pass
        self.endpoint = None
        self.device = None
        self.enumerator = None
        self.initialized_hr = None

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

def _audio_hresult_ok(hr, operacao):
    if int(hr) != 0:
        raise OSError(f"{operacao} falhou: HRESULT=0x{int(hr) & 0xFFFFFFFF:08X}")

def _ler_volume_escalar(endpoint):
    volume = ctypes.c_float()
    hr = _audio_com_call(
        endpoint,
        _AUDIO_ENDPOINT_METHOD_GET_MASTER_VOLUME_SCALAR,
        ctypes.c_long,
        [ctypes.POINTER(ctypes.c_float)],
        ctypes.byref(volume),
    )
    _audio_hresult_ok(hr, "Leitura do volume")
    valor = float(volume.value)
    if not math.isfinite(valor) or not 0.0 <= valor <= 1.0:
        raise ValueError("Volume observado fora da faixa de 0 a 1.")
    return valor


def _percentual_observado(escalar):
    # Volume e um escalar float32. Meio ponto percentual arredonda para cima;
    # nao exigimos igualdade bit a bit entre o valor pedido e o retornado.
    return min(100, int(math.floor(escalar * 100.0 + 0.5)))


def _ler_mudo(endpoint):
    mute = wintypes.BOOL()
    hr = _audio_com_call(
        endpoint,
        _AUDIO_ENDPOINT_METHOD_GET_MUTE,
        ctypes.c_long,
        [ctypes.POINTER(wintypes.BOOL)],
        ctypes.byref(mute),
    )
    _audio_hresult_ok(hr, "Leitura do mudo")
    return bool(mute.value)


def obter_audio_windows() -> ToolResult:
    if os.name != "nt":
        return ToolResult.failure(
            "Controle de audio so esta disponivel no Windows.",
            error_code="audio_platform_unsupported", data={"estado": "falha"},
            tool_name="obter_audio_windows",
        )

    endpoint_aberto = False
    volume = None
    mute = None
    try:
        with _AudioEndpointContext() as endpoint:
            endpoint_aberto = True
            volume = _ler_volume_escalar(endpoint)
            mute = _ler_mudo(endpoint)
        percentual = _percentual_observado(volume)
        estado = "ativado" if mute else "desativado"
        return ToolResult.success(
            f"Volume atual: {percentual}%. Mudo: {estado}.",
            data={"estado": "observado", "percentual_observado": percentual,
                  "volume_escalar_observado": volume, "mudo_observado": mute},
            tool_name="obter_audio_windows",
        )
    except Exception as erro:
        return ToolResult.failure(
            f"Nao consegui consultar o audio do Windows: {erro}",
            error_code="audio_read_failed" if endpoint_aberto else "audio_endpoint_unavailable",
            data={"estado": "falha",
                  "percentual_observado": _percentual_observado(volume) if volume is not None else None,
                  "volume_escalar_observado": volume, "mudo_observado": mute},
            tool_name="obter_audio_windows",
        )

def definir_volume_windows(percentual) -> ToolResult:
    if os.name != "nt":
        return ToolResult.failure(
            "Controle de audio so esta disponivel no Windows.",
            error_code="audio_platform_unsupported",
            data={"estado": "falha", "percentual_solicitado": percentual if type(percentual) is int else None,
                  "percentual_observado": None, "comando_enviado": False},
            tool_name="definir_volume_windows",
        )

    try:
        if isinstance(percentual, bool):
            raise ValueError("booleano nao e percentual")
        percentual = int(percentual)
    except (TypeError, ValueError):
        return ToolResult.failure(
            "Volume invalido. Informe uma porcentagem inteira de 0 a 100.",
            error_code="volume_invalid",
            data={"estado": "falha", "percentual_solicitado": None, "percentual_observado": None,
                  "comando_enviado": False}, tool_name="definir_volume_windows",
        )

    if not 0 <= percentual <= 100:
        return ToolResult.failure(
            "Volume invalido. Informe uma porcentagem inteira de 0 a 100.",
            error_code="volume_invalid",
            data={"estado": "falha", "percentual_solicitado": percentual, "percentual_observado": None,
                  "comando_enviado": False}, tool_name="definir_volume_windows",
        )

    comando_enviado = False
    volume_observado = None
    percentual_lido = None
    try:
        valor = ctypes.c_float(percentual / 100.0)
        with _AudioEndpointContext() as endpoint:
            comando_enviado = True
            hr = _audio_com_call(
                endpoint,
                _AUDIO_ENDPOINT_METHOD_SET_MASTER_VOLUME_SCALAR,
                ctypes.c_long,
                [ctypes.c_float, ctypes.c_void_p],
                valor,
                None,
            )
            _audio_hresult_ok(hr, "Definicao do volume")
            volume_observado = _ler_volume_escalar(endpoint)
            percentual_lido = _percentual_observado(volume_observado)
    except Exception as erro:
        return ToolResult.failure(
            f"Nao consegui confirmar o volume: {erro}" if comando_enviado
            else f"Nao consegui definir o volume: {erro}",
            error_code="audio_state_unknown" if comando_enviado else "audio_endpoint_unavailable",
            data={"estado": "desconhecido" if comando_enviado else "falha",
                  "percentual_solicitado": percentual, "percentual_observado": percentual_lido,
                  "volume_escalar_observado": volume_observado, "comando_enviado": comando_enviado},
            tool_name="definir_volume_windows",
        )

    data = {"percentual_solicitado": percentual, "percentual_observado": percentual_lido,
            "volume_escalar_observado": volume_observado, "comando_enviado": True}
    if percentual_lido != percentual:
        return ToolResult.failure(
            f"Volume divergente: solicitado {percentual}%, observado {percentual_lido}%.",
            error_code="audio_state_mismatch", data={"estado": "divergente", **data},
            tool_name="definir_volume_windows",
        )
    return ToolResult.success(
        f"Volume definido para {percentual}%.", data={"estado": "confirmado", **data},
        tool_name="definir_volume_windows",
    )

def definir_mudo_windows(ativado) -> ToolResult:
    if os.name != "nt":
        return ToolResult.failure(
            "Controle de audio so esta disponivel no Windows.",
            error_code="audio_platform_unsupported",
            data={"estado": "falha", "mudo_solicitado": ativado if type(ativado) is bool else None,
                  "mudo_observado": None, "comando_enviado": False},
            tool_name="definir_mudo_windows",
        )

    if not isinstance(ativado, bool):
        return ToolResult.failure(
            "O estado do mudo deve ser verdadeiro ou falso.",
            error_code="mute_state_invalid",
            data={"estado": "falha", "mudo_solicitado": None, "mudo_observado": None,
                  "comando_enviado": False}, tool_name="definir_mudo_windows",
        )

    comando_enviado = False
    mudo_observado = None
    try:
        valor = wintypes.BOOL(1 if ativado else 0)
        with _AudioEndpointContext() as endpoint:
            comando_enviado = True
            hr = _audio_com_call(
                endpoint,
                _AUDIO_ENDPOINT_METHOD_SET_MUTE,
                ctypes.c_long,
                [wintypes.BOOL, ctypes.c_void_p],
                valor,
                None,
            )
            _audio_hresult_ok(hr, "Definicao do mudo")
            mudo_observado = _ler_mudo(endpoint)
    except Exception as erro:
        return ToolResult.failure(
            f"Nao consegui confirmar o mudo: {erro}" if comando_enviado
            else f"Nao consegui alterar o mudo: {erro}",
            error_code="audio_state_unknown" if comando_enviado else "audio_endpoint_unavailable",
            data={"estado": "desconhecido" if comando_enviado else "falha",
                  "mudo_solicitado": ativado, "mudo_observado": mudo_observado,
                  "comando_enviado": comando_enviado},
            tool_name="definir_mudo_windows",
        )

    data = {"mudo_solicitado": ativado, "mudo_observado": mudo_observado,
            "comando_enviado": True}
    if mudo_observado is not ativado:
        return ToolResult.failure(
            f"Mudo divergente: solicitado {'ativado' if ativado else 'desativado'}, "
            f"observado {'ativado' if mudo_observado else 'desativado'}.",
            error_code="audio_state_mismatch", data={"estado": "divergente", **data},
            tool_name="definir_mudo_windows",
        )
    return ToolResult.success(
        f"Mudo {'ativado' if ativado else 'desativado'}.",
        data={"estado": "confirmado", **data}, tool_name="definir_mudo_windows",
    )

