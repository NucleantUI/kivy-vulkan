'''
Skia instructions
=================

An instruction whose picture is drawn with Skia by someone else: it has the
surface, and hands it out. Nothing here draws. A library that wraps Skia
takes the surface out of the capsule it is handed (skia-python:
``skia.Surface.FromCapsule(capsule)``) and draws on it with Skia's own
calls::

    import skia
    from kivy_vulkan.graphics.skia_instructions import SkiaSurfaceInstruction


    class Dot(SkiaSurfaceInstruction):
        def draw_surface(self, surface: object) -> None:
            canvas = skia.Surface.FromCapsule(surface).getCanvas()
            canvas.clear(skia.ColorTRANSPARENT)
            canvas.drawCircle(50, 50, 40, skia.Paint(Color=skia.ColorRED))


    with widget.canvas:
        dot = Dot(rect=(0, 0, 100, 100))

The surface is Skia's own, on the Vulkan device Kivy draws with: an image of
that device, drawn on by the Skia this package has. What takes it out of the
capsule has to be built with the same Skia, of the same build.

Main thread only.
'''

from kivy.graphics.instructions import Instruction
from kivy_vulkan.graphics.vk_instructions import Rect, VkCanvas

__all__ = ('SkiaSurfaceInstruction',)


class SkiaSurfaceInstruction(VkCanvas):
    '''Shows a picture that is drawn on a surface of Skia's.

    It is a :class:`~kivy_vulkan.graphics.vk_instructions.VkCanvas` whose
    image Skia draws, in place of instructions: it is placed by
    :attr:`~kivy_vulkan.graphics.vk_instructions.VkCanvas.rect`, its post
    shaders make a new picture of what Skia drew, and a
    :class:`~kivy_vulkan.graphics.vk_instructions.VkShader` takes it as a
    texture. It holds no instructions: adding one is a ``TypeError``.

    The surface is as many pixels as the rectangle takes up where it is
    shown, its first row the top one, as Skia counts. It holds what was
    drawn on it until it is drawn on again, and is laid over what is there
    with the opacity of the instruction: where nothing was drawn, what is
    under it shows.

    The picture is drawn in :meth:`draw_surface`, when it is needed. Between
    frames it is drawn on between :meth:`begin_surface` and
    :meth:`end_surface`.

    :Parameters:
        `rect`: tuple, defaults to None
            See :attr:`~kivy_vulkan.graphics.vk_instructions.VkCanvas.rect`.
    '''

    def __init__(
        self, *, rect: Rect | None = None, **kwargs: object
    ) -> None: ...

    @property
    def surface_size(self) -> tuple[int, int] | None:
        '''The width and height of the surface in pixels. None until the
        instruction has been drawn: it is then that it gets its surface.'''

    def draw_surface(self, surface: object) -> None:
        '''Called for the picture to be drawn on `surface`, a capsule named
        ``SkSurface`` that holds Skia's ``SkSurface *``. To be overridden;
        as it is, nothing is drawn.

        It is called while the instruction is drawn, when the surface is
        new (the first time, and when the rectangle takes up another number
        of pixels) and after :meth:`ask_update`. A new surface is empty; one
        that is drawn again holds what it held.

        The capsule holds the surface until this returns, and nothing after
        that. What is taken out of it is not kept, and is never flushed or
        submitted: what was drawn goes to the device when this returns.'''

    def ask_update(self) -> None:
        '''Has :meth:`draw_surface` called again at the next frame.'''

    def begin_surface(self) -> object | None:
        '''The capsule of the surface, to draw on it now: between frames,
        over what it holds. :meth:`end_surface` follows, and the picture is
        shown at the next frame without :meth:`draw_surface` being called.

        None before the instruction has been drawn once: it has no surface
        yet. A ``RuntimeError`` when the surface is being drawn on
        already.'''

    def end_surface(self) -> None:
        '''What was drawn since :meth:`begin_surface` goes to the device,
        and the capsule holds the surface no longer. Drawing that was not
        ended ends when the instruction is drawn.

        A ``RuntimeError`` when the surface is not being drawn on.'''

    def add(self, c: Instruction) -> None:
        '''A ``TypeError``: it holds no instructions.'''

    def insert(self, index: int, c: Instruction) -> None:
        '''A ``TypeError``: it holds no instructions.'''
