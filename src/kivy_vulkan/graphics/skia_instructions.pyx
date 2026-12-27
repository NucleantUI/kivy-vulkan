# cython: annotation_typing=False
# Docstrings: skia_instructions.pyi.
include "../include/config.pxi"
include "opcodes.pxi"

from cpython.pycapsule cimport PyCapsule_New, PyCapsule_SetName

from collections.abc import Sequence

from kivy.graphics.instructions cimport (
    Instruction, RenderContext, getActiveContext)
from kivy_vulkan.graphics.vk_instructions cimport VkCanvas, VkImage
from kivy_vulkan.graphics.vulkan_backend.vkgl_direct cimport vkgl_direct_api
from kivy_vulkan.graphics.vulkan_backend.vulkan_context cimport vulkan_direct_table
from kivy_vulkan.skia._skia cimport surface_begin, surface_end

__all__ = ('SkiaSurfaceInstruction',)


cdef const vkgl_direct_api *_api = \
    <const vkgl_direct_api *>vulkan_direct_table()

# What the capsule of a surface is called while the surface may be drawn
# on, which is the name skia-python's Surface.FromCapsule() takes, and
# after.
cdef const char *_SURFACE = "SkSurface"
cdef const char *_SURFACE_ENDED = "SkSurface, ended"


cdef class SkiaSurfaceInstruction(VkCanvas):
    # The capsule handed out, until the drawing on its surface ends.
    cdef object _capsule
    # The picture is to be drawn (again).
    cdef bint _stale
    # The size of `rect` the surface was made for.
    cdef double _made_for[2]

    def __init__(
            self, *, rect: Sequence[float] | None = None,
            **kwargs: object) -> None:
        self._capsule = None
        self._stale = True
        VkCanvas.__init__(self, rect=rect, **kwargs)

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

    def draw_surface(self, surface: object) -> None:
        pass

    def ask_update(self) -> None:
        self._stale = True
        self._touch()

    def begin_surface(self) -> object | None:
        if self._capsule is not None:
            raise RuntimeError(
                '{}: its surface is being drawn on already'.format(
                    type(self).__name__))
        if self._content is None:
            return None
        return self._begin()

    def end_surface(self) -> None:
        if self._capsule is None:
            raise RuntimeError(
                '{}: its surface is not being drawn on'.format(
                    type(self).__name__))
        self._end()
        self._touch()

    cdef object _begin(self):
        cdef void *surface = surface_begin(self._content._target)
        self._capsule = PyCapsule_New(surface, _SURFACE, NULL)
        return self._capsule

    cdef int _end(self) except -1:
        capsule = self._capsule
        self._capsule = None
        # Whoever kept the capsule cannot take the surface out of it again.
        PyCapsule_SetName(capsule, _SURFACE_ENDED)
        self._passes_dirty = True
        surface_end(self._content._target)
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
        cdef double opacity
        cdef RenderContext context
        if not self._place(px, viewport):
            return 0

        # Drawing that was begun and not ended ends here: its picture is
        # about to be shown.
        if self._capsule is not None:
            self._end()

        if self._content is not None and self._moved_only(px):
            px[2] = self._content._width
            px[3] = self._content._height
        elif self._content is None or \
                self._content._width != px[2] or \
                self._content._height != px[3]:
            self._content = VkImage(px[2], px[3])
            self._spare_a = None
            self._spare_b = None
            self._made_for[0] = self._rect_values[2]
            self._made_for[1] = self._rect_values[3]
            self._stale = True
        for index in range(4):
            self._px[index] = px[index]

        if self._stale:
            self._stale = False
            capsule = self._begin()
            try:
                self.draw_surface(capsule)
            finally:
                self._end()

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
