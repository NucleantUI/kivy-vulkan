'''
kivy-vulkan
===========

Kivy on Vulkan, from outside of Kivy: the window, Kivy's OpenGL ES 2 calls
on Vulkan, text and images by Skia on the GPU, shaders given as SPIR-V.

Importing this package hands all of it to Kivy (:func:`install`), so it is
imported before anything else of Kivy::

    import kivy_vulkan  # noqa: F401

    from kivy.app import App

Nothing else changes in an application. ``kivy.app.App``,
``kivy.core.window.Window`` and ``kivy.clock.Clock`` are what they are
called in any Kivy application; no class of this package is subclassed.

What is Kivy's own and what is put in its place:

==================  ======================================================
Kivy                kivy-vulkan
==================  ======================================================
the window          :class:`~kivy_vulkan.core.window.window_vulkan.WindowVulkan`
the GL functions    :mod:`kivy_vulkan.graphics.cgl_vulkan`, set by the
                    window
text                :class:`~kivy_vulkan.core.text.text_skia.LabelSkia`
the clipboard       :class:`~kivy_vulkan.core.clipboard.clipboard_vulkan.ClipboardVulkan`
images              :class:`~kivy_vulkan.core.image.img_skia.ImageLoaderSkia`,
                    asked before Kivy's loaders
the clock           the one Kivy made, paced by the display
                    (:mod:`kivy_vulkan.clock`)
==================  ======================================================

It runs on a Kivy that has ``kivy.core.register_external_provider``, which a
release of Kivy 2.3 has not: ``tools/build_kivy.py`` builds that Kivy from
the release and the patches in ``patches``.
'''

__all__ = ('install', )

__version__: str

#: What is handed to Kivy with ``kivy.core.register_external_provider``: the
#: category, the name Kivy lists it by, the module and the class in it.
PROVIDERS: tuple[tuple[str, str, str, str], ...]


def install() -> None:
    '''Hand Kivy the window, the text and the clipboard of this package, pace
    its clock by the display and put the image loader in front of Kivy's.

    Called when the package is imported; a second call does nothing.

    Kivy makes its window when ``kivy.core.window`` is imported, of the
    providers it knows then. So this has to come first: it raises
    :class:`ImportError` when that module is imported already, and when the
    Kivy that is installed has no ``kivy.core.register_external_provider``.
    '''
