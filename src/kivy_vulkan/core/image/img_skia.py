# Docstrings: img_skia.pyi.

from __future__ import annotations

__all__ = ('ImageLoaderSkia', )

from typing import TYPE_CHECKING

from kivy.cache import Cache
from kivy.core.image import ImageData, ImageLoader, ImageLoaderBase
from kivy.graphics.texture import Texture
from kivy_vulkan.skia import _skia
from kivy.logger import Logger

if TYPE_CHECKING:
    from typing import BinaryIO


class _Encoded:
    # What an ImageData of this loader holds in place of pixels: the encoded
    # image, which Skia draws into the texture.
    __slots__ = ('data', )

    def __init__(self, data: bytes) -> None:
        self.data: bytes = data

    def create_texture(self, imagedata: ImageData, mipmap: bool) -> Texture:
        # Called by ImageLoaderSkia.populate() for the ImageData that holds
        # this.
        data = self.data

        # A plain function: the texture's reload observers hold it (and
        # `data`) for as long as the texture lives.
        def fill(texture: Texture) -> None:
            _skia.draw_image(texture, data)

        # Filled when Kivy first binds it, and again after the graphics
        # context is reloaded, as a label's texture is.
        texture = Texture.create(
            size=imagedata.size, colorfmt='rgba', mipmap=mipmap,
            callback=fill)
        texture.add_reload_observer(fill)
        return texture


class ImageLoaderSkia(ImageLoaderBase):
    _provider_name: str = 'skia'

    @staticmethod
    def extensions() -> tuple[str, ...]:
        # GIF stays with the loaders that read every frame.
        return ('png', 'jpg', 'jpeg', 'jpe', 'webp', 'bmp', 'ico', 'wbmp')

    @staticmethod
    def can_load_memory() -> bool:
        return True

    @staticmethod
    def can_save(fmt: str, is_bytesio: bool = False,
                 is_bytesio_like: bool = False) -> bool:
        # Kivy 2.3 says `is_bytesio`, Kivy 3 `is_bytesio_like`.
        return fmt in ('png', 'jpg', 'jpeg', 'webp')

    @staticmethod
    def save(filename: str | BinaryIO, width: int, height: int,
             pixelfmt: str, pixels: bytes, flipped: bool = False,
             imagefmt: str | None = None) -> bool:
        if pixelfmt not in ('rgb', 'rgba'):
            raise Exception('Skia saves rgb and rgba pixels only')
        encoded = _skia.encode_image(
            imagefmt or 'png', bytes(pixels), width, height,
            channels=len(pixelfmt), flipped=flipped)
        if callable(getattr(filename, 'write', None)):
            filename.write(encoded)
        else:
            with open(filename, 'wb') as fd:
                fd.write(encoded)
        return True

    def load(self, filename: str | BinaryIO) -> list[ImageData]:
        if self._inline:
            if callable(getattr(filename, 'seek', None)):
                filename.seek(0)
                data = filename.read()
                # Left as it was found: Kivy hands the same stream to its
                # next loader when this one refuses the image, and the one
                # of Kivy 2.3 for ImageIO dies on a stream that is at its
                # end.
                filename.seek(0)
            else:
                data = filename.read()
            source = None
        else:
            with open(filename, 'rb') as fd:
                data = fd.read()
            source = filename
        size = _skia.image_size(data)
        if size is None:
            Logger.warning('Image: Unable to load image <%s>' % filename)
            raise Exception('Skia: Unable to load image')
        width, height = size
        if not self._inline:
            self.filename = filename

        if self.keep_data:
            # The caller wants the pixels held in memory (read_pixel).
            pixels = _skia.image_pixels(data, width, height)
            if pixels is None:
                raise Exception('Skia: Unable to decode image')
            return [ImageData(width, height, 'rgba', pixels, source=source)]
        return [ImageData(width, height, 'rgba', None, source=source,
                          source_image=_Encoded(data))]

    def populate(self) -> None:
        # ImageLoaderBase.populate(), which makes a texture of an
        # ImageData's pixels. An ImageData of load() holds none: its
        # texture is made by what it holds in their place.
        self._textures = []
        fname = self.filename
        for count in range(len(self._data)):
            uid = f'{fname}|{self._mipmap:d}|{count:d}'
            texture = Cache.get('kv.texture', uid)
            if texture is None:
                imagedata = self._data[count]
                source = (f"{'zip|' if fname.endswith('.zip') else ''}"
                          f"{self._nocache}|")
                imagedata.source = f'{source}{uid}'
                encoded = imagedata.source_image
                if isinstance(encoded, _Encoded):
                    texture = encoded.create_texture(imagedata, self._mipmap)
                else:
                    texture = Texture.create_from_data(
                        imagedata, mipmap=self._mipmap)
                if not self._nocache:
                    Cache.append('kv.texture', uid, texture)
                if imagedata.flip_vertical:
                    texture.flip_vertical()
            self._textures.append(texture)
            if not self.keep_data:
                self._data[count].release_data()


# Not ImageLoader.register(), which puts a loader behind Kivy's own:
# kivy_vulkan.install() puts this one in front of them.
