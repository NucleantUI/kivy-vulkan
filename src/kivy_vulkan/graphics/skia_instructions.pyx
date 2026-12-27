# cython: annotation_typing=False
# Docstrings: skia_instructions.pyi.
include "../include/config.pxi"
include "opcodes.pxi"

from cpython.pycapsule cimport PyCapsule_New, PyCapsule_SetName
from libc.math cimport ceil
from libc.stdint cimport uint32_t

from collections.abc import Sequence
from weakref import ref

from kivy.clock import Clock

from kivy.graphics.instructions cimport (
    Instruction, RenderContext, getActiveContext)
from kivy_vulkan.graphics.vk_instructions cimport VkCanvas, VkImage
from kivy_vulkan.graphics.vulkan_backend.vkgl_direct cimport vkgl_direct_api
from kivy_vulkan.graphics.vulkan_backend.vulkan_context cimport vulkan_direct_table
from kivy_vulkan.skia._skia cimport (
    surface_flush, surface_generation, surface_of)

__all__ = ('SkiaSurfaceInstruction',)


cdef const vkgl_direct_api *_api = \
    <const vkgl_direct_api *>vulkan_direct_table()

# What the capsule of a surface is called while it is handed over, which
# is the name skia-python's Surface.FromCapsule() takes, and after.
cdef const char *_SURFACE = "SkSurface"
cdef const char *_SURFACE_ENDED = "SkSurface, ended"

# The most pixels a side has, as VkCanvas places a rectangle.
cdef int _LONGEST = 8192

# The instructions that are shown and have an update_canvas() of their own,
# as weak references, and the one event of the Clock that is there while
# there are any. The display paces the Clock: each of its frames updates
# every one of them and has it drawn again. One that was not drawn at the
# frame before is shown no longer, and is left out until it is drawn again.
cdef list _updated = []
cdef object _frame_event = None


cdef int _update_at_each_frame(SkiaSurfaceInstruction instruction) except -1:
    global _frame_event
    instruction._listed = True
    _updated.append(ref(instruction))
    if _frame_event is None:
        _frame_event = Clock.schedule_interval(_frame, 0)
    return 0


def _frame(dt: float) -> bool:
    global _frame_event
    cdef SkiaSurfaceInstruction instruction
    cdef list shown = []
    for reference in _updated:
        instruction = reference()
        if instruction is None:
            continue
        if not instruction._drawn:
            instruction._listed = False
            continue
        instruction._drawn = False
        shown.append(instruction)
    # Before any is updated: an update can have another one drawn.
    _updated[:] = [ref(instruction) for instruction in shown]
    for instruction in shown:
        instruction.update_canvas(dt)
        instruction._touch()
    if not _updated:
        _frame_event = None
        return False
    return True


