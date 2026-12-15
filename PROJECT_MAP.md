# Карта проекта

Актуально на 14 декабря 2026. Проверка: `.venv/bin/python -m pytest -q` → **143 passed**.

Проект собирает данные Dota 2 со снимка экрана. Клиент делает кадр. Сервер
превращает кадр в значения через граф модулей. GUI показывает значения и уведомления.
Игра и сервер — разные процессы. Сервер не смотрит на экран.

## 1. Верхний уровень

```text
game_viewer/
├── core/           # ядро без I/O: контракт, реестр, куча, шина, runtime
├── infra/          # транспорт: FastAPI, WebSocket, Redis, engine, link
├── server/         # сборка, сессии, кейсы, правила уведомлений, демо
├── client/         # клиент: захват, каталог модулей, логика, GUI, CLI
├── modules/        # модули: обе половины, сервисы, данные, расширения
├── tests/          # pytest: ядро, транспорт, модули, скриншоты, GUI
├── requirements/   # действующие спецификации (не код)
├── docs/           # каталог модулей и план следующей разработки
├── static/         # снимки для dota-static и подписи героев
├── pyproject.toml  # пакет, зависимости, точки входа, pytest
├── README.md       # краткий вход в проект
├── AGENTS.md       # навигация для человека и планирующей нейросети
├── PROJECT_MAP.md  # этот файл
└── .venv/          # локальное окружение (не в git)
```

`build/`, `*.egg-info/`, `__pycache__/`, `.pytest_cache/` — сгенерированные файлы.
Их не правят и не коммитят.

## 2. Директории

| Директория | Что внутри | Главные файлы |
|---|---|---|
| `core/` | Абстракции без FastAPI, Redis, mss и Qt. Ядро не импортирует код проекта. | `contract.py`, `registry.py`, `module.py`, `heap.py`, `events.py`, `runtime.py`, `ports.py`, `notice.py`, `wire.py`, `compat.py`, `shapes.py` |
| `infra/` | Реализация портов ядра: HTTP, WebSocket, Redis Streams, engine, связь с клиентом. | `api.py`, `engine.py`, `transport.py`, `memory.py`, `redis_transport.py`, `link.py`, `api_main.py`, `engine_main.py` |
| `server/` | Сборка реестра и сервисов, сессии, кейсы, уведомления, демо-сервер. | `build.py`, `sessions.py`, `cases.py`, `notices.py`, `demo.py`, `__main__.py` |
| `client/` | Клиент: захват экрана, каталог половин, логика, состояние, GUI, CLI, конфиг. | `__main__.py`, `config.py`, `logic/`, `capture/`, `catalog/`, `gui/`, `cli/`, `clock_probe.py` |
| `modules/` | Основные 15 модулей. Каждый модуль — пакет `modules/<id>/` с контрактом, обеими половинами и сервисом. | `__init__.py` (список `MODULES`), `screen/`, `clock/`, `player_colors/`, `game_time/` |
| `modules/extensions/` | Тестовые `probe_*` и обучаемая галерея `hero_guess`. Включаются `DOTA_EXTENSIONS=1`. | `__init__.py`, `probe_*.py`, `hero_guess/` |
| `tests/` | 11 файлов pytest: от контрактов до живого OCR и снимков. | `test_core.py`, `test_system.py`, `test_screenshots.py`, `test_hero_guess.py` |
| `requirements/` | Действующие требования: архитектура, модули, данные, GUI, транспорт. | `architecture/01_vision.md`…`04_contracts.md`, `modules.md`, `module_system.md` |
| `docs/` | Каталог модулей и краткий план для следующей разработки. | `MODULES.md`, `PLANNING.md` |
| `static/` | Кадры 1280×720 для `dota-static`, подписи героев `heroes.json`. Сами `.jpg` не в git. | `heroes.json` |

## 3. Файлы по слоям

### `core/` — ядро

| Файл | Назначение |
|---|---|
| `contract.py` | Шапка `Contract`, `manifest()`, хеш версии. |
| `registry.py` | Регистрация, проверка `id`, версий, `needs`, циклов. |
| `module.py` | `Module`, `define`, `Unsatisfied`. |
| `runtime.py` | Жизненный цикл экземпляров, `ctx`, запросы к клиенту. |
| `heap.py` | Последнее значение `{value, at, version}`. |
| `events.py` | События `ready`/`update`/`expire`, очередь модуля. |
| `shapes.py` | Формы `output`/`input` для проверки значений. |
| `compat.py` | Вердикты совместимости половин, протокол 2. |
| `ports.py` | `ClientLink`: что ядру нужно от клиента. |
| `notice.py` | Формат и уровни уведомления. |
| `wire.py` | `jsonable`: значение → JSON для провода. |

