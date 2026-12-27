"""Exclude concurrent gameplay and setup for the same installation."""
import contextlib
import ctypes
import hashlib
import os
from pathlib import Path


@contextlib.contextmanager
def installation_lock(root):
    if os.name != 'nt':
        import fcntl
        path=Path(root).resolve()/'.xrabbids-install.lock'
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a+b') as handle:
            try:fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError('Esta instalação já está aberta no XRabbids ou em outro setup.') from exc
            try:yield
            finally:fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
        return
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    identity = str(Path(root).resolve()).casefold().encode()
    name = 'Local\\XRabbids-' + hashlib.sha256(identity).hexdigest()
    mutex = kernel.CreateMutexW(None, False, name)
    error = ctypes.get_last_error()
    if not mutex:
        raise ctypes.WinError(error)
    try:
        if error == 183:
            raise RuntimeError('Esta instalação já está aberta no XRabbids ou em outro setup.')
        yield
    finally:
        kernel.CloseHandle(mutex)
