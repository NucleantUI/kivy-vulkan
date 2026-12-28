# Docstrings: clock.pyi.

__all__ = (
    'FrameSource', 'NativeFrameSource', 'DisplayClockBehavior',
    'DisplayClockInterruptBehavior', 'DisplayClockInterruptFreeBehavior',
    'ClockDisplay', 'ClockDisplayInterrupt', 'ClockDisplayFreeInterruptAll',
    'ClockDisplayFreeInterruptOnly', 'DISPLAY_CLOCKS', 'pace_by_display',
    'install')

from libc.math cimport fabs

from kivy._clock cimport (
    ClockEvent, CyClockBase, CyClockBaseFree, FreeClockEvent)

from typing import Protocol

from kivy.clock import (
    ClockBase, ClockBaseFreeInterruptAll, ClockBaseFreeInterruptOnly,
    ClockBaseInterrupt)


# MARK: - Frame sources

class FrameSource(Protocol):

    @property
    def active(self): ...

    def wait_frame(self, timeout): ...

    def take_frame(self): ...

    def fileno(self): ...

    def interrupt(self): ...


cdef class NativeFrameSource:
    # What the clock calls. A source written in Cython overrides these five,
    # and is a FrameSource to Python by the methods below.

    cdef bint is_active(self) except -1:
        return False

    cdef bint wait(self, double timeout, Frame *frame) except -1:
        return False

    cdef bint take(self, Frame *frame) except -1:
        return False

    cdef int descriptor(self) except? -1:
        return -1

    cdef int wake(self) except -1:
        return 0

    @property
    def active(self):
        return self.is_active()

    def wait_frame(self, double timeout):
        cdef Frame frame
        if not self.wait(timeout, &frame):
            return None
        return frame.timestamp, frame.period

    def take_frame(self):
        cdef Frame frame
        if not self.take(&frame):
            return None
        return frame.timestamp, frame.period

    def fileno(self):
        return self.descriptor()

    def interrupt(self):
        self.wake()


cdef bint _unpack(object given, Frame *frame) except -1:
    # What a FrameSource of Python gives: a (timestamp, period), or None.
    if given is None:
        return False
    frame.timestamp, frame.period = given
    return True


cdef class _PythonFrameSource(NativeFrameSource):
    # A FrameSource that is not a NativeFrameSource, for the clock to call
    # as one.
    cdef object source

    def __cinit__(self, object source):
        self.source = source

    cdef bint is_active(self) except -1:
        return bool(self.source.active)

    cdef bint wait(self, double timeout, Frame *frame) except -1:
        return _unpack(self.source.wait_frame(timeout), frame)

    cdef bint take(self, Frame *frame) except -1:
        return _unpack(self.source.take_frame(), frame)

    cdef int descriptor(self) except? -1:
        return self.source.fileno()

    cdef int wake(self) except -1:
        self.source.interrupt()
        return 0


# MARK: - The pace of a clock

cdef class DisplayPace:
    # How a clock waits for the display and starts a frame. A clock of this
    # module keeps one (its class is given to a clock that exists, so it
    # can have no C fields of its own), and the kinds of clock differ in the
    # class of it they keep.

    # The display, and what Clock.frame_source was set to.
    cdef NativeFrameSource source
    cdef object given
    # The refresh the last wait gave.
    cdef Frame frame
    # The timestamp of the refresh the last frame was made for, if it had
    # one.
    cdef bint has_last
    cdef double last
    # After a wait that gave no refresh, goes_on() says whether to wait
    # again.
    cdef bint repeats

    cdef int set_source(self, object source) except -1:
        self.given = source
        if source is None or isinstance(source, NativeFrameSource):
            self.source = source
        else:
            self.source = _PythonFrameSource(source)
        return 0

    cdef double wait_time(self, CyClockBase clock, double limit) except? -1:
        # How long the wait for the next refresh may take: `limit` seconds
        # at most.
        return limit

    cdef void wait_ended(self) noexcept:
        pass

    cdef bint goes_on(self, CyClockBase clock, double gives_up) except -1:
        return False

    cdef int idled(self, CyClockBase clock) except -1:
        return 0

    cdef bint wait_once(self, CyClockBase clock, double limit) except -1:
        try:
            return self.source.wait(self.wait_time(clock, limit), &self.frame)
        finally:
            self.wait_ended()

    cdef bint wait(self, CyClockBase clock, double limit) except -1:
        # True when `frame` is the refresh that came.
        cdef double gives_up
        if not self.repeats:
            return self.wait_once(clock, limit)
        gives_up = <double>clock.time() + limit
        while True:
            if self.wait_once(
                    clock, max(gives_up - <double>clock.time(), 0)):
                return True
            if not self.goes_on(clock, gives_up):
                return False

    cdef bint skips(self, double fps) noexcept:
        # maxfps is below the display's rate: refreshes go by.
        cdef double gone
        if fps <= 0 or not self.has_last:
            return False
        gone = self.frame.timestamp - self.last
        return 0 <= gone < 1 / fps - self.frame.period / 2

    cdef double start(self, CyClockBase clock, bint has_frame) except? -1:
        # `has_frame`: the frame is made for the refresh in `frame`.
        cdef double current = clock.time()
        cdef double measured = current - clock._last_tick
        # The time between the two frames on the display, which is what an
        # animation has to advance by. Our own when the two do not belong
        # together: the first frame, or after a pause.
        cdef double dt = measured
        cdef double timestamp
        if has_frame:
            timestamp = self.frame.timestamp
            if self.has_last and timestamp > self.last and \
                    fabs(timestamp - self.last - measured) <= \
                    2 * self.frame.period:
                dt = timestamp - self.last
            self.last = timestamp
        self.has_last = has_frame
        clock._dt = dt
        clock._last_tick = current
        return current

    cdef double idle(self, CyClockBase clock) except? -1:
        cdef NativeFrameSource source = self.source
        cdef double current, limit
        cdef bint has_frame = False
        if source is not None and source.is_active():
            limit = clock.FRAME_SOURCE_TIMEOUT
            while True:
                has_frame = self.wait(clock, limit)
                if not has_frame or not self.skips(clock._max_fps):
                    break
        # With no display to wait for, nothing else is waited for: the
        # frame is made now.
        current = self.start(clock, has_frame)
        self.idled(clock)
        return current