### `infra/` — транспорт

| Файл | Назначение |
|---|---|
| `transport.py` | Протокол каналов между api, engine и клиентом. |
| `memory.py` | Та же шина в памяти процесса. |
| `redis_transport.py` | Redis Streams (`commands`, `events`, `tasks`, `responses`), pub/sub `values`. |
| `api.py` | FastAPI, WebSocket `/link`, снимок состояния, `ready`. |
| `engine.py` | Цикл engine: команды, события, ответы, значения. |
| `link.py` | Связь engine → клиент: задача и ожидание по `request_id`. |
| `api_main.py`, `engine_main.py` | Процессы `dota-api`, `dota-engine`. |

### `server/` — сборка и сессии

| Файл | Назначение |
|---|---|
| `build.py` | `build_registry`, `build_services`, расширения. |
| `sessions.py` | Сессии, рабочие множества, `seq`, переподключение. |
| `cases.py` | Кейсы: какие модули включает каждый. |
| `notices.py` | Значение модуля → `Notice`. |
| `demo.py`, `__main__.py` | Демо api+engine в одном процессе, `dota-server`. |

### `client/` — клиент

| Файл | Назначение |
|---|---|
| `__main__.py` | Точки входа: `dota-client`, `dota-demo`, `dota-static`, `dota-probe`, `dota-capture`. |
| `config.py` | Адрес сервера, `client.json`, `modules.lock.json`, `modules.options`. |
| `catalog/__init__.py` | Сканирование модулей, внешние пути, сборка половин. |
| `cli/modules.py` | `dota-modules`: список, пути, включение, сверка, `scaffold`. |
| `logic/core.py` | Тикеры, ответы, `ready`, конверт `Frame`. |
| `logic/ws_link.py` | WebSocket, регистрация, `seq`, буфер на разрыв. |
| `logic/handlers.py` | Хендлер по `id` модуля. |
| `logic/tickers.py` | Тикер: событие с периодом. |
| `logic/actions.py` | Действия GUI: правки цветов, адрес сервера. |
| `logic/state.py` | Значения, уведомления, `ready`. |
| `logic/notifications.py` | Доска уведомлений, дедупликация. |
| `capture/base.py` | `Capture` и `Frame`. |
| `capture/mss_capture.py` | Настоящий снимок экрана. |
| `capture/static.py` | Снимки из `static/` по кругу, подписи героев. |
| `capture/demo.py` | Демо-экран без Dota. |
| `capture/fake.py` | Подставной захват для тестов. |
| `gui/web.py` | Страница, `/state`, `/frame.png`, `/modules*`, `/colors*`. |
| `gui/modules_page.py` | Данные панели «Модули». |
| `gui/cards.py` | Карточка значения по `CARD_SCHEMA`, без знаний о модулях. |
| `gui/qt.py` | PySide6-окно с `QWebEngineView`. |
| `clock_probe.py` | Стенд часов HUD. |

### `modules/` — основные модули

| Пакет | Вид | Что даёт |
|---|---|---|
| `screen/` | `requested` | Полный кадр `{image, width, height}`. |
| `clock/` | `computed` | Время HUD `{clock, minutes, seconds}`. |
| `player_colors/` | `computed` | Цвета слотов `{colors: [{color, x, width}]}`. |
| `time/` | `client` | Время сессии `{now}`. |
| `game_time/` | `computed` | Время игры с поправкой и паузой. |
| `heroes/` | `computed` | Имена героев (сейчас заглушка). |
| `hero_colors/` | `computed` | Герой → цвет. |
| `hero_color_notes/` | `client` | Правки и заказы цветов от GUI. |
| `hero_players/` | `computed` | Герой → игрок (сейчас заглушка). |
| `minimap/` | `requested` | Кадр миникарты. |
| `hero_positions/` | `computed` | Позиции героев (сейчас заглушка). |
| `hero_off_lane/` | `computed` | Кто пропал с миникарты. |
| `gank/` | `computed` | Возможен ганк. |
| `gank_window/` | `computed` | Ганк по времени и героям. |
| `rune_timer/` | `computed` | Скоро руна. |

