# Документация по коду

Карта «файл → где он описан». Новых требований здесь нет: каждая ссылка ведёт в уже
существующий раздел. Обратные ссылки — в докстрингах самих файлов, строка
`Документация: …`.

Правило: код не пересказывает требования. Меняется поведение — правится раздел, на
который ссылается файл, а докстринг остаётся ссылкой. Если раздел не назван, значит
файл описывает сам себя: докстринг и есть его требование.

## `core/` — ядро без I/O

Слои и правило импорта — `implementation_plan.md` § 2.

| Файл | Что | Где описано |
|---|---|---|
| `core/contract.py` | шапка `Contract`, `manifest()`, хеш | `architecture/04_contracts.md` § 1, § 2 |
| `core/registry.py` | регистрация, проверка требований и версий | `architecture/04_contracts.md` § 2, § 3 |
| `core/compat.py` | вердикты половин, протокол 2 | `architecture/04_contracts.md` § 2, § 3 |
| `core/module.py` | `Module`, `define`, `Unsatisfied` | `architecture/04_contracts.md` § 1, § 4 |
| `core/shapes.py` | формы `output`/`input` | `architecture/04_contracts.md` § 1 |
| `core/heap.py` | последнее значение `{value, at, version}` | `architecture/04_contracts.md` § 5 |
| `core/events.py` | `ready`/`update`/`expire`, очередь модуля | `architecture/04_contracts.md` § 5 |
| `core/runtime.py` | ЖЦ экземпляров, запросы к клиенту, `ctx` | `architecture/04_contracts.md` § 4, § 5 |
| `core/ports.py` | `ClientLink` — что ядру нужно от клиента | `architecture/04_contracts.md` § 4 |
| `core/notice.py` | формат и уровни уведомления | `client_ui.md` § 1, § 2 |
| `core/wire.py` | `jsonable`: значение → JSON для провода | `architecture/04_contracts.md` § 7, `client_ui.md` § 3 |

## `infra/` — транспорт

| Файл | Что | Где описано |
|---|---|---|
| `infra/transport.py` | протокол каналов между api, engine и клиентом | `implementation_plan.md` § 4 |
| `infra/memory.py` | та же шина в памяти процесса | `architecture/04_contracts.md` § 5 |
| `infra/redis_transport.py` | Redis Streams (`commands`, `events`, `tasks`, `responses`) и pub/sub (`values`) | `implementation_plan.md` § 4 |
| `infra/api.py` | FastAPI, WebSocket `/link`, снимок, `ready` | `implementation_plan.md` § 4 |
| `infra/engine.py` | цикл engine: команды, события, ответы, значения | `implementation_plan.md` § 4 |
| `infra/link.py` | линк engine → клиент: задача и ожидание по `request_id` | `architecture/04_contracts.md` § 4 |
| `infra/api_main.py`, `infra/engine_main.py` | процессы `dota-api`, `dota-engine` | `implementation_plan.md` § 4 |

## `server/` — сессии и кейсы

| Файл | Что | Где описано |
|---|---|---|
| `server/build.py` | сборка реестра и сервисов, расширения | `architecture/04_contracts.md` § 2, `architecture/03_extension.md` |
| `server/cases.py` | кейсы: какие модули включает каждый | `server_data_collection.md` § 2 |
| `server/sessions.py` | сессии, рабочие множества, `seq` | `data_refresh.md` § 3, `server_data_collection.md` § 5 |
| `server/notices.py` | значение модуля → `Notice` | `client_ui.md` § 1, § 2 |
| `server/demo.py`, `server/__main__.py` | демо api+engine в одном процессе | `architecture/04_contracts.md` § 8 |

## `client/` — клиент

