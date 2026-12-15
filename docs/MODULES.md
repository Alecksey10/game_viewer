# Модули: каталог и контракты

Источник правды — код `modules/<id>/__init__.py`. Этот файл объясняет, как модули
связаны, что публикуют и что из этого уже работает по-настоящему.

Общие правила: `requirements/modules.md` § 1. Структура пакета:
`requirements/module_system.md`. Контракт и регистрация:
`requirements/architecture/04_contracts.md`.

## 1. Как устроен модуль

```text
modules/<id>/
├── __init__.py   # Contract, run/parse, Handler/ticker/SOURCE, services, notices, CARD_SCHEMA
├── service.py    # необязательный сервис: OCR, цвета, распознавание
├── <domain>.py   # геометрия, модель, парсеры
├── data/         # модели, палитры, разметка (крупные файлы не в git)
└── README.md     # необязательная инструкция
```

| Поле контракта | Смысл |
|---|---|
| `id` | Имя модуля. Совпадает с именем директории. |
| `kind` | `client` — факт от клиента; `requested` — сервер просит кадр; `computed` — вывод из входов. |
| `version` | Версия формы. Меняется вместе с `output`/`input`. |
| `needs` | Модули-провайдеры и диапазон версий. Других зависимостей нет. |
| `output` | Форма значения. |
| `input` | Форма значения на проводе для `client` и ответа `requested`. |
| `ttl` | Срок жизни значения или `"session"`. |
| `latency` | Класс задержки: `fast`, `network`, `compute`. |
| `params` | Параметры запроса у `requested` (регион). |
| `uses` | Сервисы процесса, не модули. |

Пакет может объявить:

- `services` — `{имя: экземпляр | фабрика}`;
- `notices` — `{id: значение → Notice | None}`;
- `CARD_SCHEMA` — заголовок и поля карточки GUI;
- `Handler` — клиентский ответ на запрос;
- `ticker` — периодическое событие;
- `SOURCE` — однократное событие при подключении.

## 2. Основные модули

| Модуль | Вид | Вер. | TTL | `needs` | `uses` |
|---|---|---:|---:|---|---|
| `screen` | requested | 1 | 1 с | — | — |
| `clock` | computed | 3 | 5 с | `screen 1..1` | `ocr` |
| `player_colors` | computed | 1 | 30 с | `screen 1..1` | `bar_colors` |
| `time` | client | 1 | 2 с | — | — |
| `game_time` | computed | 1 | 2 с | `clock 3..`, `time 1..1` | — |
| `heroes` | computed | 1 | 30 с | `screen 1..1` | `hero_recognition` |
| `hero_color_notes` | client | 1 | session | — | — |
| `hero_colors` | computed | 1 | session | `heroes`, `screen`, `hero_color_notes` | `color_recognition` |
| `hero_players` | computed | 1 | session | `screen 1..1` | `player_recognition` |
| `minimap` | requested | 1 | 1 с | — | — |
| `hero_positions` | computed | 1 | 5 с | `minimap`, `hero_colors` | `position_recognition` |
| `hero_off_lane` | computed | 1 | 10 с | `hero_positions 1..1` | — |
| `gank` | computed | 2 | 5 с | `hero_off_lane`, `game_time` | — |
| `gank_window` | computed | 2 | 70 с | `game_time`, `heroes` | — |
| `rune_timer` | computed | 2 | 2 с | `game_time 1..1` | — |

Все диапазоны версий в таблице сокращены до `1..1`; точное значение — в контракте.

## 3. `screen` — кадр

- `requested`, TTL 1 с. Выход `{image: bytes, width: int, height: int}`.
- Сервер просит кадр по TTL. Один кадр читают все выводы.
- `Handler.run(params)` отдаёт `Frame`; `parse` разбирает конверт
  `{data, width, height}`.
- Локальные настройки клиента: `delay`, `min_interval`. Они не входят в контракт.
- `region` в `params` не задан для полного кадра. `minimap` задаёт свой регион сам.

## 4. `clock` — время HUD

- `computed`, версия 3, `needs: screen 1..1`, `uses: ocr`, TTL 5 с.
- Выход `{clock: "MM:SS", minutes: int, seconds: int}`.
- Допустимо 0–999 минут и 0–59 секунд. Иначе — «не прочитано».
- Модуль сам находит часы на кадре, без фиксированной области:
  1. берёт верхнюю полосу по центру (45–55% ширины, 8% высоты);
  2. ищет группу белых связных пятен;
  3. считает знаки по вертикальным полосам во всю высоту, двоеточие не считает;
  4. делает срез и читает его со сдвигами −2…+2;
  5. принимает значение, которое повторилось, и в котором цифр не больше, чем полос;
  6. если срез не дал результата, повторяет с бинаризацией при пороге 150.
