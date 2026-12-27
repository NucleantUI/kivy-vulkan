# kivy_vulkan.graphics.skia_instructions: the instruction whose picture is
# drawn on a surface of Skia's, handed out in a capsule.
#
# What takes the surface out of the capsule here is _skia.fill_surface(),
# which fills it with a colour: a library that wraps Skia takes it out the
# same way and draws what it likes.
#
# Everything is drawn into an Fbo of Kivy's, the way a widget's canvas is
# drawn into the window, and the pixels are read back: from the Fbo (rows
# from the bottom, as Kivy counts them) and from the image of the
# instruction (rows from the top, as Skia counts them).

from __future__ import annotations

import gc
import os
import struct
from typing import TYPE_CHECKING, ClassVar
from weakref import ref

import pytest

from kivy.graphics import (
    ClearBuffers, ClearColor, Color, Fbo, PopMatrix, PushMatrix, Rectangle,
    Translate)
from kivy_vulkan.graphics.skia_instructions import SkiaSurfaceInstruction
from kivy_vulkan.graphics.vk_instructions import (
    ShaderBuffer, VkCanvas, VkImage, VkShader, spirv_assemble)
from kivy_vulkan.skia._skia import fill_surface

if TYPE_CHECKING:
    from collections.abc import Sequence

    from kivy.core.window import WindowBase

    Pixel = tuple[int, ...]
    Rgba = tuple[float, float, float, float]
    Rect = tuple[float, float, float, float]

SHADERS: str = os.path.join(os.path.dirname(__file__), 'vk_shaders')

BLACK: Pixel = (0, 0, 0, 255)
RED: Pixel = (255, 0, 0, 255)
GREEN: Pixel = (0, 255, 0, 255)
BLUE: Pixel = (0, 0, 255, 255)
NOTHING: Pixel = (0, 0, 0, 0)


@pytest.fixture(autouse=True)
def window() -> WindowBase:
    from kivy.base import EventLoop
    EventLoop.ensure_window()
    return EventLoop.window


def make_fbo(width: int, height: int) -> Fbo:
    fbo = Fbo(size=(width, height))
    with fbo:
        ClearColor(0, 0, 0, 1)
        ClearBuffers()
    return fbo


def at(fbo: Fbo, x: int, y: int) -> Pixel:
    # A pixel of the Fbo, y counted from the bottom as Kivy does.
    fbo.draw()
    start = (y * fbo.size[0] + x) * 4
    return tuple(fbo.pixels[start:start + 4])


def image_at(image: VkImage, x: int, y: int) -> Pixel:
    # A pixel of a VkImage, y counted from the top.
    start = (y * image.width + x) * 4
    return tuple(image.pixels[start:start + 4])


def near(got: Sequence[int], want: Sequence[int], slack: int = 2) -> bool:
    return len(got) == len(want) and all(
        abs(a - b) <= slack for a, b in zip(got, want))


class Picture(SkiaSurfaceInstruction):
    # Red, with green over the right half of its top half: Skia counts its
    # rows from the top. Keeps every capsule it was handed.

    def __init__(
            self, *, color: Rgba = (1., 0., 0., 1.),
            rect: Rect | None = None) -> None:
        super().__init__(rect=rect)
        self.color: Rgba = color
        self.surfaces: list[object] = []

    def draw_surface(self, surface: object) -> None:
        self.surfaces.append(surface)
        width, height = self.surface_size
        fill_surface(surface, self.color)
        fill_surface(
            surface, (0., 1., 0., 1.),
            (width / 2., 0., width / 2., height / 2.))


class Tint:
    # The input of tint.spvasm: struct Tint { vec4 color; float amount; }.

    PACKED: ClassVar[struct.Struct] = struct.Struct('<4f f')

    def packed_size(self) -> int:
        return self.PACKED.size

    def pack(self, buffer: ShaderBuffer) -> None:
        buffer.pack(self.PACKED, 1., 1., 1., 1., 1.)


def test_skia_draws_the_picture_on_the_surface_it_is_handed() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    assert picture.surface_size is None
    assert at(fbo, 8, 8) == RED
    assert at(fbo, 8, 56) == RED
    assert at(fbo, 56, 56) == GREEN
    assert at(fbo, 56, 8) == RED
    assert picture.surface_size == (64, 64)

    # The image is what Skia drew, its first row the top one.
    image = picture.image
    assert isinstance(image, VkImage)
    assert picture.content is image
    assert image.size == (64, 64)
    assert image_at(image, 56, 8) == GREEN
    assert image_at(image, 56, 56) == RED


def test_the_picture_is_drawn_once_until_it_is_asked_for_again() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    assert at(fbo, 8, 8) == RED
    assert len(picture.surfaces) == 1

    # What holds the instruction is drawn again: the picture is what it was.
    fbo.ask_update()
    assert at(fbo, 8, 8) == RED
    assert len(picture.surfaces) == 1

    picture.color = (0., 0., 1., 1.)
    picture.ask_update()
    assert at(fbo, 8, 8) == BLUE
    assert at(fbo, 56, 56) == GREEN
    assert len(picture.surfaces) == 2


