'''
Vulkan backend
==============

Kivy's OpenGL ES 2 calls implemented on Vulkan (``kivy_vulkan/vkgl``), and
the surfaces they draw into.

:mod:`~kivy_vulkan.graphics.vulkan_backend.vulkan_context` owns the Vulkan
device; :mod:`kivy_vulkan.graphics.cgl_vulkan` points Kivy's GL function
table at it, when the window is made.
'''