cdef class InterruptPace(DisplayPace):
    # For Kivy's clocks that can be interrupted.

    # A wait for the display's next refresh is going on, and the time at
    # which it ends by itself, at the latest.
    cdef bint waited
    cdef double wait_ends

    cdef double wait_time(self, CyClockBase clock, double limit) except? -1:
        # Until the next event is to be called, and not at all when one is
        # to be called now. The order matters: scheduled(), on another
        # thread, has to see the wait before the events are looked at here.
        cdef double now = clock.time()
        self.wait_ends = now + limit
        self.waited = True
        if clock._event.is_set():
            return 0
        due = clock._get_min_timeout_func()
        if not due:
            return 0
        if not clock.interupt_next_only:
            # An event is called from a resolution before its time on.
            limit = min(limit, max(
                <double>due - now - 4 / 5. * <double>clock.get_resolution(),
                0))
        return limit

    cdef void wait_ended(self) noexcept:
        self.waited = False

    cdef int idled(self, CyClockBase clock) except -1:
        # Anything scheduled from now on for the upcoming frame ends the
        # wait of the next idle, by scheduled(). start() has set the
        # clock's last tick, which has to happen before this.
        clock._event.clear()
        return 0

    cdef int scheduled(self, CyClockBase clock, ClockEvent event) except -1:
        # On the thread that schedules. What has to be called before the
        # wait for the display ends by itself, ends that wait.
        cdef bint waited = self.waited
        cdef NativeFrameSource source
        if not event.timeout or (
                waited and not clock.interupt_next_only and
                <double>clock.time() + event.timeout < self.wait_ends):
            clock._event.set()
            if waited:
                source = self.source
                if source is not None:
                    source.wake()
        return 0


cdef class FreeOnlyPace(InterruptPace):
    # The frame waits for the display. A free event is called when it is
    # due, between two frames, and the wait goes on.

    def __cinit__(self):
        self.repeats = True

    cdef bint goes_on(self, CyClockBase clock, double gives_up) except -1:
        cdef double current = clock.time()
        clock._event.clear()
        (<CyClockBaseFree?>clock)._process_free_events(current)
        return current < gives_up


cdef inline DisplayPace pace_of(object clock):
    cdef DisplayPace pace = clock._pace
    if pace is None:
        pace = clock._pace_type()
        clock._pace = pace
    return pace


# MARK: - Waiting in an async loop

async def _asyncio_wait_readable(fd, timeout):
    import asyncio
    loop = asyncio.get_running_loop()
    readable = loop.create_future()

    def told():
        if not readable.done():
            readable.set_result(True)

    loop.add_reader(fd, told)
    try:
        return await asyncio.wait_for(readable, timeout)
    except asyncio.TimeoutError:
        return False
    finally:
        loop.remove_reader(fd)


async def _trio_wait_readable(fd, timeout):
    import trio
    with trio.move_on_after(timeout) as scope:
        await trio.lowlevel.wait_readable(fd)
    return not scope.cancelled_caught


