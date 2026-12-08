"""Точка входа сервера: `python -m server` — демо api и engine в одном процессе.

Документация: `requirements/implementation_plan.md` § 4 (транспорт и запуск).
"""
from __future__ import annotations

from .demo import start

if __name__ == "__main__":
    start()
