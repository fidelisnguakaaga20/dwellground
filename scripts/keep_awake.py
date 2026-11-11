"""Ask Windows not to idle into sleep or standby while a long local run is in progress.

The request lasts only while the calling process runs and changes no system setting.
Closing the lid or pressing the power button still puts the laptop to sleep. On other
systems this does nothing.
"""

import contextlib
import os

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


@contextlib.contextmanager
def keep_awake():
    """Yield True when Windows accepted the request, False otherwise."""
    if os.name != "nt":
        yield False
        return
    import ctypes

    kernel = ctypes.windll.kernel32
    accepted = kernel.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) != 0
    try:
        yield accepted
    finally:
        kernel.SetThreadExecutionState(ES_CONTINUOUS)
