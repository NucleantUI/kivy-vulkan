# Docstrings: clock.pyi.

from __future__ import annotations

__all__ = (
    'FrameSource', 'DisplayClockBehavior', 'DisplayClockInterruptBehavior',
    'DisplayClockInterruptFreeBehavior', 'ClockDisplay',
    'ClockDisplayInterrupt', 'ClockDisplayFreeInterruptAll',
    'ClockDisplayFreeInterruptOnly', 'DISPLAY_CLOCKS', 'pace_by_display',
    'install')

from typing import TYPE_CHECKING, Protocol

from kivy.clock import (
    ClockBase, ClockBaseFreeInterruptAll, ClockBaseFreeInterruptOnly,
    ClockBaseInterrupt)

if TYPE_CHECKING:
    from collections.abc import Callable
    from threading import Event
    from types import ModuleType

    from kivy.clock import ClockEvent

#: A refresh of the display: when the frame now to be made is shown, and the
#: time from one refresh to the next, both in seconds.
Frame = tuple[float, float]


class FrameSource(Protocol):

    @property
    def active(self) -> bool: ...

    def wait_frame(self, timeout: float) -> Frame | None: ...

    def take_frame(self) -> Frame | None: ...

    def fileno(self) -> int: ...

    def interrupt(self) -> None: ...


async def _asyncio_wait_readable(fd: int, timeout: float) -> bool:
    import asyncio
    loop = asyncio.get_running_loop()
    readable: asyncio.Future[bool] = loop.create_future()

    def told() -> None:
        if not readable.done():
            readable.set_result(True)

    loop.add_reader(fd, told)
    try:
        return await asyncio.wait_for(readable, timeout)
    except asyncio.TimeoutError:
        return False
    finally:
        loop.remove_reader(fd)


async def _trio_wait_readable(fd: int, timeout: float) -> bool:
    import trio  # type: ignore[import-not-found]
    with trio.move_on_after(timeout) as scope:
        await trio.lowlevel.wait_readable(fd)
    return not scope.cancelled_caught


class DisplayClockBehavior:

    if TYPE_CHECKING:
        # What the clock of Kivy that this is put in front of has.
        _async_lib: ModuleType
        _max_fps: float
        _last_tick: float
        _dt: float

        def time(self) -> float: ...

    frame_source: FrameSource | None = None

    FRAME_SOURCE_TIMEOUT: float = 0.25

    _frame_timestamp: float | None = None

    def idle(self) -> float:
        source = self.frame_source
        if source is not None and source.active:
            last = self._frame_timestamp
            while True:
                frame = self._wait_frame(source, self.FRAME_SOURCE_TIMEOUT)
                if frame is None or not self._skips_refresh(frame, last):
                    return self._start_frame(frame, last)
        # No display to wait for, and nothing else is waited for: the frame
        # is made now.
        return self._start_frame(None, None)

    async def async_idle(self) -> float:
        source = self.frame_source
        if source is not None and source.active:
            last = self._frame_timestamp
            while True:
                frame = await self._async_wait_frame(
                    source, self.FRAME_SOURCE_TIMEOUT)
                if frame is None or not self._skips_refresh(frame, last):
                    return self._start_frame(frame, last)
        # No display to wait for: the other tasks get their turn, and the
        # frame is made.
        await self._async_lib.sleep(0)
        return self._start_frame(None, None)

    def _frame_wait_time(self, limit: float) -> float:
        # How long the wait for the next refresh may take: `limit` seconds
        # at most.
        return limit

    def _wait_frame(self, source: FrameSource, limit: float) -> Frame | None:
        return source.wait_frame(self._frame_wait_time(limit))

    async def _async_wait_frame(
            self, source: FrameSource, limit: float) -> Frame | None:
        # A loop with other tasks to run cannot stay in wait_frame(): it
        # waits for the source's file descriptor.
        timeout = self._frame_wait_time(limit)
        frame = source.take_frame()
        if frame is None and timeout > 0:
            # Kivy's clock keeps the module of the async library it was
            # told to use.
            if self._async_lib.__name__ == 'trio':
                readable = await _trio_wait_readable(source.fileno(), timeout)
            else:
                readable = await _asyncio_wait_readable(
                    source.fileno(), timeout)
            if readable:
                frame = source.take_frame()
        else:
            # Nothing was waited for; the other tasks still get their turn
            # at every frame.
            await self._async_lib.sleep(0)
        return frame

    def _skips_refresh(self, frame: Frame, last: float | None) -> bool:
        # maxfps is below the display's rate: refreshes go by.
        fps = self._max_fps
        timestamp, period = frame
        return fps > 0 and last is not None and \
            0 <= timestamp - last < 1 / fps - period / 2

    def _start_frame(self, frame: Frame | None, last: float | None) -> float:
        # `frame`: the refresh the frame is made for, None when it has none
        # of its own. `last`: the timestamp of the refresh before.
        current = self.time()
        measured = current - self._last_tick
        # The time between the two frames on the display, which is what an
        # animation has to advance by. Our own when the two do not belong
        # together: the first frame, or after a pause.
        dt = measured
        timestamp = None
        if frame is not None:
            timestamp, period = frame
            if last is not None and timestamp > last and \
                    abs(timestamp - last - measured) <= 2 * period:
                dt = timestamp - last
        self._frame_timestamp = timestamp
        self._dt = dt
        self._last_tick = current
        return current


