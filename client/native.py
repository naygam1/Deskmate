"""UTF-8 JSON boundary to the Rust UI models, shared with Android."""
import ctypes
import json
from functools import cache

from .webview import native


@cache
def _library():
    lib = native()
    try:
        lib.deskmate_model.argtypes = (ctypes.c_char_p, ctypes.c_char_p)
        lib.deskmate_model.restype = ctypes.c_void_p
        lib.deskmate_model_free.argtypes = (ctypes.c_void_p,)
        lib.deskmate_model_free.restype = None
    except AttributeError as exc:
        raise OSError("The window library (client/lib/deskmate_ui.dll) doesn't fit this version") from exc
    return lib


def model(operation, payload):
    lib = _library()
    raw = lib.deskmate_model(operation.encode("ascii"), json.dumps(payload, separators=(",", ":")).encode())
    if not raw:
        raise OSError("The window data couldn't be read.")
    try:
        value = json.loads(ctypes.string_at(raw))
    finally:
        lib.deskmate_model_free(raw)
    if isinstance(value, dict) and "nativeError" in value:
        raise ValueError(value["nativeError"])
    return value
