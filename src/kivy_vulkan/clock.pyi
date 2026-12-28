'''
The clock, paced by the display
===============================

Kivy's clock sleeps towards ``maxfps``. Here nothing sleeps: a frame is made
when the display asks for its next one, and the time between two frames
(``Clock.frametime``, the ``dt`` of what is scheduled) is the time between
those two refreshes on the display.

Kivy makes its clock when ``kivy.clock`` is imported, of the class the
config names (``[kivy] kivy_clock``), and everything is scheduled on that
object. So no other clock is made: :func:`install` gives the clock that is
there the class of :data:`DISPLAY_CLOCKS` that belongs to its own. It stays
the same object, with what is scheduled on it.

The display is the clock's :attr:`~DisplayClockBehavior.frame_source`, a
:class:`FrameSource`. The window sets it. As long as there is none, or it is
not active, nothing paces the clock: a frame is made at every turn of the
loop.

``maxfps`` below the display's rate lets refreshes go by; above it, it does
nothing.

The wait and the start of a frame are compiled (Cython), and a display that
is a :class:`NativeFrameSource` is asked without a call of Python: the wait
itself runs without the GIL, and a refresh is two C doubles. ``clock.pxd``
has what a Cython module needs to be such a source.
'''

__all__ = (
    'FrameSource', 'NativeFrameSource', 'DisplayClockBehavior',
    'DisplayClockInterruptBehavior', 'DisplayClockInterruptFreeBehavior',
    'ClockDisplay', 'ClockDisplayInterrupt', 'ClockDisplayFreeInterruptAll',
    'ClockDisplayFreeInterruptOnly', 'DISPLAY_CLOCKS', 'pace_by_display',
    'install')

from typing import Protocol

from kivy.clock import (
    ClockBase, ClockBaseFreeInterruptAll, ClockBaseFreeInterruptOnly,
    ClockBaseInterrupt, ClockEvent)

#: A refresh of the display: when the frame now to be made is shown, and the
#: time from one refresh to the next, both in seconds.
Frame = tuple[float, float]


class FrameSource(Protocol):
    '''What a clock waits on for its next frame: the refreshes of a display.
    '''

    @property
    def active(self) -> bool:
        '''Whether there is a display to wait for.'''

    def wait_frame(self, timeout: float) -> Frame | None:
        '''Wait until the display has refreshed since the last frame that
        was given. ``None`` when none came within `timeout` seconds, or
        :meth:`interrupt` ended the wait.
        '''

    def take_frame(self) -> Frame | None:
        '''The refresh that came since the last frame that was given, or
        ``None``. Does not wait.
        '''

    def fileno(self) -> int:
        '''A file descriptor that has something to read from a refresh, or
        :meth:`interrupt`, until :meth:`take_frame`. An async loop waits on
        it: it cannot stay in :meth:`wait_frame`.
        '''

    def interrupt(self) -> None:
        '''End a wait for the next refresh now, with none. From any thread.
        '''


class NativeFrameSource:
    '''A :class:`FrameSource` written in Cython, which the clock asks
    without a call of Python.

    To write one: ``from kivy_vulkan.clock cimport Frame,
    NativeFrameSource``, subclass it and override its five ``cdef``
    methods, which ``clock.pxd`` declares: ``is_active``, ``wait``,
    ``take``, ``descriptor`` and ``wake``. ``wait`` and ``take`` fill the
    ``Frame`` they are handed and return whether they did.

    The methods of :class:`FrameSource` are made of those five, so it is
    one to Python too.
    '''

    @property
    def active(self) -> bool: ...

    def wait_frame(self, timeout: float) -> Frame | None: ...

    def take_frame(self) -> Frame | None: ...

    def fileno(self) -> int: ...

    def interrupt(self) -> None: ...


class DisplayClockBehavior:
    '''Put in front of a clock of Kivy's, it has that clock wait for the
    display where Kivy's sleeps (``idle()`` and ``async_idle()``).

    The four clocks of this module are made of it and its two subclasses.
    '''

    @property
    def frame_source(self) -> FrameSource | None:
        '''The display that paces the clock: a :class:`NativeFrameSource`,
        or any object that has what :class:`FrameSource` names. ``None``
        until a window is made.'''

    @frame_source.setter
    def frame_source(self, source: FrameSource | None) -> None: ...

    FRAME_SOURCE_TIMEOUT: float
    '''The seconds a frame waits for a refresh at most. A display that
    sleeps refreshes nothing: the clock still ticks, this often.
    '''

    def __init__(self, **kwargs: object) -> None: ...

    def idle(self) -> float: ...

    async def async_idle(self) -> float: ...


class DisplayClockInterruptBehavior(DisplayClockBehavior):
    '''For Kivy's clocks that can be interrupted: what is scheduled to be
    called before the next refresh ends the wait for it.
    '''

    def on_schedule(self, event: ClockEvent) -> None: ...


class DisplayClockInterruptFreeBehavior(DisplayClockInterruptBehavior):
    '''For Kivy's clocks that only free events interrupt.'''

    def on_schedule(self, event: ClockEvent) -> None: ...


class ClockDisplay(DisplayClockBehavior, ClockBase):
    '''Kivy's ``default`` clock, paced by the display.'''


class ClockDisplayInterrupt(DisplayClockInterruptBehavior, ClockBaseInterrupt):
    '''Kivy's ``interrupt`` clock, paced by the display.'''


class ClockDisplayFreeInterruptAll(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptAll):
    '''Kivy's ``free_all`` clock, paced by the display.'''


class ClockDisplayFreeInterruptOnly(
        DisplayClockInterruptFreeBehavior, ClockBaseFreeInterruptOnly):
    '''Kivy's ``free_only`` clock, paced by the display: a free event is
    called when it is due, between two frames.
    '''


#: Kivy's clocks, and the one of this module each is given the class of.
DISPLAY_CLOCKS: dict[type, type]


def pace_by_display(clock: object) -> None:
    '''Give `clock`, one of Kivy's four, the class of this module that
    belongs to its own. It stays the object it is, with every event that is
    scheduled on it.

    Raises :class:`TypeError` for a clock of any other class. A clock that
    is paced by the display already is left as it is.
    '''


def install() -> None:
    '''Pace the application's clock (``kivy.clock.Clock``) by the display,
    and have a context that is made later make its clock of the same class.
    '''