cdef class SkiaSurfaceInstruction(VkCanvas):
    # What it holds, and what a subclass in Cython has: skia_instructions.pxd.

    def __init__(
            self, *, rect: Sequence[float] | None = None,
            **kwargs: object) -> None:
        self._surface = NULL
        self._changed = False
        self._generation = 0
        self._fresh = False
        self._showing = False
        self._listed = False
        self._drawn = False
        self._updates = getattr(type(self), 'update_canvas') is not \
            _NO_UPDATE
        # Sets `rect`, and with it the first surface.
        VkCanvas.__init__(self, rect=rect, **kwargs)

    @property
    def rect(self) -> tuple[float, float, float, float] | None:
        return self._rect

    @rect.setter
    def rect(self, value: Sequence[float] | None) -> None:
        VkCanvas.rect.__set__(self, value)
        self._fit()

    cpdef add(self, Instruction c):
        raise TypeError(
            '{}: Skia draws its picture, it holds no instructions'.format(
                type(self).__name__))

    cpdef insert(self, int index, Instruction c):
        raise TypeError(
            '{}: Skia draws its picture, it holds no instructions'.format(
                type(self).__name__))

    @property
    def surface_size(self) -> tuple[int, int] | None:
        if self._content is None:
            return None
        return self._content._width, self._content._height

    cpdef on_surface(self, object surface):
        pass

    cpdef on_canvas(self):
        pass

    cpdef update_canvas(self, double dt):
        pass

    def ask_update(self) -> None:
        self._changed = True
        self._touch()

    cdef int _fit(self) except -1:
        # The pixels `rect` takes up when nothing scales it, as _place()
        # counts them. Drawn at another size, apply() makes another surface.
        cdef int width, height
        if self._rect is None:
            return 0
        width = min(<int>ceil(self._rect_values[2] - .001), _LONGEST)
        height = min(<int>ceil(self._rect_values[3] - .001), _LONGEST)
        if width <= 0 or height <= 0:
            return 0
        if self._content is None or self._content._width != width or \
                self._content._height != height:
            self._make(width, height)
            self._touch()
        self._made_for[0] = self._rect_values[2]
        self._made_for[1] = self._rect_values[3]
        return 0

    cdef int _make(self, int width, int height) except -1:
        # The image before is let go of at the end of this, after whoever
        # has an object of its surface has let go of that.
        cdef VkImage before = self._content
        cdef VkImage image = VkImage(width, height)
        cdef void *surface
        # Nothing drawn is transparent; the clear is on the queue before
        # Skia has the image.
        _api.target_clear(image._target, NULL)
        surface = surface_of(image._target)
        self._content = image
        self._image = None
        self._spare_a = None
        self._spare_b = None
        self._made_for[0] = self._rect_values[2]
        self._made_for[1] = self._rect_values[3]
        self._surface = surface
        self._generation = 0
        self._changed = True
        self._fresh = True
        self._passes_dirty = True
        # The capsule is how the surface gets to whoever draws on it, and
        # is kept by no one: the surface cannot be taken out of it again.
        capsule = PyCapsule_New(surface, _SURFACE, NULL)
        try:
            self.on_surface(capsule)
        finally:
            PyCapsule_SetName(capsule, _SURFACE_ENDED)
        return 0

    cdef bint _moved_only(self, const int *px):
        # The rectangle has the size the surface was made for and takes up
        # one pixel more or less: it is somewhere else by part of a pixel.
        cdef VkImage content = self._content
        if self._rect is None or \
                self._rect_values[2] != self._made_for[0] or \
                self._rect_values[3] != self._made_for[1]:
            return False
        return abs(px[2] - content._width) <= 1 and \
            abs(px[3] - content._height) <= 1

    cdef int apply(self) except -1:
        cdef int px[4]
        cdef int viewport[4]
        cdef int index
        cdef float tint[4]
        cdef const float *tinted = NULL
        cdef uint32_t generation
        cdef double opacity
        cdef RenderContext context
        if not self._place(px, viewport):
            return 0

        self._showing = True
        try:
            if self._content is not None and self._moved_only(px):
                px[2] = self._content._width
                px[3] = self._content._height
            elif self._content is None or \
                    self._content._width != px[2] or \
                    self._content._height != px[3]:
                self._make(px[2], px[3])
            for index in range(4):
                self._px[index] = px[index]

            # About to be shown with this surface for the first time.
            if self._fresh:
                self._fresh = False
                self.on_canvas()

            # What was drawn on the surface since it was last shown.
            generation = surface_generation(self._surface)
            if self._changed or generation != self._generation:
                self._changed = False
                self._generation = generation
                surface_flush(self._content._target)
                self._passes_dirty = True
        finally:
            self._showing = False
        self._drawn = True
        if self._updates and not self._listed:
            _update_at_each_frame(self)

        if self._passes_dirty or self._is_animated():
            self._run_passes()
            self._passes_dirty = False

        # Laid over what is there, as a target is: premultiplied colour,
        # which is how Skia draws.
        opacity = self._opacity
        context = getActiveContext()
        if context is not None:
            opacity *= context.get_state('opacity')
        if opacity != 1.:
            for index in range(4):
                tint[index] = <float>opacity
            tinted = tint
        if not _api.blit(self._image._target, px, tinted):
            raise RuntimeError('{}: {}'.format(
                type(self).__name__,
                _api.last_error().decode('utf-8', 'replace')))
        self._watch_clock()
        return 0


# The update_canvas() of the class itself, which does nothing: what a
# subclass's own is told from.
cdef object _NO_UPDATE = getattr(SkiaSurfaceInstruction, 'update_canvas')
