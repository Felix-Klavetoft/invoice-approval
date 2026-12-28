import secrets
import time
from dataclasses import dataclass, field

SESSION_SECONDS = 3600


@dataclass
class Session:
    user: str
    token: str = field(repr=False)
    sees_all: bool
    form_token: str = field(
        default_factory=lambda: secrets.token_urlsafe(32),
        repr=False,
    )
    ends_at: float = field(default_factory=lambda: time.monotonic() + SESSION_SECONDS)
    notice: str | None = None

    def take_notice(self) -> str | None:
        notice, self.notice = self.notice, None
        return notice


class Sessions:
    def __init__(self) -> None:
        self._open: dict[str, Session] = {}

    def start(self, session: Session) -> str:
        now = time.monotonic()
        self._open = {
            key: each for key, each in self._open.items() if each.ends_at > now
        }
        key = secrets.token_urlsafe(32)
        self._open[key] = session
        return key

    def find(self, key: str | None) -> Session | None:
        session = self._open.get(key or "")
        if session is None or session.ends_at <= time.monotonic():
            return None
        return session

    def end(self, key: str | None) -> None:
        self._open.pop(key or "", None)