class DisplayClockInterruptBehavior(DisplayClockBehavior):

    if TYPE_CHECKING:
        # What Kivy's clocks that can be interrupted have.
        interupt_next_only: bool
        _event: Event
        _get_min_timeout_func: Callable[[], float | None]

        def get_resolution(self) -> float: ...

    # A wait for the display's next refresh is going on, and the time at
    # which it ends by itself, at the latest.
    _frame_waited: bool = False
    _frame_wait_ends: float = 0

    def on_schedule(self, event: ClockEvent) -> None:
        # On the thread that schedules. What has to be called before the
        # wait for the display ends by itself, ends that wait.
        waited = self._frame_waited
        if not event.timeout or (
                waited and not self.interupt_next_only and
                self.time() + event.timeout < self._frame_wait_ends):
            self._event.set()
            if waited:
                source = self.frame_source
                if source is not None:
                    source.interrupt()

    def idle(self) -> float:
        current = super().idle()
        # anything scheduled from now on, if scheduled for the upcoming frame
        # will end the wait of the next idle due to on_schedule.
        # `self._last_tick = current` must happen before clear, which
        # super().idle() has done.
        self._event.clear()
        return current

    async def async_idle(self) -> float:
        current = await super().async_idle()
        self._event.clear()
        return current

    def _frame_wait_time(self, limit: float) -> float:
        # Until the next event is to be called, and not at all when one is
        # to be called now. The order matters: on_schedule(), on another
        # thread, has to see the wait before the events are looked at here.
        now = self.time()
        self._frame_wait_ends = now + limit
        self._frame_waited = True
        if self._event.is_set():
            return 0
        t = self._get_min_timeout_func()
        if not t:
            return 0
        if not self.interupt_next_only:
            # An event is called from a resolution before its time on.
            limit = min(
                limit, max(t - now - 4 / 5. * self.get_resolution(), 0))
        return limit

    def _wait_frame(self, source: FrameSource, limit: float) -> Frame | None:
        try:
            return super()._wait_frame(source, limit)
        finally:
            self._frame_waited = False

    async def _async_wait_frame(
            self, source: FrameSource, limit: float) -> Frame | None:
        try:
            return await super()._async_wait_frame(source, limit)
        finally:
            self._frame_waited = False


class DisplayClockInterruptFreeBehavior(DisplayClockInterruptBehavior):

    def on_schedule(self, event: ClockEvent) -> None:
        if not event.free:  # only wake up for free events
            return
        # free events should use real time not frame time
        event._last_dt = self.time()
        super().on_schedule(event)


class ClockDisplay(DisplayClockBehavior, ClockBase):
    pass


class ClockDisplayInterrupt(DisplayClockInterruptBehavior, ClockBaseInterrupt):
    pass


class ClockDisplayFreeInterruptAll(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptAll):
    pass


class ClockDisplayFreeInterruptOnly(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptOnly):

    if TYPE_CHECKING:
        def _process_free_events(self, last_tick: float) -> None: ...

    # The frame waits for the display. A free event is called when it is
    # due, between two frames, and the wait goes on.

    def _wait_frame(self, source: FrameSource, limit: float) -> Frame | None:
        gives_up = self.time() + limit
        while True:
            frame = super()._wait_frame(
                source, max(gives_up - self.time(), 0))
            if frame is not None:
                return frame
            current = self.time()
            self._event.clear()
            self._process_free_events(current)
            if current >= gives_up:
                return None

    async def _async_wait_frame(
            self, source: FrameSource, limit: float) -> Frame | None:
        gives_up = self.time() + limit
        while True:
            frame = await super()._async_wait_frame(
                source, max(gives_up - self.time(), 0))
            if frame is not None:
                return frame
            current = self.time()
            self._event.clear()
            self._process_free_events(current)
            if current >= gives_up:
                return None


#: Kivy's clocks (``kivy_clock`` in the config), and the one of ours each is
#: given the class of.
DISPLAY_CLOCKS: dict[type, type] = {
    ClockBase: ClockDisplay,
    ClockBaseInterrupt: ClockDisplayInterrupt,
    ClockBaseFreeInterruptAll: ClockDisplayFreeInterruptAll,
    ClockBaseFreeInterruptOnly: ClockDisplayFreeInterruptOnly,
}


def pace_by_display(clock: object) -> None:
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


def install() -> None:
    from kivy import context
    clock = context.get_current_context().get('Clock')
    if clock is None:
        return
    pace_by_display(clock)
    # A context made later (kivy.uix.sandbox) makes its clock of this.
    context._contexts['Clock']['cls'] = type(clock)
