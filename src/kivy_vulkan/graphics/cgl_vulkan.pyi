"""
Kivy's GL function table, on Vulkan.

Kivy calls OpenGL through a table of functions (``kivy.graphics.cgl``),
which it fills from the OpenGL library it loads. Here the table is filled
with the functions of ``kivy_vulkan/vkgl``: OpenGL ES 2 implemented on
Vulkan, living in :mod:`kivy_vulkan.graphics.vulkan_backend.vulkan_context`.
No OpenGL library is loaded.
"""


def is_backend_supported() -> bool: ...


def init_backend() -> None:
    """Start Vulkan and fill Kivy's table. The window calls it in the place
    of Kivy's own ``cgl_init()`` (``WindowVulkan.initialize_gl``), on the
    thread that draws.
    """