- `region_for` остался для `dota-capture` и стендов. Рабочий `run` его не использует.
- Часы — источник времени игры. `game_time` поправляет по ним тикер клиента.

## 5. `player_colors` — цвета слотов

- `computed`, `needs: screen 1..1`, `uses: bar_colors`, TTL 30 с.
- Выход `{colors: [{color, x, width}]}`. Порядок: сначала Radiant, затем Dire.
- Модуль сам находит полоски:
  1. сканирует верхние 10% кадра;
  2. берёт первые три строки с цветными отрезками;
  3. оставляет строку с наибольшим числом цветов;
  4. ширина поиска — 25–75% кадра, высота полосы — 0.6% высоты.
- Цвет приводится к палитре 10 цветов Dota ближайшим RGB. Далёкий цвет — не слот.
- Пустой список — «не распознано», модуль просит новый кадр.
- Имя героя не извлекается. `x` оставляет место портрета для будущей привязки.

## 6. `time` и `game_time`

`time` — `client`, TTL 2 с, выход `{now}`. Тикер клиента раз в секунду. Это время
сессии, а не игры.

`game_time` — `computed`, `needs: clock 3.., time 1..1`, выход
`{now, clock, paused}`:

- каждое новое чтение часов привязывает время к HUD;
- между чтениями тикер добавляет не больше `MAX_FILL = 2` с;
- если часы не меняются дольше `PAUSE_AFTER = 2` с, `paused = true`, время стоит;
- новое значение часов снимает паузу;
- публикация — только при изменении на `PUBLISH_STEP = 0.1` с.

## 7. Герои и цвета

`heroes` — `computed`, `needs: screen`, `uses: hero_recognition`, TTL 30 с.
Выход `{heroes: [str], confidence: float}`. Уверенность ниже 0.5 или пустой список —
просит новый кадр. Сейчас сервис читает метку `heroes:` из PNG. Настоящей модели в
основном модуле нет.

`hero_color_notes` — `client`, выход `{rev, overrides, refresh}`. Клиент присылает
правки «герой → цвет» и заказы на переизвлечение (`"*"` — все). `rev` растёт.

`hero_colors` — `computed`, `needs: heroes, screen, hero_color_notes`,
`uses: color_recognition`, TTL `session`:

- цвет героя определяется один раз;
- `overrides` сильнее кадра и применяется сразу;
- `refresh` убирает цвет и ждёт новый кадр, старый кадр повторно не читается;
- выход `{colors: {герой: цвет}}` только для определённых героев.

`hero_players` — `computed`, `needs: screen`, `uses: player_recognition`,
TTL `session`. Выход `{players: {герой: игрок}}`. Сейчас заглушка.

## 8. Миникарта и позиции

`minimap` — `requested`, TTL 1 с, выход `{image, width, height}`. Регион:
левый верхний квадрат, `min(320, max(160, height // 5))`, не больше `width // 4`.

`hero_positions` — `computed`, `needs: minimap, hero_colors`,
`uses: position_recognition`, TTL 5 с. Переворачивает «герой → цвет» и отдаёт
`{positions: [{hero, x, y}]}` в пикселях миникарты. Сейчас заглушка читает метку
`positions:`.

`hero_off_lane` — `computed`, `needs: hero_positions`, TTL 10 с. Помнит, когда герой
последний раз был на миникарте. Пропавшие дольше `OFF_LANE_SECONDS = 4` с попадают
в `{heroes, window}`. Герой, которого ещё не видели, не считается пропавшим.

## 9. Выводы

`gank` — `needs: hero_off_lane, game_time`, выход `{open, heroes, minute}`.
`open` — кто-то пропал с линии. `minute = floor(now / 60) + 1`. Уведомление
`alert` отправляет сервер по правилу `notices`.

`gank_window` — `needs: game_time, heroes`, выход `{open, minute}`. Публикуется
только при изменении пары «есть герои, минута». Уведомление `warning`.

`rune_timer` — `needs: game_time`, выход `{open, seconds_left, next_minute}`.
Руны раз в `RUNES_EVERY = 120` с. `open` за `NOTICE_SECONDS = 20` с до руны.
Уведомление `info`.

## 10. Кейсы

Кейс — набор модулей. Сервер сам добавляет зависимости через `needs`.