Подробные контракты, зависимости и статус — `docs/MODULES.md`.

### `modules/extensions/`

| Файл | Назначение |
|---|---|
| `probe_tick.py` … `probe_summary.py` | Цепочка проверки шины, тикера и уведомлений. |
| `hero_guess/` | Галерея артов, модель ближайшего соседа, тренер, сервис. |
| `__init__.py` | Явные `FILES` и `CASES`; включатель `DOTA_EXTENSIONS=1`. |

### `tests/`

| Файл | Что проверяет |
|---|---|
| `test_core.py` | Контракт, реестр, куча, шина, runtime. |
| `test_compat.py` | Вердикты и протокол 2. |
| `test_catalog.py` | Каталог клиента, внешние пути, `scaffold`. |
| `test_config.py` | Адрес сервера и `modules.*`. |
| `test_client_ui.py` | Состояние, карточки, уведомления, маршруты GUI. |
| `test_extensions.py` | Цепочка `probe_*`, кейсы расширений. |
| `test_handshake.py` | Рукопожатие и политика версий. |
| `test_hero_guess.py` | Геометрия, модель, тренер. |
| `test_module_options.py` | Локальные настройки модулей. |
| `test_screenshots.py` | Настоящие снимки: часы, цвета, размеры. |
| `test_system.py` | Живая цепочка клиент ↔ сервер, демо, OCR. |

## 4. Поток данных

```text
экран / static/*.jpg / demo
        │  Frame {width, height, png}
        ▼
client/capture  →  client/logic  →  WebSocket /link
        │                              │
        │                              ▼
        │                        infra/api.py
        │                              │ Redis / memory
        │                              ▼
        │                        infra/engine.py
        │                              │
        │                        core/registry + runtime
        │                              │
        │              ┌───────────────┴───────────────┐
        │              ▼                               ▼
        │        requested-модуль               computed-модуль
        │        (screen, minimap)              (clock, colors, gank)
        │              │                               │
        │              └──────────► heap ◄──────────────┘
        │                              │
        └────────── запрос кадра ◄─────┘
                                       │
                                       ▼
                              client/gui/web.py
                              значения, карточки, уведомления
```

Один кадр `screen` читают все выводы. Модуль не делает свой снимок. Модуль сам
объявляет `needs`; сервер разрешает только нужный кейсу подграф.

## 5. Команды

```bash
# окружение
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

# тесты
.venv/bin/python -m pytest -q

# сервер и клиент на снимках
.venv/bin/dota-server                         # 127.0.0.1:8000
.venv/bin/dota-static                         # GUI 127.0.0.1:8765
.venv/bin/dota-static --server 127.0.0.1:8010 # другой порт сервера

# настоящий экран
.venv/bin/dota-client

# один снимок и OCR часов
.venv/bin/dota-capture

# модули
.venv/bin/dota-modules list
.venv/bin/dota-modules scaffold my_module

# расширения
DOTA_EXTENSIONS=1 .venv/bin/dota-server
DOTA_EXTENSIONS=1 .venv/bin/dota-static
```

Адрес сервера: `--server`, `SERVER_URL`, `client.json`, затем
`ws://127.0.0.1:8000/link`. Сервер: `SERVER_HOST`, `SERVER_PORT`.

## 6. Документация

| Файл | Для кого | Что внутри |
|---|---|---|
| `README.md` | все | Вход, быстрый старт, ссылки. |
| `AGENTS.md` | человек и планирующая нейросеть | Порядок чтения, правила, куда вносить правки, команды. |
| `PROJECT_MAP.md` | все | Этот файл: структура и назначение файлов. |
| `docs/MODULES.md` | разработчик модулей | Контракты, зависимости, кейсы, сервисы, статус. |
| `docs/PLANNING.md` | планирующая нейросеть | Что работает, что нет, ограничения, кандидаты работ. |
| `requirements/` | автор требований | Архитектура, модульная система, данные, GUI. |
| `modules/extensions/hero_guess/README.md` | разработчик распознавания | Галерея, модель, обучение, метрики. |

`requirements/docs.md`, `requirements/server_data_collection.md` и
`requirements/dota_plans.drawio` удалены: карта переехала сюда, черновик концепции
заменён `docs/MODULES.md`, схема больше не поддерживается.
