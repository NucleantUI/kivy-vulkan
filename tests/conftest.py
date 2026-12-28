from __future__ import annotations

import os
from pathlib import Path

# Before Kivy is imported: it reads these when it is.
# - Its settings and logs stay in this checkout, not in the user's own.
# - The window of the tests is not shown.
os.environ.setdefault(
    'KIVY_HOME', str(Path(__file__).resolve().parent.parent / '.kivy'))
os.environ.setdefault('KIVY_NO_ARGS', '1')
os.environ.setdefault('KCFG_GRAPHICS_WINDOW_STATE', 'hidden')

# Before anything else of Kivy: it hands Kivy the window, the text, the
# images and the clock.
import kivy_vulkan  # noqa: E402, F401
