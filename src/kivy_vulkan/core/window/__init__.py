# Kivy picks its window when kivy.core.window is imported, and the one it
# picks is in window_vulkan, which is written on kivy.core.window's
# WindowBase. Imported here, before any module of this package is, the two
# load in the order that works: Kivy's first, as far as the class, then ours
# whole. With window_vulkan first, Kivy would ask it for a class it has not
# come to yet, and have no window.
import kivy.core.window  # noqa: F401
