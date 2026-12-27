# What a display hands the clock, for the Cython modules that are one.
# Docstrings: clock.pyi.

# A refresh of the display: when the frame now to be made is shown, and the
# time from one refresh to the next, both in seconds.
cdef struct Frame:
    double timestamp
    double period


cdef class NativeFrameSource:
    cdef bint is_active(self) except -1
    cdef bint wait(self, double timeout, Frame *frame) except -1
    cdef bint take(self, Frame *frame) except -1
    cdef int descriptor(self) except? -1
    cdef int wake(self) except -1
