# What another extension cimports to inherit SkiaSurfaceInstruction in
# Cython: a library that wraps Skia, and keeps its own object of the
# surface with the instruction.

from libc.stdint cimport uint32_t

from kivy_vulkan.graphics.vk_instructions cimport VkCanvas


cdef class SkiaSurfaceInstruction(VkCanvas):
    # Skia's surface on the image of the instruction (`_content`), an
    # SkSurface *; NULL before there is one.
    cdef void *_surface
    # Something was drawn on the surface since it was last put on the
    # queue: because it was said (ask_update()), or by the number of what
    # the surface holds, which is another one then.
    cdef bint _changed
    cdef uint32_t _generation
    # The size of `rect` the surface was made for.
    cdef double _made_for[2]
    # The surface was not shown yet: on_canvas() is due when it is.
    cdef bint _fresh
    # The instruction is being drawn: apply() is going on.
    cdef bint _showing
    # update_canvas() is a subclass's own. Such an instruction is updated
    # at each frame while it is shown: `_listed` says it is among those of
    # the module, and `_drawn` that it was drawn since the frame before.
    cdef bint _updates
    cdef bint _listed
    cdef bint _drawn

    # Called with each surface that is made, in a capsule that is the way
    # it gets there and nothing after: here a subclass in Cython makes its
    # own object of the surface and lets go of the one before.
    cpdef on_surface(self, object surface)

    # What a subclass draws in: when the instruction is about to be shown
    # with a surface it was not shown with before, and at each frame while
    # it is shown, with the seconds since the frame before.
    cpdef on_canvas(self)
    cpdef update_canvas(self, double dt)

    # A surface for `rect` as it is given, ahead of the first draw.
    cdef int _fit(self) except -1
    cdef int _make(self, int width, int height) except -1
    cdef bint _moved_only(self, const int *px)
