"""PySide6-адаптер: окно с QWebEngineView поверх той же страницы. Вторичный уровень.

Документация: `requirements/client_ui.md` § 3.
"""
from __future__ import annotations


def open_window(url: str, title: str = "Dota data") -> int:
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineWidgets import QWebEngineView

    app = QApplication.instance() or QApplication([])
    view = QWebEngineView()
    view.setWindowTitle(title)
    view.resize(900, 600)
    view.setUrl(QUrl(url))
    view.show()
    return app.exec()