def test_the_surface_has_the_pixels_of_the_rectangle() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture(rect=(16, 8, 32, 16))
    assert at(fbo, 20, 12) == RED
    assert at(fbo, 44, 20) == GREEN
    assert at(fbo, 8, 12) == BLACK
    assert at(fbo, 20, 28) == BLACK
    assert picture.surface_size == (32, 16)
    assert len(picture.surfaces) == 1

    # Somewhere else it is the same picture.
    picture.rect = (0, 40, 32, 16)
    assert at(fbo, 20, 12) == BLACK
    assert at(fbo, 4, 44) == RED
    assert at(fbo, 28, 52) == GREEN
    assert len(picture.surfaces) == 1

    # Of another size it is a new surface, drawn again.
    picture.rect = (0, 0, 64, 32)
    assert at(fbo, 8, 8) == RED
    assert at(fbo, 56, 28) == GREEN
    assert picture.surface_size == (64, 32)
    assert len(picture.surfaces) == 2


def test_a_rectangle_moved_by_part_of_a_pixel_keeps_its_surface() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        PushMatrix()
        move = Translate(0, 0)
        picture = Picture(rect=(8, 8, 32, 32))
        PopMatrix()
    assert at(fbo, 12, 12) == RED
    for x in (.25, .5, .75, 1.5, 7.3):
        move.x = x
        fbo.draw()
        assert picture.surface_size == (32, 32)
    assert len(picture.surfaces) == 1


def test_kivys_matrices_place_the_rectangle() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        PushMatrix()
        Translate(32, 32)
        picture = Picture(rect=(0, 0, 32, 32))
        PopMatrix()
    assert at(fbo, 8, 8) == BLACK
    assert at(fbo, 40, 40) == RED
    assert at(fbo, 56, 56) == GREEN
    assert picture.surface_size == (32, 32)


def test_the_capsule_holds_the_surface_only_while_it_is_drawn_on() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    fbo.draw()
    kept = picture.surfaces[0]
    assert type(kept).__name__ == 'PyCapsule'
    with pytest.raises(ValueError):
        fill_surface(kept, (0., 0., 1., 1.))
    assert at(fbo, 8, 8) == RED


def test_the_surface_can_be_drawn_on_between_frames() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    # It has no surface before it was shown once.
    assert picture.begin_surface() is None
    assert at(fbo, 8, 8) == RED

    surface = picture.begin_surface()
    with pytest.raises(RuntimeError):
        picture.begin_surface()
    fill_surface(surface, (0., 0., 1., 1.), (0., 32., 32., 32.))
    picture.end_surface()
    with pytest.raises(RuntimeError):
        picture.end_surface()
    with pytest.raises(ValueError):
        fill_surface(surface, (0., 0., 1., 1.))

    # What was there stays, what was drawn is over it, and the picture was
    # not asked for again.
    assert at(fbo, 8, 8) == BLUE
    assert at(fbo, 56, 8) == RED
    assert at(fbo, 56, 56) == GREEN
    assert len(picture.surfaces) == 1


def test_drawing_that_was_not_ended_ends_when_the_picture_is_shown() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    assert at(fbo, 8, 8) == RED
    surface = picture.begin_surface()
    fill_surface(surface, (0., 0., 1., 1.))
    fbo.ask_update()
    assert at(fbo, 8, 8) == BLUE
    with pytest.raises(ValueError):
        fill_surface(surface, (1., 0., 0., 1.))
    assert picture.begin_surface() is not None
    picture.end_surface()


def test_the_picture_is_laid_over_what_is_there() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        Color(0, 0, 1, 1)
        Rectangle(size=(64, 64))
        Color(1, 1, 1, 1)
        picture = Picture(color=(1., 0., 0., .5))
    # Half of the red over the blue, and the green that hides it.
    assert near(at(fbo, 8, 8), (128, 0, 128, 255))
    assert at(fbo, 56, 56) == GREEN
    # The image holds premultiplied colour, as Skia draws.
    assert near(image_at(picture.image, 8, 56), (128, 0, 0, 128))


def test_where_skia_drew_nothing_what_is_there_shows() -> None:
    fbo = make_fbo(64, 64)

    class Corner(SkiaSurfaceInstruction):
        def draw_surface(self, surface: object) -> None:
            fill_surface(surface, (1., 0., 0., 1.), (0., 0., 32., 32.))

    with fbo:
        Color(0, 0, 1, 1)
        Rectangle(size=(64, 64))
        Color(1, 1, 1, 1)
        corner = Corner()
    assert at(fbo, 8, 56) == RED
    assert at(fbo, 56, 8) == BLUE
    assert image_at(corner.image, 56, 56) == NOTHING


