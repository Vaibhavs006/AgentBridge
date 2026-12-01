"""Layer 5 (optional) - run a recommended agent alongside the original function.

    bridge = AgentBridge()
    process_order = bridge.wrap("agentbridge.ordermanager.process_order", original=process_order, agent=my_agent)

Modes per flag (default OFF):
  off      -> only the original runs
  shadow   -> original runs and its result is returned; the agent also runs and the two results are compared/logged
  primary  -> agent result is returned; on agent error the original is used, and after N consecutive
              agent errors the flag is automatically rolled back to OFF
`rollback(flag)` is the manual kill switch. Flags can also be forced via env vars:
AGENTBRIDGE_FLAG_<NAME>=off|shadow|primary (NAME upper-cased, non-alphanumerics -> "_").

This wrapper is generic plumbing. AgentBridge does not generate the agents themselves.
"""

import functools
import inspect
import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class Mode(StrEnum):
    OFF = "off"
    SHADOW = "shadow"
    PRIMARY = "primary"


@dataclass
class FlagStats:
    calls: int = 0
    agent_calls: int = 0
    agent_errors: int = 0
    consecutive_errors: int = 0
    agreements: int = 0
    disagreements: int = 0
    rolled_back: bool = False
    rollback_reason: str | None = None


@dataclass
class FlagStore:
    modes: dict[str, Mode] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @staticmethod
    def env_key(flag: str) -> str:
        return "AGENTBRIDGE_FLAG_" + re.sub(r"[^A-Za-z0-9]", "_", flag).upper()

    def get(self, flag: str) -> Mode:
        env = os.getenv(self.env_key(flag))
        if env:
            try:
                return Mode(env.strip().lower())
            except ValueError:
                logger.error("Invalid mode %r in %s; treating as off", env, self.env_key(flag))
                return Mode.OFF
        with self._lock:
            return self.modes.get(flag, Mode.OFF)

    def set(self, flag: str, mode: Mode | str) -> None:
        with self._lock:
            self.modes[flag] = Mode(mode)


def _default_compare(a: Any, b: Any) -> bool:
    return a == b


class AgentBridge:
    def __init__(
        self,
        flags: FlagStore | None = None,
        compare: Callable[[Any, Any], bool] = _default_compare,
        max_consecutive_errors: int = 3,
    ) -> None:
        self.flags = flags or FlagStore()
        self.compare = compare
        self.max_consecutive_errors = max_consecutive_errors
        self.stats: dict[str, FlagStats] = {}
        self._lock = threading.Lock()

    def rollback(self, flag: str, reason: str = "manual rollback") -> None:
        self.flags.set(flag, Mode.OFF)
        st = self._stats(flag)
        st.rolled_back, st.rollback_reason = True, reason
        logger.warning("AgentBridge flag %s rolled back to OFF: %s", flag, reason)

    def _stats(self, flag: str) -> FlagStats:
        with self._lock:
            return self.stats.setdefault(flag, FlagStats())

    def _record_agent_error(self, flag: str, exc: BaseException) -> None:
        st = self._stats(flag)
        st.agent_errors += 1
        st.consecutive_errors += 1
        logger.error("Agent for %s failed (%d consecutive): %r", flag, st.consecutive_errors, exc)
        if self.flags.get(flag) is Mode.PRIMARY and st.consecutive_errors >= self.max_consecutive_errors:
            self.rollback(flag, f"{st.consecutive_errors} consecutive agent errors")

    def _record_comparison(self, flag: str, original: Any, agent: Any) -> None:
        st = self._stats(flag)
        st.consecutive_errors = 0
        try:
            same = self.compare(original, agent)
        except Exception:
            logger.exception("Comparator failed for %s", flag)
            same = False
        if same:
            st.agreements += 1
        else:
            st.disagreements += 1
            logger.info("Shadow disagreement for %s: original=%r agent=%r", flag, original, agent)

    def wrap(self, flag: str, original: Callable[..., Any], agent: Callable[..., Any]) -> Callable[..., Any]:
        if inspect.iscoroutinefunction(original):
            return self._wrap_async(flag, original, agent)

        @functools.wraps(original)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            st = self._stats(flag)
            st.calls += 1
            mode = self.flags.get(flag)
            if mode is Mode.OFF:
                return original(*args, **kwargs)
            if mode is Mode.SHADOW:
                result = original(*args, **kwargs)
                st.agent_calls += 1
                try:
                    self._record_comparison(flag, result, agent(*args, **kwargs))
                except Exception as exc:
                    self._record_agent_error(flag, exc)
                return result
            st.agent_calls += 1
            try:
                out = agent(*args, **kwargs)
                st.consecutive_errors = 0
                return out
            except Exception as exc:
                self._record_agent_error(flag, exc)
                return original(*args, **kwargs)

        return wrapper

    def _wrap_async(self, flag: str, original: Callable[..., Any], agent: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(original)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            st = self._stats(flag)
            st.calls += 1
            mode = self.flags.get(flag)
            if mode is Mode.OFF:
                return await original(*args, **kwargs)
            if mode is Mode.SHADOW:
                result = await original(*args, **kwargs)
                st.agent_calls += 1
                try:
                    out = agent(*args, **kwargs)
                    self._record_comparison(flag, result, await out if inspect.isawaitable(out) else out)
                except Exception as exc:
                    self._record_agent_error(flag, exc)
                return result
            st.agent_calls += 1
            try:
                out = agent(*args, **kwargs)
                out = await out if inspect.isawaitable(out) else out
                st.consecutive_errors = 0
                return out
            except Exception as exc:
                self._record_agent_error(flag, exc)
                return await original(*args, **kwargs)

        return wrapper
