"""Действия пользователя: то, что GUI вызывает, не зная про хендлеры и транспорт.

Документация: `requirements/client_ui.md` § 3.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class ClientSender(Protocol):
    async def send_command(self, kind: str, **params: Any) -> None: ...

    async def send_event(self, module_id: str, payload: Any) -> None: ...


class ColorNotes:
    """Заметки клиента по цветам героев: правки и заказы на переизвлечение.

    Клиент — единственный автор значения `hero_color_notes`: он копит правки
    локально и присылает снимок заметок целиком. `rev` растёт с каждой правкой,
    поэтому повторный заказ на переизвлечение не теряется как дубль.
    """

    def __init__(self, module_id: str, initial: Mapping[str, Any]) -> None:
        self.module_id = module_id
        self._rev = int(initial.get("rev", 0))
        self._overrides = dict(initial.get("overrides") or {})
        self._refresh = list(initial.get("refresh") or [])

    def seed(self) -> tuple[str, dict[str, Any]]:
        """Значение для первого события при подключении: заметок ещё нет."""
        return self.module_id, self.payload()

    def payload(self) -> dict[str, Any]:
        return {
            "rev": self._rev,
            "overrides": dict(self._overrides),
            "refresh": list(self._refresh),
        }

    def override(self, hero: str, color: str) -> dict[str, Any]:
        self._overrides[hero] = color
        self._refresh = []
        self._rev += 1
        return self.payload()

    def refresh(self, hero: str | None = None) -> dict[str, Any]:
        if hero is None:
            self._overrides.clear()
            self._refresh = ["*"]
        else:
            self._overrides.pop(hero, None)
            self._refresh = [hero]
        self._rev += 1
        return self.payload()


class ClientActions:
    def __init__(self, link: ClientSender, colors: ColorNotes | None = None) -> None:
        self._link = link
        self._colors = colors

    async def capture(self) -> None:
        await self._link.send_command("activate_case", case="capture")

    async def override_color(self, hero: str, color: str) -> None:
        """Поправить цвет героя вручную: значение важнее распознанного кадра."""
        if self._colors is None:
            return
        await self._link.send_event(self._colors.module_id, self._colors.override(hero, color))

    async def refresh_colors(self, hero: str | None = None) -> None:
        """Переизвлечь цвет героя; без героя — все цвета."""
        if self._colors is None:
            return
        await self._link.send_event(self._colors.module_id, self._colors.refresh(hero))