def test_opacity_is_in_how_the_picture_is_shown() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    picture.opacity = .5
    assert near(at(fbo, 8, 8), (128, 0, 0, 255))
    assert image_at(picture.image, 8, 56) == RED
    assert len(picture.surfaces) == 1


def test_a_post_shader_works_on_what_skia_drew() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    assert at(fbo, 8, 8) == RED
    with open(os.path.join(SHADERS, 'tint.spvasm')) as stream:
        shader = VkShader(spirv_assemble(stream.read()), input=Tint())
    picture.add_post_shader(shader)
    assert at(fbo, 8, 8) == BLUE
    assert picture.image is not picture.content
    assert len(picture.surfaces) == 1

    # A new picture goes through the shader again.
    picture.color = (0., 1., 0., 1.)
    picture.ask_update()
    assert at(fbo, 8, 8) != BLUE
    picture.remove_post_shader(shader)
    assert at(fbo, 8, 8) == GREEN


def test_it_is_drawn_into_a_canvas_with_an_image_of_its_own() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        canvas = VkCanvas()
    with canvas:
        Color(0, 0, 1, 1)
        Rectangle(size=(64, 64))
        Color(1, 1, 1, 1)
        picture = Picture(rect=(32, 0, 32, 32))
    assert at(fbo, 8, 8) == BLUE
    assert at(fbo, 40, 8) == RED
    assert at(fbo, 56, 24) == GREEN
    assert image_at(canvas.image, 40, 56) == RED
    assert len(picture.surfaces) == 1


def test_kivys_text_can_be_drawn_while_the_surface_is_handed_out() -> None:
    from kivy.core.text import Label

    fbo = make_fbo(64, 64)
    sizes: list[tuple[int, int]] = []

    class Labelled(SkiaSurfaceInstruction):
        def draw_surface(self, surface: object) -> None:
            fill_surface(surface, (1., 0., 0., 1.))
            # Skia draws this into a texture of Kivy's, in between.
            label = Label(text='Skia', font_size=20)
            label.refresh()
            sizes.append(label.texture.size)
            fill_surface(surface, (0., 1., 0., 1.), (32., 0., 32., 32.))

    with fbo:
        Labelled()
    assert at(fbo, 8, 8) == RED
    assert at(fbo, 56, 56) == GREEN
    assert sizes and sizes[0][0] > 0


def test_it_holds_no_instructions() -> None:
    picture = Picture()
    with pytest.raises(TypeError):
        picture.add(Rectangle())
    with pytest.raises(TypeError):
        with picture:
            Rectangle()


def test_the_surface_goes_with_the_instruction() -> None:
    fbo = make_fbo(64, 64)
    with fbo:
        picture = Picture()
    assert at(fbo, 8, 8) == RED
    gone = ref(picture)
    fbo.remove(picture)
    del picture
    gc.collect()
    assert gone() is None
    assert at(fbo, 8, 8) == BLACK

    # And another one draws after it.
    with fbo:
        Picture(color=(0., 0., 1., 1.))
    assert at(fbo, 8, 8) == BLUE


def test_the_window_shows_the_picture(window: WindowBase) -> None:
    from kivy.uix.widget import Widget

    class Shown(Widget):
        def __init__(self, **kwargs: object) -> None:
            super().__init__(**kwargs)
            with self.canvas:
                # The bottom left quarter of the window.
                self.picture: Picture = Picture(
                    rect=(0, 0, window.width / 2., window.height / 2.))

    def shown() -> tuple[Pixel, Pixel, Pixel]:
        # What the window hands to the display: the middle of the top right
        # and of the bottom left eighth of the picture, and the middle of
        # the window's top right quarter.
        surface = window._win.surface
        surface.capture_next_present()
        window.dispatch('on_draw')
        window.dispatch('on_flip')
        image = surface.captured()
        if image is None:
            pytest.skip('the swapchain cannot be read back here')
        width, height, pixels = image

        def pixel(x: int, y: int) -> Pixel:
            start = (y * width + x) * 4
            return tuple(pixels[start:start + 4])

        return (pixel(width * 3 // 8, height * 5 // 8),
                pixel(width // 8, height * 7 // 8),
                pixel(width * 3 // 4, height // 4))

    # What the tests before this one left on the window is set aside.
    others = list(window.children)
    colour = window.clearcolor
    for other in others:
        window.remove_widget(other)
    window.clearcolor = (0, 0, 0, 1)
    widget = Shown()
    window.add_widget(widget)
    try:
        assert shown() == (GREEN, RED, BLACK)
        widget.picture.color = (0., 0., 1., 1.)
        widget.picture.ask_update()
        assert shown() == (GREEN, BLUE, BLACK)
    finally:
        window.remove_widget(widget)
        for other in reversed(others):
            window.add_widget(other)
        window.clearcolor = colour
