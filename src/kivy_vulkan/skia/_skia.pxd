# What other extensions may cimport from Skia's module.

from libc.stdint cimport uint32_t

from kivy_vulkan.graphics.vulkan_backend.vkgl_direct cimport vkgl_target

# The image of `target` as a surface of Skia's, an SkSurface *, to draw on
# at any time; surface_flush() has what was drawn since put on the queue,
# and surface_generation() is another number each time something was drawn:
# skia_implem.h, "A surface for someone else to draw on". The first two
# raise SkiaError.
cdef void *surface_of(vkgl_target *target) except NULL
cdef int surface_flush(vkgl_target *target) except -1
cdef uint32_t surface_generation(void *surface) noexcept nogil
