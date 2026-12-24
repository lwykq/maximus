"""Full speed on Windows.

Windows treats a program without a window in front as background work and puts it on a few slow cores. When something else
keeps those busy, like a virus scan, he got 1% of a core and looked frozen. This says he is not background work. It is a
normal Windows setting for a single program. It doesn't touch anything else that runs.
"""

from __future__ import annotations

import sys


def full_speed(pid: int = 0) -> bool:
    """For this program, or for one it started."""
    if sys.platform != "win32":
        return False
    import ctypes
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = kernel.GetCurrentProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x0200, False, pid) if pid else kernel.GetCurrentProcess())
    if not handle.value:
        return False
    try:
        never_slow = (ctypes.c_uint32 * 3)(1, 1, 0)                 # version 1, we decide about speed, and it is not slowed
        return bool(kernel.SetProcessInformation(handle, 4, never_slow, 12))
    finally:
        if pid:
            kernel.CloseHandle(handle)


def family_at_full_speed() -> bool:
    """The setting isn't passed on, so his Claude and the commands it runs would still crawl. Windows can announce every
    program that anything of his starts, and each one gets it right then."""
    if not full_speed():
        return False
    import ctypes
    import threading
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateJobObjectW.restype = kernel.CreateIoCompletionPort.restype = kernel.GetCurrentProcess.restype = ctypes.c_void_p
    port = ctypes.c_void_p(kernel.CreateIoCompletionPort(ctypes.c_void_p(-1), None, None, 1))
    group = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    link = (ctypes.c_void_p * 2)(None, port.value)
    if not (port.value and group.value and kernel.SetInformationJobObject(group, 7, link, ctypes.sizeof(link))
            and kernel.AssignProcessToJobObject(group, ctypes.c_void_p(kernel.GetCurrentProcess()))):
        return False

    def watch() -> None:
        what, key, pid = ctypes.c_uint32(), ctypes.c_size_t(), ctypes.c_void_p()
        while kernel.GetQueuedCompletionStatus(port, ctypes.byref(what), ctypes.byref(key), ctypes.byref(pid), 0xFFFFFFFF):
            if what.value == 6 and pid.value:                    # a new program in the family
                full_speed(pid.value)
    threading.Thread(target=watch, name="full speed", daemon=True).start()
    return True
