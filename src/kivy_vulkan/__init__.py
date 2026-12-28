# Docstrings: __init__.pyi.

from __future__ import annotations

__all__ = ('install', )

__version__ = '0.1.0'

import sys

#: What is handed to Kivy with kivy.core.register_external_provider: the
#: category, the name Kivy lists it by, the module and the class in it.
PROVIDERS: tuple[tuple[str, str, str, str], ...] = (
    ('window', 'vulkan',
     'kivy_vulkan.core.window.window_vulkan', 'WindowVulkan'),
    ('text', 'skia',
     'kivy_vulkan.core.text.text_skia', 'LabelSkia'),
    ('clipboard', 'vulkan',
     'kivy_vulkan.core.clipboard.clipboard_vulkan', 'ClipboardVulkan'),
)

_installed: bool = False


def install() -> None:
    global _installed
    if _installed:
        return

    import kivy.core
    register = getattr(kivy.core, 'register_external_provider', None)
    if register is None:
        raise ImportError(
            'kivy_vulkan: this Kivy ({}) has no '
            'kivy.core.register_external_provider. kivy-vulkan runs on the '
            'Kivy that its tools/build_kivy.py builds.'.format(
                kivy.__version__))
    if 'kivy.core.window' in sys.modules:
        raise ImportError(
            'kivy_vulkan: kivy.core.window is imported already, so Kivy '
            'has made its window. Import kivy_vulkan before anything else '
            'of Kivy.')

    for category, name, module, classname in PROVIDERS:
        register(category, name, module, classname)

    # The clock Kivy has made, paced by the display from here on.
    from kivy_vulkan import clock
    clock.install()

    # Kivy asks its image loaders in the order of this list, and has no
    # registry of its own for one from outside: ours goes first.
    from kivy.core.image import ImageLoader
    from kivy_vulkan.core.image.img_skia import ImageLoaderSkia
    if ImageLoaderSkia in ImageLoader.loaders:
        ImageLoader.loaders.remove(ImageLoaderSkia)
    ImageLoader.loaders.insert(0, ImageLoaderSkia)

    _installed = True


install()
