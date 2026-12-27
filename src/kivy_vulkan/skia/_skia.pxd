# What other extensions may cimport from Skia's module.

from kivy_vulkan.graphics.vulkan_backend.vkgl_direct cimport vkgl_target

# The image of `target` as a surface of Skia's, an SkSurface *, to draw on
# until surface_end(): skia_implem.h, "A surface for someone else to draw
# on". Both raise SkiaError.
cdef void *surface_begin(vkgl_target *target) except NULL
cdef int surface_end(vkgl_target *target) except -1