async def _async_wait_once(CyClockBase clock, DisplayPace pace, double limit):
    # A loop with other tasks to run cannot stay in the source's wait: it
    # waits for the source's file descriptor.
    cdef NativeFrameSource source = pace.source
    cdef double timeout
    cdef bint has_frame
    try:
        timeout = pace.wait_time(clock, limit)
        has_frame = source.take(&pace.frame)
        if not has_frame and timeout > 0:
            # Kivy's clock keeps the module of the async library it was
            # told to use.
            if clock._async_lib.__name__ == 'trio':
                readable = await _trio_wait_readable(
                    source.descriptor(), timeout)
            else:
                readable = await _asyncio_wait_readable(
                    source.descriptor(), timeout)
            if readable:
                has_frame = source.take(&pace.frame)
        else:
            # Nothing was waited for; the other tasks still get their turn
            # at every frame.
            await clock._async_lib.sleep(0)
    finally:
        pace.wait_ended()
    return has_frame


async def _async_wait(CyClockBase clock, DisplayPace pace, double limit):
    # DisplayPace.wait(), for an async loop.
    cdef double gives_up
    if not pace.repeats:
        return await _async_wait_once(clock, pace, limit)
    gives_up = <double>clock.time() + limit
    while True:
        if await _async_wait_once(
                clock, pace, max(gives_up - <double>clock.time(), 0)):
            return True
        if not pace.goes_on(clock, gives_up):
            return False


# MARK: - The clocks

class DisplayClockBehavior:

    FRAME_SOURCE_TIMEOUT = 0.25

    _pace_type = DisplayPace
    _pace = None

    def __init__(self, **kwargs):
        super(DisplayClockBehavior, self).__init__(**kwargs)
        self._pace = self._pace_type()

    @property
    def frame_source(self):
        return pace_of(self).given

    @frame_source.setter
    def frame_source(self, source):
        pace_of(self).set_source(source)

    def idle(self):
        return pace_of(self).idle(self)

    async def async_idle(self):
        cdef CyClockBase clock = self
        cdef DisplayPace pace = pace_of(self)
        cdef NativeFrameSource source = pace.source
        cdef double current
        cdef bint has_frame = False
        if source is not None and source.is_active():
            while True:
                has_frame = await _async_wait(
                    clock, pace, self.FRAME_SOURCE_TIMEOUT)
                if not has_frame or not pace.skips(clock._max_fps):
                    break
        else:
            # No display to wait for: the other tasks get their turn, and
            # the frame is made.
            await self._async_lib.sleep(0)
        current = pace.start(clock, has_frame)
        pace.idled(clock)
        return current


class DisplayClockInterruptBehavior(DisplayClockBehavior):

    _pace_type = InterruptPace

    def on_schedule(self, ClockEvent event not None):
        (<InterruptPace?>pace_of(self)).scheduled(self, event)


class DisplayClockInterruptFreeBehavior(DisplayClockInterruptBehavior):

    def on_schedule(self, FreeClockEvent event not None):
        if not event.free:  # only wake up for free events
            return
        # free events should use real time not frame time
        event._last_dt = self.time()
        (<InterruptPace?>pace_of(self)).scheduled(self, event)


class ClockDisplay(DisplayClockBehavior, ClockBase):
    pass


class ClockDisplayInterrupt(DisplayClockInterruptBehavior, ClockBaseInterrupt):
    pass


class ClockDisplayFreeInterruptAll(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptAll):
    pass


class ClockDisplayFreeInterruptOnly(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptOnly):

    _pace_type = FreeOnlyPace


# Kivy's clocks (``kivy_clock`` in the config), and the one of ours each is
# given the class of.
DISPLAY_CLOCKS = {
    ClockBase: ClockDisplay,
    ClockBaseInterrupt: ClockDisplayInterrupt,
    ClockBaseFreeInterruptAll: ClockDisplayFreeInterruptAll,
    ClockBaseFreeInterruptOnly: ClockDisplayFreeInterruptOnly,
}


def pace_by_display(clock):
    if isinstance(clock, DisplayClockBehavior):
        return
    display = DISPLAY_CLOCKS.get(type(clock))
    if display is None:
        raise TypeError(
            'kivy_vulkan: the Clock is a {}, which is none of Kivy\'s own '
            'clocks ({}): it cannot be paced by the display'.format(
                type(clock).__name__,
                ', '.join(kind.__name__ for kind in DISPLAY_CLOCKS)))
    # The clock stays the object it is, with every event that is scheduled
    # on it: it is given a class of ours, which is a subclass of its own.
    clock.__class__ = display
    clock._pace = display._pace_type()


def install():
    from kivy import context
    clock = context.get_current_context().get('Clock')
    if clock is None:
        return
    pace_by_display(clock)
    # A context made later (kivy.uix.sandbox) makes its clock of this.
    context._contexts['Clock']['cls'] = type(clock)
