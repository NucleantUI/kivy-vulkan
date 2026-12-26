"""
Skia image loader
=================

Images decoded by Skia (:mod:`kivy_vulkan.skia._skia`): png, jpeg, webp, bmp,
ico and wbmp. Skia writes the image straight into the Vulkan image behind
the texture when Kivy first binds it, and again whenever the graphics
context reloads; Kivy's canvas then draws the texture as any other. Only the
file's bytes go through Python, never the decoded pixels.

Vulkan only: it draws through the Vulkan backend and has no other way.

With ``keep_data`` the caller asks for the pixels to be held in memory (as
``read_pixel`` needs); they are then decoded into bytes, which Kivy uploads.

Saves png, jpg and webp.
"""

from typing import BinaryIO

from kivy.core.image import ImageData, ImageLoaderBase


class ImageLoaderSkia(ImageLoaderBase):
    """The ``skia`` image loader."""

    @staticmethod
    def extensions() -> tuple[str, ...]: ...

    @staticmethod
    def can_load_memory() -> bool: ...

    @staticmethod
    def can_save(fmt: str, is_bytesio: bool = False,
                 is_bytesio_like: bool = False) -> bool:
        """Kivy 2.3 names the second argument `is_bytesio`, Kivy 3
        `is_bytesio_like`. A stream is written to as a file is."""

    @staticmethod
    def save(
        filename: str | BinaryIO,
        width: int,
        height: int,
        pixelfmt: str,
        pixels: bytes,
        flipped: bool = False,
        imagefmt: str | None = None,
    ) -> bool:
        """Encodes rgb or rgba `pixels` as `imagefmt` and writes them to
        the file named `filename`, or to it when it is a file object."""

    def load(self, filename: str | BinaryIO) -> list[ImageData]:
        """Reads the image's size. Its pixels are not decoded here: the
        ImageData holds the encoded image, which :meth:`populate` has Skia
        draw into the texture. With ``keep_data`` the ImageData holds
        decoded pixels as any other loader's.

        A stream is left where it was found, for the loader Kivy asks next
        when this one refuses the image."""

    def populate(self) -> None:
        """Makes the textures, as ``ImageLoaderBase.populate()`` does: of
        the encoded image for an ImageData of :meth:`load`, of the pixels
        for any other (in a zip sequence, a frame another loader read)."""
