"""Component state contracts shared by every control.

    normal -> hover -> active
           |-> focus (keyboard)
           |-> disabled (not interactive)

``Button.style()`` is the single place mapping a state to colour and weight,
so controls cannot drift apart. Toast and Tooltip hold presentation state only;
rendering stays in ``gameview.py``.
"""
from dataclasses import dataclass
from typing import Optional, Tuple

from . import theme as T

NORMAL = "normal"
HOVER = "hover"
ACTIVE = "active"
FOCUS = "focus"
DISABLED = "disabled"

STATES = (NORMAL, HOVER, ACTIVE, FOCUS, DISABLED)


@dataclass
class Button:
    """Toolbar button with a resolvable visual state."""

    x: float
    y: float
    w: float
    h: float
    text: str
    enabled: bool = True
    hovered: bool = False
    focused: bool = False
    active: bool = False

    @property
    def state(self) -> str:
        if not self.enabled:
            return DISABLED
        if self.active:
            return ACTIVE
        if self.focused:
            return FOCUS
        if self.hovered:
            return HOVER
        return NORMAL

    def hit(self, mx: float, my: float) -> bool:
        return self.x <= mx < self.x + self.w and self.y <= my < self.y + self.h

    def set_active(self, active: bool) -> None:
        self.active = bool(active)

    def style(self) -> Tuple[T.RGBA, T.RGBA, T.RGBA, bool]:
        """Return (background, outline, text colour, bold).

        The outline is reserved for keyboard focus. Other states are carried
        by a subtle fill and text colour, never by a line under the label.
        """
        state = self.state
        if state == DISABLED:
            return (T.C_BTN_DISABLED, T.C_BORDER_SOFT,
                    T.C_BTN_DISABLED_TEXT, False)
        if state == ACTIVE:
            return (T.C_BTN_ACTIVE, T.C_ACCENT, T.C_ACCENT_BRIGHT, True)
        if state == FOCUS:
            return (T.C_BTN_FOCUS, T.C_ACCENT, T.C_ACCENT_BRIGHT, True)
        if state == HOVER:
            return (T.C_BTN_HOVER, T.C_BORDER, T.C_TEXT, False)
        return (T.C_BTN, T.C_BORDER_SOFT, T.C_TEXT_2, False)


@dataclass
class Toast:
    """Transient confirmation shown after an action."""

    message: str = ""
    kind: str = "info"
    remaining: float = 0.0
    ttl: float = T.TOAST_TTL

    def show(self, message: str, kind: str = "info") -> None:
        self.message = message
        self.kind = kind if kind in T.STATUS_COLORS else "info"
        self.remaining = self.ttl

    def tick(self, dt: float) -> None:
        if self.remaining > 0.0:
            self.remaining = max(0.0, self.remaining - dt)

    @property
    def visible(self) -> bool:
        return self.remaining > 0.0 and bool(self.message)


@dataclass
class Tooltip:
    """Delayed hover hint. State only; placement is done by the window."""

    text: str = ""
    x: float = 0.0
    y: float = 0.0
    visible: bool = False
    delay: float = T.TOOLTIP_DELAY


__all__ = ["Button", "Toast", "Tooltip", "STATES", "NORMAL", "HOVER",
           "ACTIVE", "FOCUS", "DISABLED"]
