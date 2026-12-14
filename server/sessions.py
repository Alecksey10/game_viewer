"""Сессии и рабочие множества: кто активен, какие кейсы включены, что уже видели.

Документация: `requirements/data_refresh.md` § 3,
`requirements/server_data_collection.md` § 5.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from core import ClientLink, Registry, RegistryError, SessionRuntime, ValueView

log = logging.getLogger(__name__)


@dataclass
class Session:
    id: str
    runtime: SessionRuntime
    events: frozenset[str]
    handlers: frozenset[str]
    link: ClientLink | None = None
    cases: set[str] = field(default_factory=set)
    last_seq: int = 0


class SessionManager:
    def __init__(
        self,
        registry: Registry,
        cases: Mapping[str, Iterable[str]],
        link_factory: Callable[[str], ClientLink] | None = None,
        on_value: Callable[[str, str, ValueView], None] | None = None,
        on_expire: Callable[[str, str], None] | None = None,
        services: Mapping[str, Any] | None = None,
        runtime_options: Mapping[str, Any] | None = None,
    ) -> None:
        self._registry = registry
        self._cases = {case_id: frozenset(modules) for case_id, modules in cases.items()}
        self._link_factory = link_factory
        self._on_value = on_value
        self._on_expire = on_expire
        self._services = dict(services or {})
        self._runtime_options = dict(runtime_options or {})
        self._sessions: dict[str, Session] = {}

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def register(
        self,
        session_id: str,
        events: Iterable[str] = (),
        handlers: Iterable[str] = (),
        cases: Iterable[str] = ("gank",),
    ) -> Session:
        existing = self._sessions.get(session_id)
        if existing is not None:
            return existing
        link = self._link_factory(session_id) if self._link_factory is not None else None
        on_value = None
        if self._on_value is not None:
            on_value = lambda module_id, view: self._on_value(session_id, module_id, view)
        on_expire = None
        if self._on_expire is not None:
            on_expire = lambda module_id, view: self._on_expire(session_id, module_id)
        runtime = SessionRuntime(
            session_id,
            self._registry,
            link=link,
            capabilities=handlers,
            on_value=on_value,
            on_expire=on_expire,
            services=self._services,
            **self._runtime_options,
        )
        session = Session(
            id=session_id,
            runtime=runtime,
            events=frozenset(events),
            handlers=frozenset(handlers),
            link=link,
        )
        self._sessions[session_id] = session
        for case_id in cases:
            if case_id in self._cases:
                self.activate_case(session_id, case_id)
            else:
                log.warning(
                    "сессия %s: кейс %r не объявлен (есть: %s)",
                    session_id,
                    case_id,
                    ", ".join(sorted(self._cases)),
                )
        return session

    def drop(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session is not None:
            session.runtime.stop()

    def activate_case(self, session_id: str, case_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            raise KeyError(f"сессия {session_id!r} не зарегистрирована")
        if case_id in session.cases:
            return
        modules = self._cases.get(case_id)
        if modules is None:
            raise KeyError(f"кейс {case_id!r} не объявлен")
        session.cases.add(case_id)
        session.runtime.activate(modules)

    def deactivate_case(self, session_id: str, case_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None or case_id not in session.cases:
            return
        session.cases.discard(case_id)
        session.runtime.deactivate(self._cases[case_id])

    def on_event(self, session_id: str, seq: int, module_id: str, payload: Any) -> bool:
        session = self._sessions.get(session_id)
        if session is None:
            log.warning("сессия %s не найдена: событие отброшено", session_id)
            return False
        if seq <= session.last_seq:
            log.info("сессия %s: seq %s устарел или повторен", session_id, seq)
            return False
        session.last_seq = seq
        if module_id not in session.events:
            log.info("сессия %s: событие %s не объявлено", session_id, module_id)
            return False
        try:
            return session.runtime.client_event(module_id, payload)
        except RegistryError:
            log.warning("сессия %s: %s не клиентский модуль", session_id, module_id)
            return False

    def resolve_response(self, message: Mapping[str, Any]) -> bool:
        session = self._sessions.get(message["session_id"])
        if session is None:
            return False
        resolve = getattr(session.link, "resolve", None)
        if resolve is None:
            return False
        resolve(message)
        return True
