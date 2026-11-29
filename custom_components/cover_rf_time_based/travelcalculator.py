"""Time based position calculation for a cover (or its tilt)."""
from __future__ import annotations

from enum import Enum
import time


class TravelStatus(Enum):
    """Direction of travel."""

    DIRECTION_UP = 1
    DIRECTION_DOWN = 2
    STOPPED = 3


class TravelCalculator:
    """Calculate the position of a cover from the time spent travelling.

    Positions are 0 (closed) to 100 (open).

    ``command_delay`` is the time between sending a command and the motor
    reacting to it. It applies to START and STOP commands alike, so:

    - the displayed position lags the elapsed time by ``command_delay``
      (the motor starts late),
    - a STOP sent at elapsed time ``t`` leaves the cover at the position for
      ``t`` seconds of travel (the motor also stops late), and
    - the target is reached (STOP must be sent) after exactly the travel time.
    """

    def __init__(self, travel_time_down: float, travel_time_up: float, command_delay: float = 0) -> None:
        self.travel_time_down = travel_time_down
        self.travel_time_up = travel_time_up
        self.command_delay = command_delay or 0
        self.position_closed = 0
        self.position_open = 100
        self.last_known_position = 0
        self.travel_to_position = 0
        self.travel_started_time = 0.0
        self.travel_direction = TravelStatus.STOPPED
        self.time_set_from_outside: float | None = None

    # ------------------------------------------------------------------ control
    def start_travel(self, position: int) -> None:
        """Start travelling from the current position to ``position``."""
        current = self._physical_position()
        self.last_known_position = current
        self.travel_to_position = position
        self.travel_started_time = self.current_time()
        if position < current:
            self.travel_direction = TravelStatus.DIRECTION_DOWN
        elif position > current:
            self.travel_direction = TravelStatus.DIRECTION_UP
        else:
            self.travel_direction = TravelStatus.STOPPED

    def start_travel_up(self) -> None:
        """Start travelling to fully open (always, even when already open)."""
        self.last_known_position = self._physical_position()
        self.travel_to_position = self.position_open
        self.travel_started_time = self.current_time()
        self.travel_direction = TravelStatus.DIRECTION_UP

    def start_travel_down(self) -> None:
        """Start travelling to fully closed (always, even when already closed)."""
        self.last_known_position = self._physical_position()
        self.travel_to_position = self.position_closed
        self.travel_started_time = self.current_time()
        self.travel_direction = TravelStatus.DIRECTION_DOWN

    def stop(self) -> None:
        """Stop travelling; keep the position the cover physically stops at."""
        self.set_position(self._physical_position())

    def set_position(self, position: int) -> None:
        """Set a known position (not travelling)."""
        self.last_known_position = position
        self.travel_to_position = position
        self.travel_direction = TravelStatus.STOPPED
        self.travel_started_time = 0.0

    # ------------------------------------------------------------------ queries
    def current_position(self) -> int:
        """Position shown to the user (motor reacts ``command_delay`` late)."""
        if not self.is_traveling():
            return self.last_known_position
        return self._position_after(self._elapsed() - self.command_delay)

    def is_traveling(self) -> bool:
        return self.travel_direction != TravelStatus.STOPPED

    def is_closed(self) -> bool:
        return self.current_position() == self.position_closed

    def is_open(self) -> bool:
        return self.current_position() == self.position_open

    def position_reached(self) -> bool:
        """True when the STOP for the target position must be sent now."""
        if not self.is_traveling():
            return False
        return self._elapsed() >= self._travel_time(self.travel_to_position - self.last_known_position)

    # ------------------------------------------------------------------ helpers
    def _physical_position(self) -> int:
        """Where the cover ends up if a command is sent now (STOP is delayed too)."""
        if not self.is_traveling():
            return self.last_known_position
        return self._position_after(self._elapsed())

    def _position_after(self, seconds: float) -> int:
        relative = self.travel_to_position - self.last_known_position
        if relative == 0:
            return self.travel_to_position
        travel_time = self._travel_time(relative)
        if travel_time <= 0:
            return self.travel_to_position
        progress = max(0.0, min(1.0, seconds / travel_time))
        return int(round(self.last_known_position + relative * progress))

    def _travel_time(self, relative_position: float) -> float:
        full = self.travel_time_up if relative_position > 0 else self.travel_time_down
        return full * abs(relative_position) / (self.position_open - self.position_closed)

    def _elapsed(self) -> float:
        return self.current_time() - self.travel_started_time

    def current_time(self) -> float:
        if self.time_set_from_outside is not None:
            return self.time_set_from_outside
        return time.time()
