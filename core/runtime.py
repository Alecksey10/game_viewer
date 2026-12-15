"""Жизненный цикл модулей сессии: подписки, экземпляры run, запросы к клиенту.

Документация: `requirements/architecture/04_contracts.md` § 4 и § 5.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from typing import Any, Callable, Iterable, Mapping

from .events import Event, EventKind, Inbox
from .heap import Heap, ValueView
from .module import Module, Unsatisfied
from .ports import ClientLink
from .registry import Registry, RegistryError
from .shapes import ShapeError

log = logging.getLogger(__name__)


class SessionRuntime:
    """Рабочее множество одной сессии: значения, экземпляры и подписки."""

    def __init__(
        self,
        session_id: str,
        registry: Registry,
        link: ClientLink | None = None,
        capabilities: Iterable[str] = (),
        now: Callable[[], float] | None = None,
        request_timeout: float = 3.0,
        request_attempts: int = 2,
        request_backoff: float = 0.5,
        restart_limit: int = 5,
        restart_delay: float = 0.5,
        on_value: Callable[[str, ValueView], None] | None = None,
        on_expire: Callable[[str, ValueView], None] | None = None,
        services: Mapping[str, Any] | None = None,
        module_configs: dict | None = None,
    ) -> None:
        self.session_id = session_id
        self._registry = registry
        self._link = link
        self._capabilities = frozenset(capabilities)
        self._clock = now or time.monotonic
        self._request_timeout = request_timeout
        self._request_attempts = request_attempts
        self._request_backoff = request_backoff
        self._restart_limit = restart_limit
        self._restart_delay = restart_delay
        self._on_value = on_value
        self._expire_listener = on_expire
        self._services = dict(services or {})
        self._module_configs = dict(module_configs or {})

        self._heap = Heap()
        self._refs: Counter[str] = Counter()
        self._waiting: set[str] = set()
        self._inboxes: dict[str, Inbox] = {}
        self._signals: dict[str, asyncio.Event] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._request_tasks: dict[str, asyncio.Task] = {}
        self._expire_handles: dict[str, asyncio.TimerHandle] = {}
        self._last_refresh: dict[str, float] = {}

    # --- чтение состояния ---

    def value(self, module_id: str) -> ValueView | None:
        return self._heap.get(module_id)

    def clock(self) -> float:
        return self._clock()

    def capabilities(self) -> frozenset[str]:
        return self._capabilities

    def is_active(self, module_id: str) -> bool:
        return self._refs.get(module_id, 0) > 0

    # --- активация ---

    def activate(self, modules: Iterable[str]) -> None:
        for module_id in self._registry.order(modules):
            missing = [
                name
                for name in self._registry.get(module_id).contract.uses
                if name not in self._services
            ]
            if missing:
                raise ValueError(f"{module_id}: нет сервисов {', '.join(missing)}")
            self._refs[module_id] += 1
            if self._refs[module_id] == 1:
                self._on_enter(module_id)

    def deactivate(self, modules: Iterable[str]) -> None:
        for module_id in self._registry.order(modules):
            if module_id not in self._refs:
                continue
            self._refs[module_id] -= 1
            if self._refs[module_id] <= 0:
                del self._refs[module_id]
                self._on_leave(module_id)

    def _on_enter(self, module_id: str) -> None:
        module = self._registry.get(module_id)
        if module.contract.kind == "computed":
            if self._needs_ready(module):
                self._start_computed(module)
            else:
                self._waiting.add(module_id)
        elif module.contract.kind == "requested":
            self._schedule_request(module_id)

    def _on_leave(self, module_id: str) -> None:
        self._waiting.discard(module_id)
        self._stop_computed(module_id)
        task = self._request_tasks.pop(module_id, None)
        if task is not None:
            task.cancel()
        self._last_refresh.pop(module_id, None)

    def stop(self) -> None:
        for module_id in list(self._refs):
            self._refs[module_id] = 0
            self._on_leave(module_id)
        self._refs.clear()
        self._waiting.clear()
        for handle in self._expire_handles.values():
            handle.cancel()
        self._expire_handles.clear()

    def _needs_ready(self, module: Module) -> bool:
        return all(self._heap.get(need.id) is not None for need in module.contract.needs)

    def _wake_waiting(self) -> None:
        for module_id in list(self._waiting):
            module = self._registry.get(module_id)
            if self._needs_ready(module):
                self._waiting.discard(module_id)
                self._start_computed(module)

    # --- вычисляемые модули ---

    def _start_computed(self, module: Module) -> None:
        module_id = module.contract.id
        if module_id in self._inboxes:
            return
        inbox = Inbox()
        signal = asyncio.Event()
        self._inboxes[module_id] = inbox
        self._signals[module_id] = signal
        self._tasks[module_id] = asyncio.create_task(
            self._run_module(module, inbox, signal), name=f"module:{module_id}"
        )
        inbox.push(Event(EventKind.READY, module_id))

    async def _run_module(self, module: Module, inbox: Inbox, signal: asyncio.Event) -> None:
        module_id = module.contract.id
        restarts = 0
        while not signal.is_set():
            ctx = RuntimeCtx(self, module_id, signal)
            try:
                await module.run(inbox, ctx)  # type: ignore[misc]
                log.warning("модуль %s: run завершился сам", module_id)
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                restarts += 1
                log.exception("модуль %s: сбой (перезапуск %s)", module_id, restarts)
                if restarts > self._restart_limit:
                    log.error("модуль %s: предел перезапусков", module_id)
                    return
                await asyncio.sleep(min(self._restart_delay * 2 ** (restarts - 1), 5.0))
                if signal.is_set():
                    return
                inbox.push(Event(EventKind.READY, module_id))

    def _stop_computed(self, module_id: str) -> None:
        signal = self._signals.pop(module_id, None)
        if signal is not None:
            signal.set()
        inbox = self._inboxes.pop(module_id, None)
        if inbox is not None:
            inbox.close()
        task = self._tasks.pop(module_id, None)
        if task is not None:
            task.cancel()

    # --- публикация и инвалидация ---

    def publish(self, module_id: str, value: Any) -> None:
        module = self._registry.get(module_id)
        try:
            module.contract.output.validate(value)
        except ShapeError as error:
            log.warning("модуль %s: значение не по форме: %s", module_id, error)
            return
        view = self._heap.publish(module_id, value, module.contract.ttl, self._clock())
        self._fan_out(module_id, EventKind.UPDATE)
        self._schedule_expire(module_id, view.version)
        self._wake_waiting()
        if self._on_value is not None:
            try:
                self._on_value(module_id, view)
            except Exception:
                log.exception("подписчик значений %s упал", module_id)

    def _fan_out(self, module_id: str, kind: EventKind) -> None:
        for dependent in self._registry.dependents(module_id):
            inbox = self._inboxes.get(dependent)
            if inbox is not None:
                inbox.push(Event(kind, module_id))

    def _schedule_expire(self, module_id: str, version: int) -> None:
        handle = self._expire_handles.pop(module_id, None)
        if handle is not None:
            handle.cancel()
        ttl = self._registry.get(module_id).contract.ttl
        if ttl == "session":
            return
        loop = asyncio.get_running_loop()
        self._expire_handles[module_id] = loop.call_later(
            float(ttl), self._on_expire, module_id, version
        )

    def _on_expire(self, module_id: str, version: int) -> None:
        self._expire_handles.pop(module_id, None)
        view = self._heap.get(module_id)
        if view is None or view.version != version:
            return
        self._fan_out(module_id, EventKind.EXPIRE)
        module = self._registry.get(module_id)
        if module.contract.kind == "requested" and self.is_active(module_id):
            self._schedule_request(module_id)
        # `requested` вот-вот получит новый кадр по TTL: не мигаем значением у клиента.
        # Если запрос даже не поставлен (нет линка или хендлера) — значение устарело.
        if module.contract.kind != "requested" or module_id not in self._request_tasks:
            self._notify_expire(module_id, view)

    def _notify_expire(self, module_id: str, view: ValueView) -> None:
        """Сообщить подписчику, что значение больше не актуально."""
        if self._expire_listener is None:
            return
        try:
            self._expire_listener(module_id, view)
        except Exception:
            log.exception("подписчик истечения %s упал", module_id)

    # --- клиентские события и запросы ---

    def client_event(self, module_id: str, payload: Any) -> bool:
        if not self.is_active(module_id):
            log.info("модуль %s не активен: событие отброшено", module_id)
            return False
        module = self._registry.get(module_id)
        if module.contract.kind != "client":
            raise RegistryError(f"{module_id}: не клиентский модуль")
        self.publish(module_id, payload)
        return True

    def service(self, name: str) -> Any:
        try:
            return self._services[name]
        except KeyError:
            raise KeyError(f"сервис {name!r} не объявлен") from None

    def refresh(self, module_id: str) -> None:
        """Модуль просит `requested`-модуль заново: не чаще `request_backoff` на id."""
        module = self._registry.get(module_id)
        if module.contract.kind != "requested" or not self.is_active(module_id):
            return
        now = self._clock()
        if now - self._last_refresh.get(module_id, float("-inf")) < self._request_backoff:
            return
        self._last_refresh[module_id] = now
        task = self._request_tasks.pop(module_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()
        self._schedule_request(module_id)

    def _schedule_request(self, module_id: str) -> None:
        if module_id in self._request_tasks:
            return
        if module_id not in self._capabilities:
            log.info("модуль %s: клиент не объявил хендлер", module_id)
            return
        if self._link is None:
            log.info("модуль %s: нет линка к клиенту", module_id)
            return
        self._request_tasks[module_id] = asyncio.create_task(
            self._request_loop(module_id), name=f"request:{module_id}"
        )

    async def _request_loop(self, module_id: str) -> None:
        module = self._registry.get(module_id)
        try:
            for attempt in range(1, self._request_attempts + 1):
                payload: Any = None
                try:
                    payload = await asyncio.wait_for(
                        self._link.request(module_id, module.contract.params),
                        timeout=self._request_timeout,
                    )
                except asyncio.TimeoutError:
                    log.warning("модуль %s: таймаут запроса (%s)", module_id, attempt)
                except Exception:
                    log.exception("модуль %s: ошибка запроса (%s)", module_id, attempt)
                else:
                    if self._accept_request(module, payload):
                        return
                if attempt < self._request_attempts:
                    await asyncio.sleep(self._request_backoff * attempt)
            log.warning("модуль %s: ответ не подошёл, значение неизвестно", module_id)
        finally:
            if self._request_tasks.get(module_id) is asyncio.current_task():
                del self._request_tasks[module_id]

    def _accept_request(self, module: Module, payload: Any) -> bool:
        """Разбор ответа делает сам модуль (`parse`), ядро лишь публикует результат."""
        try:
            value = module.parse(payload) if module.parse is not None else payload
        except Unsatisfied as error:
            log.info("модуль %s: данные не подходят (%s)", module.contract.id, error)
            return False
        except Exception:
            log.exception("модуль %s: разбор ответа упал", module.contract.id)
            return False
        self.publish(module.contract.id, value)
        return True


class RuntimeCtx:
    """Ctx для одного экземпляра run."""

    __slots__ = ("_runtime", "_module_id", "_signal", "_config")

    def __init__(self, runtime: SessionRuntime, module_id: str, signal: asyncio.Event) -> None:
        self._runtime = runtime
        self._module_id = module_id
        self._signal = signal
        self._config = {}

    def get(self, module_id: str) -> ValueView | None:
        return self._runtime.value(module_id)

    def config(self, key: str, default: Any = ...) -> Any:
        """Прочитать настройку модуля из конфига.

        Ищет в порядке: локальный _config модуля → глобальные module_configs → default.
        """
        if key in self._config:
            return self._config[key]
        # Fall back to runtime-level module_configs
        mods = self._runtime._module_configs
        if self._module_id in mods:
            val = mods[self._module_id].get(key, ...)
            if val is not ...:
                return val
        return default

    def publish(self, value: Any) -> None:
        self._runtime.publish(self._module_id, value)

    def refresh(self, module_id: str) -> None:
        self._runtime.refresh(module_id)

    def service(self, name: str) -> Any:
        return self._runtime.service(name)

    def now(self) -> float:
        return self._runtime.clock()

    @property
    def signal(self) -> asyncio.Event:
        return self._signal