| Файл | Что | Где описано |
|---|---|---|
| `client/config.py` | адрес сервера, `modules.lock.json`, `modules.options` | `implementation_plan.md` § 4, `modules.md` § 12 |
| `client/catalog/` | каталог половин, внешние пути, сборка | `modules.md` § 12, `architecture/03_extension.md` |
| `client/cli/modules.py` | `dota-modules`: список, пути, включение, сверка | `modules.md` § 12 |
| `client/clock_probe.py` | стенд часов HUD | `modules.md` § 3, `client_ui.md` § 3 |
| `client/__main__.py` | точки входа и флаги клиента | `implementation_plan.md` § 4 |
| `client/logic/core.py` | тикеры, ответы, `ready`, конверт `Frame` | `architecture/04_contracts.md` § 4, `modules.md` § 12 |
| `client/logic/ws_link.py` | WebSocket, регистрация, `seq`, буфер на разрыв | `architecture/02_communication.md`, `modules.md` § 12 |
| `client/logic/handlers.py` | хендлер по `id` модуля | `architecture/04_contracts.md` § 4 |
| `client/logic/tickers.py` | тикер: событие с периодом | `modules.md` § 8, § 10 |
| `client/logic/actions.py` | действия, которые зовёт GUI | `client_ui.md` § 3 |
| `client/logic/state.py` | состояние: значения, уведомления, `ready` | `client_ui.md` § 1–3 |
| `client/logic/notifications.py` | доска уведомлений, дедупликация | `client_ui.md` § 1–3 |
| `client/capture/base.py` | `Capture` и `Frame` | `architecture/04_contracts.md` § 4 |
| `client/capture/mss_capture.py` | настоящий снимок экрана | `architecture/04_contracts.md` § 4 |
| `client/capture/static.py` | снимки из `static/` по кругу | `architecture/04_contracts.md` § 8 |
| `client/capture/demo.py` | демо-экран без Dota | `architecture/04_contracts.md` § 8 |
| `client/capture/fake.py` | подставной захват для тестов | `modules.md` § 2 |
| `client/gui/web.py` | страница, `/state`, `/frame.png`, `/modules*` | `client_ui.md` § 3 |
| `client/gui/modules_page.py` | данные панели «Модули» | `modules.md` § 12, `client_ui.md` § 3 |
| `client/gui/cards.py` | карточка значения любого модуля (`CARD_SCHEMA`) | `client_ui.md` § 3, `module_system.md` § 3, § 5 |
| `client/gui/qt.py` | PySide6-адаптер поверх той же страницы | `client_ui.md` § 3 |

## Модули и сервисы

Архитектура системы модулей и структура пакетов `modules/<id>/` — `module_system.md`.

| Файл | Где описано |
|---|---|
| `modules/screen/` | `modules.md` § 1, § 2 |
| `modules/clock/` | `modules.md` § 3 |
| `modules/game_time/` | `modules.md` § 8 |
| `modules/player_colors/` | `modules.md` § 4 |
| `modules/minimap/`, `modules/hero_positions/`, `modules/hero_off_lane/` | `modules.md` § 5 |
| `modules/heroes/`, `modules/hero_colors/`, `modules/hero_color_notes/`, `modules/hero_players/` | `modules.md` § 6 |
| `modules/gank_window/`, `modules/gank/`, `modules/rune_timer/` | `modules.md` § 7 |
| `modules/time/` | `modules.md` § 8 |
| `modules/__init__.py` | `architecture/04_contracts.md` § 2, `modules.md` § 1, `module_system.md` |
| `modules/extensions/` (`probe_*`) | `architecture/03_extension.md`, `modules.md` § 10 |
| `modules/extensions/hero_guess/` | `modules.md` § 11, `modules/extensions/hero_guess/README.md` |
| `modules/<id>/service.py` (сервисы модулей: `ocr`, `bar_colors`, заглушки распознавания) | `architecture/04_contracts.md` § 4, `data_nature.md` § 1, `modules.md` § 9, `module_system.md` § 4 |

## Тесты

| Файл | Где описано |
|---|---|
| `tests/test_core.py` | `architecture/04_contracts.md` § 3–5 |
| `tests/test_compat.py` | `architecture/04_contracts.md` § 2, § 3 |
| `tests/test_catalog.py` | `modules.md` § 12 |
| `tests/test_config.py` | `implementation_plan.md` § 4, `modules.md` § 12 |
| `tests/test_client_ui.py` | `client_ui.md` § 1–3 |
| `tests/test_extensions.py` | `architecture/03_extension.md`, `modules.md` § 10 |
| `tests/test_handshake.py` | `modules.md` § 12 |
| `tests/test_hero_guess.py` | `modules.md` § 11 |
| `tests/test_module_options.py` | `modules.md` § 2, § 12 |
| `tests/test_screenshots.py` | `modules.md` § 2–4 |
| `tests/test_system.py` | `architecture/04_contracts.md` § 4, § 7, § 8 |