| Кейс | Модули |
|---|---|
| `capture` | `screen`, `clock`, `game_time` |
| `screenshot` | `screen`, `clock`, `game_time`, `player_colors` |
| `clock` | `clock`, `game_time` |
| `screen` | `screen` |
| `minimap` | `minimap` |
| `positions` | `minimap`, `hero_positions` (+ `hero_colors` по `needs`) |
| `colors` | `hero_colors` (+ `heroes`, `screen`, `hero_color_notes`) |
| `session` | `hero_players` |
| `gank_window` | `gank_window` (+ `game_time`, `heroes`) |
| `gank` | `hero_colors`, `minimap`, `hero_positions`, `hero_off_lane`, `gank` |
| `rune` | `rune_timer` |

Клиент по умолчанию включает `screenshot`, `gank`, `capture`, `rune`, `session`.
`dota-static` включает все кейсы, чтобы проверить цепочку.

## 11. Расширения

| Модуль | Вид | Вер. | TTL | `needs` | `uses` |
|---|---|---:|---:|---|---|
| `hero_guess` | computed | 1 | 30 с | `screen 1..1` | `hero_guess`, `bar_colors` |
| `probe_tick` | client | 1 | 3 с | — | — |
| `probe_echo` | computed | 1 | 5 с | `probe_tick` | — |
| `probe_chain` | computed | 1 | 10 с | `probe_echo` | — |
| `probe_health` | computed | 1 | 15 с | `probe_chain`, `time` | — |
| `probe_summary` | computed | 1 | 15 с | `probe_health` | — |

Кейсы расширений: `probe` (вся цепочка) и `heroes` (`screen`, `hero_guess`).
Включатель — `DOTA_EXTENSIONS=1` на сервере и клиенте.

`hero_guess` читает 10 портретов верхней панели, сравнивает с галереей артов и
отдаёт имя, слот 1–10, сторону и цвет. Нужна модель `data/model.npz`; без неё
модуль молчит и печатает команду обучения. Инструкция —
`modules/extensions/hero_guess/README.md`.

## 12. Сервисы

| Сервис | Где | Что делает | Настоящее? |
|---|---|---|---|
| `ocr` | `modules/clock/service.py` | `read_hud_clock`, `read_clock`; ddddocr, сдвиги, порог | да |
| `bar_colors` | `modules/player_colors/service.py` | полоски → `[{color, x, width}]` | да |
| `hero_recognition` | `modules/heroes/service.py` | метка `heroes:` из PNG | заглушка |
| `color_recognition` | `modules/hero_colors/service.py` | метка `colors:` из PNG | заглушка |
| `player_recognition` | `modules/hero_players/service.py` | метка `players:` из PNG | заглушка |
| `position_recognition` | `modules/hero_positions/service.py` | метка `positions:` из PNG | заглушка |
| `hero_guess` | `modules/extensions/hero_guess/service.py` | портреты → имена по галерее | расширение |

Сервис не модуль: ничего не публикует, не имеет версии и контракта. Модуль
получает его через `ctx.service(name)`.

## 13. Что работает по-настоящему

| Возможность | Статус |
|---|---|
| Снимок экрана `mss` | да, проверен разовым `dota-capture` |
| Снимки `static/` по кругу | да, живой прогон |
| Время HUD, авто-поиск | да, 4 кадра, 3 размера, поля 16:10 |
| Цвета слотов верхней панели | да, 10/10 на трёх кадрах |
| Время игры с поправкой и паузой | да, на `dota-static` |
| Уведомления ганка и руны | да, правила и GUI |
| Имена героев | нет, метка демо-кадра |
| Цвета по именам героев | нет, метка демо-кадра |
| Игроки | нет, метка демо-кадра |
| Позиции на миникарте | нет, метка демо-кадра |
| `hero_guess` | код есть, нужна модель и проверка на реальном HUD |
| Реальный кадр 1920×1080 | не проверялся, только масштаб `static/` |

## 14. Тесты по модулям

| Файл | Покрывает |
|---|---|
| `test_screenshots.py` | часы без подсказки, цвета, размеры, поля |
| `test_system.py` | живая цепочка, демо, OCR `23:59`, уведомления |
| `test_hero_guess.py` | геометрия, модель, тренер |
| `test_extensions.py` | `probe_*`, кейсы расширений |
| `test_core.py` | реестр, куча, шина, runtime |
| `test_compat.py`, `test_handshake.py` | версии, хеши, политика |
| `test_catalog.py`, `test_config.py`, `test_module_options.py` | каталог, настройки |
| `test_client_ui.py` | состояние, карточки, маршруты GUI |

Добавляя модуль, добавьте тест на подставных событиях. Для распознавания — тест на
реальном снимке, иначе изменение не проверено.
