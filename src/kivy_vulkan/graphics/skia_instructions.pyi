'''
Skia instructions
=================

An instruction whose picture is drawn with Skia by someone else: it has the
surface, and hands it over in a capsule. Nothing here draws. A library that
wraps Skia makes its own object of the surface when it is handed it
(skia-python: ``skia.Surface.FromCapsule(capsule)``), keeps that, and draws
on it with Skia's own calls whenever it likes::

    import skia
    from kivy_vulkan.graphics.skia_instructions import SkiaSurfaceInstruction


    class Picture(SkiaSurfaceInstruction):
        def on_surface(self, surface: object) -> None:
            self.skia_surface = skia.Surface.FromCapsule(surface)


    with widget.canvas:
        picture = Picture(rect=(0, 0, 100, 100))

    canvas = picture.skia_surface.getCanvas()
    canvas.drawCircle(50, 50, 40, skia.Paint(Color=skia.ColorRED))
    picture.ask_update()

The surface is Skia's own, on the Vulkan device Kivy draws with: an image of
that device, drawn on by the Skia this package has. What takes it out of the
capsule has to be built with the same Skia, of the same build.

In Cython the class is inherited from ``skia_instructions.pxd``.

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
    shown, its first row the top one, as Skia counts. It is transparent
    until it is drawn on, holds what was drawn until that is drawn over,
    and is laid over what is there with the opacity of the instruction.

    It is made when `rect` is set, for the size given, so it can be drawn
    on right away. With no `rect` it is made when the instruction is first
    drawn. Another one, empty, takes its place when the rectangle takes up
    another number of pixels; one that is only moved is kept.

    A subclass draws in two methods of its own, and needs no Clock for
    it: :meth:`on_canvas`, when the instruction is about to be shown, and
    :meth:`update_canvas`, at each frame while it is shown. What is drawn
    at any other time is shown at the next frame Kivy draws:
    :meth:`ask_update` has one drawn. Whoever draws on the surface never
    flushes or submits it.

    :Parameters:
        `rect`: tuple, defaults to None
            See :attr:`~kivy_vulkan.graphics.vk_instructions.VkCanvas.rect`.
    '''

    def __init__(
        self, *, rect: Rect | None = None, **kwargs: object
    ) -> None: ...

    @property
    def surface_size(self) -> tuple[int, int] | None:
        '''The width and height of the surface in pixels. None while there
        is none yet.'''

    def on_surface(self, surface: object) -> None:
        '''Called with each surface when it is made, the first and every
        one that takes its place: `surface` is a capsule named ``SkSurface``
        that holds Skia's ``SkSurface *``. To be overridden by what keeps
        an object of the surface; as it is, it does nothing.

        The capsule is how the surface gets here and nothing more: the
        surface is taken out of it in this call, and cannot be after it.
        What was made of the surface before is let go of here, and not
        drawn on any more.

        The first call can be while the instruction is being made, before
        the ``__init__`` of a subclass has gone on.'''

    def on_canvas(self) -> None:
        '''Called when the instruction is about to be shown with a surface
        it was not shown with before: the first time it is drawn, and each
        time after another surface took the place of its own, which is an
        empty one. To be overridden; what is drawn here is in that frame.'''

    def update_canvas(self, dt: float) -> None:
        '''Called at each frame while the instruction is shown, with the
        seconds since the frame before, when a subclass has one of its own:
        the instruction is then drawn again at each frame. It is not called
        before the instruction was drawn once, nor after it is taken out of
        what is drawn.

        The frames are the Clock's, which the display paces.'''

    def ask_update(self) -> None:
        '''Has what was drawn on the surface shown at the next frame.'''

    def add(self, c: Instruction) -> None:
        '''A ``TypeError``: it holds no instructions.'''

    def insert(self, index: int, c: Instruction) -> None:
        '''A ``TypeError``: it holds no instructions.'''
