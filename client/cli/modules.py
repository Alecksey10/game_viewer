"""`dota modules` — ЖЦ модулей клиента: список, пути, включение, проверка.

Один сервис для CLI и GUI: обе стороны зовут `client.catalog` и `client.config`,
поэтому не могут разойтись. Команды описаны в `requirements/modules.md` § 12.
"""
from __future__ import annotations

import argparse
import json
import platform
import socket
import sys
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from client import catalog, config
from core import Registry, RegistryError, compat

MODULE_HELP = "модули клиента: список, пути, включение и сверка с сервером"


def main(argv: list[str] | None = None) -> int:
    """Разбирает аргументы и возвращает код: 0 ок, 1 расхождения, 2 строгий отказ."""
    args = _parser().parse_args(argv)
    if args.config:
        config.use_config(args.config)
    return int(args.handler(args))


def entry() -> None:
    """Точка входа `dota-modules` и `python -m client.cli.modules`."""
    raise SystemExit(main())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dota-modules", description=MODULE_HELP)
    parser.add_argument("--config", metavar="ПУТЬ", help="файл настроек вместо client.json")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list", help="каталог и состояния модулей")
    listing.add_argument("--json", action="store_true", help="машинный вывод")
    listing.add_argument("--installed", action="store_true", help="только с половиной на клиенте")
    listing.set_defaults(handler=_list)

    info = sub.add_parser("info", help="контракт одного модуля")
    info.add_argument("id")
    info.add_argument("--json", action="store_true")
    info.set_defaults(handler=_info)

    add = sub.add_parser("add", help="добавить путь к модулям")
    add.add_argument("path")
    add.set_defaults(handler=_add)

    remove = sub.add_parser("remove", help="отключить или удалить модуль")
    remove.add_argument("id")
    remove.add_argument("--purge", action="store_true", help="удалить файл внешнего модуля")
    remove.set_defaults(handler=_remove)

    enable = sub.add_parser("enable", help="включить модули")
    enable.add_argument("id", nargs="+")
    enable.set_defaults(handler=_enable)

    disable = sub.add_parser("disable", help="отключить модули")
    disable.add_argument("id", nargs="+")
    disable.set_defaults(handler=_disable)

    pin = sub.add_parser("pin", help="заморозить версию модуля")
    pin.add_argument("id")
    pin.add_argument("version", type=int)
    pin.set_defaults(handler=_pin)

    unpin = sub.add_parser("unpin", help="снять заморозку версии")
    unpin.add_argument("id")
    unpin.set_defaults(handler=_unpin)

    option = sub.add_parser("option", help="локальные настройки модуля (delay, min_interval)")
    option.add_argument("id")
    option.add_argument("key", nargs="?", help="ключ настройки; без него — все настройки")
    option.add_argument("value", nargs="?", help="новое значение; без него — прочитать")
    option.add_argument("--remove", action="store_true", help="вернуть умолчание модуля")
    option.add_argument("--json", action="store_true")
    option.set_defaults(handler=_option)

    verify = sub.add_parser("verify", help="сверить модули с сервером")
    verify.add_argument("--server", metavar="АДРЕС", help="адрес сервера; иначе из настроек")
    verify.add_argument("--strict", action="store_true", help="любое расхождение — код 2")
    verify.add_argument("--json", action="store_true")
    verify.add_argument("--path", action="append", default=[], metavar="ПУТЬ")
    verify.set_defaults(handler=_verify)

    doctor = sub.add_parser("doctor", help="окружение клиента")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(handler=_doctor)

    scaffold = sub.add_parser("scaffold", help="заготовка нового модуля")
    scaffold.add_argument("id")
    scaffold.add_argument("--kind", choices=("client", "requested"), default="requested")
    scaffold.add_argument("--dir", default="modules_local", metavar="КАТАЛОГ")
    scaffold.set_defaults(handler=_scaffold)
    return parser


def _settings() -> dict:
    return config.modules_config()


def _scan(paths: Iterable[str] = ()) -> dict:
    settings = _settings()
    extra = list(paths) if paths else catalog.catalog_paths()
    found = catalog.scan(extra, settings.get("extensions") or None)
    selected, problems = catalog.resolve(
        found["entries"],
        settings.get("enabled") or (),
        settings.get("disabled") or (),
        settings.get("pins") or {},
    )
    return {
        "entries": found["entries"],
        "selected": selected,
        "problems": found["problems"] + problems,
    }


def _list(args: argparse.Namespace) -> int:
    found = _scan()
    selected = found["selected"]
    rows = []
    for entry in sorted(found["entries"], key=lambda item: item.id):
        row = entry.row()
        row["selected"] = entry.id in selected
        row["installed"] = entry.has_half
        rows.append(row)
    rows = [row for row in rows if row["installed"]] if args.installed else rows
    payload = {
        "modules": rows,
        "problems": found["problems"],
        "config": str(config.target_path()),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(_table(rows) if rows else "модулей нет")
    for problem in found["problems"]:
        print(f"! {problem.get('code')}: {problem.get('id') or problem.get('path')}")
    return 0


def _info(args: argparse.Namespace) -> int:
    found = _scan()
    entry = next((item for item in found["entries"] if item.id == args.id), None)
    if entry is None:
        print(f"модуль {args.id!r} не найден")
        return 1
    payload = {**entry.row(), "manifest": entry.contract.manifest(),
               "selected": entry.id in found["selected"]}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"{entry.id}: {entry.kind} версии {entry.version} ({entry.provider})")
    print(f"путь: {entry.path}")
    print(f"форма: {json.dumps(payload['manifest'].get('output'), ensure_ascii=False)}")
    if payload["manifest"].get("input") is not None:
        print(f"вход: {json.dumps(payload['manifest']['input'], ensure_ascii=False)}")
    print(f"зависит: {', '.join(payload['manifest'].get('needs') or ['—'])}")
    if payload["options"]:
        print("настройки: " + ", ".join(
            f"{key}={value}" for key, value in payload["options"].items()
        ))
    print(f"хеш: {entry.hash}")
    return 0


def _add(args: argparse.Namespace) -> int:
    path = Path(args.path).expanduser()
    if not path.exists():
        print(f"путь не найден: {path}")
        return 2
    found = catalog.scan_paths([path])
    if found["problems"]:
        for problem in found["problems"]:
            print(f"! {problem.get('code')}: {problem.get('path') or problem.get('error')}")
        return 2
    settings = _settings()
    paths = list(settings["paths"])
    text = str(path)
    if text not in paths:
        paths.append(text)
    config.save_modules({**settings, "paths": paths})
    ids = ", ".join(entry.id for entry in found["entries"]) or "—"
    print(f"добавлен путь {path}: модули {ids}")
    return 0


def _remove(args: argparse.Namespace) -> int:
    found = _scan()
    entries = [entry for entry in found["entries"] if entry.id == args.id]
    if not entries:
        print(f"модуль {args.id!r} не найден")
        return 1
    settings = _settings()
    if args.purge:
        for entry in entries:
            if entry.provider == "package":
                print(f"{entry.id}: модуль пакета, удалять нельзя (только отключить)")
                return 2
        for entry in entries:
            path = Path(entry.path)
            if path.name == "__init__.py":
                import shutil

                shutil.rmtree(path.parent, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        print(f"удалён {args.id}")
        return 0
    enabled = [item for item in settings["enabled"] if item != args.id]
    disabled = sorted(set(settings["disabled"]) | {args.id})
    config.save_modules({**settings, "enabled": enabled, "disabled": disabled})
    print(f"отключён {args.id} (запись в {config.target_path()})")
    return 0


def _enable(args: argparse.Namespace) -> int:
    settings = _settings()
    enabled = list(settings["enabled"])
    for module_id in args.id:
        if module_id not in enabled:
            enabled.append(module_id)
    disabled = [item for item in settings["disabled"] if item not in args.id]
    config.save_modules({**settings, "enabled": enabled, "disabled": disabled})
    print(f"включены: {', '.join(args.id)}")
    return 0


def _disable(args: argparse.Namespace) -> int:
    settings = _settings()
    disabled = sorted(set(settings["disabled"]) | set(args.id))
    enabled = [item for item in settings["enabled"] if item not in args.id]
    config.save_modules({**settings, "enabled": enabled, "disabled": disabled})
    print(f"отключены: {', '.join(args.id)}")
    return 0


def _pin(args: argparse.Namespace) -> int:
    settings = _settings()
    pins = dict(settings["pins"])
    pins[args.id] = args.version
    config.save_modules({**settings, "pins": pins})
    print(f"{args.id} заморожен на версии {args.version}")
    return 0


def _unpin(args: argparse.Namespace) -> int:
    settings = _settings()
    pins = dict(settings["pins"])
    if pins.pop(args.id, None) is None:
        print(f"{args.id}: заморозки нет")
        return 0
    config.save_modules({**settings, "pins": pins})
    print(f"с {args.id} заморозка снята")
    return 0


def _verify(args: argparse.Namespace) -> int:
    found = _scan(args.path)
    selected = found["selected"]
    local = _local_problems(selected)
    client_manifest = catalog.manifest(selected)
    server: list[dict] = []
    verdicts: list[dict] = []
    url = _url(args.server)
    error = None
    try:
        remote = catalog.verify_remote(client_manifest, url)
        server = remote["server"]
        verdicts = remote["verdicts"]
        if not verdicts and server:
            verdicts = compat.verdicts(client_manifest, server, _ranges(selected))
    except Exception as exc:  # сервер недоступен — локальная сверка всё равно полезна
        error = f"сервер {url}: {exc}"
    code = compat.exit_code(verdicts, strict=args.strict) if verdicts else 0
    if local:
        code = max(code, 2 if args.strict else 1)
    payload = {
        "server": url,
        "modules": client_manifest,
        "verdicts": verdicts,
        "local": local,
        "problems": found["problems"],
        "error": error,
        "code": code,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return code
    if error:
        print(f"! {error}")
    if local:
        for problem in local:
            print(f"! локально: {problem}")
    print(_verdict_table(client_manifest, verdicts))
    for problem in found["problems"]:
        print(f"! каталог: {problem.get('code')} {problem.get('id') or problem.get('path')}")
    summary = compat.summarize(verdicts)
    print(
        f"итог: {summary['ok']} ok, {summary['problems']} расхождений"
        f"{' — код ' + str(code) if code else ''}"
    )
    return code


def _doctor(args: argparse.Namespace) -> int:
    found = _scan()
    checks: list[dict] = []
    checks.append(_check("python", sys.version.split()[0], sys.version_info >= (3, 10)))
    checks.append(_check("платформа", platform.platform(), True))
    for name in ("mss", "ddddocr", "websockets", "fastapi"):
        checks.append(_check(f"пакет {name}", "есть" if _has(name) else "нет", True))
    display = _display_ok()
    checks.append(_check("экран X11", "есть" if display else "нет (Wayland или без DISPLAY)", display))
    url = _url(None)
    reachable = _reachable(url)
    checks.append(_check("сервер", f"{url} — {'отвечает' if reachable else 'не отвечает'}", reachable))
    checks.append(_check("настройки", str(config.target_path()), True))
    checks.append(_check("реестр установленного", str(config.lock_path()), config.lock_path().exists()))
    checks.append(_check("каталог модулей", f"{len(found['selected'])} выбрано", not found["problems"]))
    payload = {"checks": checks, "problems": found["problems"]}
    ok = all(check["ok"] for check in checks)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    for check in checks:
        print(f"{'ok  ' if check['ok'] else 'FAIL'} {check['name']}: {check['value']}")
    for problem in found["problems"]:
        print(f"! {problem.get('code')}: {problem.get('id') or problem.get('path')}")
    return 0 if ok else 1


SCAFFOLD = '''"""{id} — заготовка модуля (`{kind}`).

Контракт и поведение заполняются по месту; подключение — `dota-modules add {dir}`.
Данные модуля — в соседней папке `data/`; стандарт — `requirements/module_system.md`.
"""
from __future__ import annotations

from core import Contract, define, shapes

{before}module = define(
    Contract(
        id="{id}",
        kind="{kind}",
        version=1,
        needs=(),
        output=shapes.object_(value=shapes.any_()),
    ),{parse}
)
{after}'''

SCAFFOLD_PARSED = '''def parse(payload):
    """Ответ клиента → значение модуля; `None` — «неизвестно»."""
    return payload


'''

SCAFFOLD_TICKER = '''
from client.logic.tickers import Ticker

ticker = Ticker("{id}", 1.0)
'''


def _scaffold(args: argparse.Namespace) -> int:
    package = Path(args.dir).expanduser() / args.id
    target = package / "__init__.py"
    if target.exists():
        print(f"файл уже есть: {target}")
        return 2
    requested = args.kind == "requested"
    (package / "data").mkdir(parents=True, exist_ok=True)
    target.write_text(
        SCAFFOLD.format(
            id=args.id,
            kind=args.kind,
            dir=args.dir,
            before=SCAFFOLD_PARSED if requested else "",
            parse="\n    parse=parse," if requested else "",
            after="" if requested else SCAFFOLD_TICKER.format(id=args.id),
        ),
        encoding="utf-8",
    )
    found = catalog.scan_paths([args.dir])
    ids = ", ".join(entry.id for entry in found["entries"])
    print(f"создан {package}/; подключить: dota-modules add {args.dir}")
    if ids:
        print(f"в каталоге уже: {ids}")
    return 0


def _option(args: argparse.Namespace) -> int:
    """Локальные настройки модуля: не контракт, поэтому сервер о них не знает."""
    found = _scan()
    entry = next((item for item in found["entries"] if item.id == args.id), None)
    if entry is None:
        print(f"модуль {args.id!r} не найден")
        return 1
    merged = entry.options
    if args.key is None:
        payload = {
            "id": entry.id,
            "options": merged,
            "local": config.module_options(entry.id),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if not merged:
            print(f"{entry.id}: локальных настроек нет")
            return 0
        for key, value in merged.items():
            local = " (локально)" if key in payload["local"] else ""
            print(f"{key} = {value!r}{local}")
        return 0
    if args.remove:
        if args.value is not None:
            print("нельзя одновременно задать значение и --remove")
            return 2
        removed = config.remove_module_option(entry.id, args.key)
        if not removed:
            print(f"{entry.id}.{args.key}: локальной настройки нет")
            return 1
        print(f"{entry.id}.{args.key}: возвращено умолчание; применится при перезапуске")
        return 0
    if args.value is None:
        if args.key not in merged:
            print(f"{entry.id}.{args.key}: настройки нет")
            return 1
        value = merged[args.key]
        print(json.dumps(value, ensure_ascii=False) if args.json else value)
        return 0
    value = _literal(args.value)
    path = config.set_module_option(entry.id, args.key, value)
    print(f"{entry.id}.{args.key} = {value!r} (запись в {path}; применится при перезапуске)")
    return 0


def _literal(text: str):
    """Значение из CLI: число/булево из JSON, иначе строка."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _local_problems(selected: dict) -> list[str]:
    return catalog.verify_local(selected)


def _ranges(selected: dict) -> dict:
    registry = Registry()
    try:
        for entry in selected.values():
            registry.register(entry.file.module)
        registry.validate()
    except (RegistryError, AttributeError):
        return {}
    return registry.requirement_ranges()


def _url(value: str | None) -> str:
    if value:
        return config.normalize(value)
    return config.resolve()


def _table(rows: list[dict]) -> str:
    head = f"{'модуль':<20} {'вид':<10} {'вер':>3} {'половина':<16} {'поставщик':<10} {'вкл':<4} путь"
    lines = [head, "-" * len(head)]
    for row in rows:
        lines.append(
            f"{row['id']:<20} {row['kind']:<10} {row['version']:>3} "
            f"{','.join(row['halves']) or '—':<16} {row['provider']:<10} "
            f"{'да' if row['selected'] else 'нет':<4} {row['path']}"
        )
    return "\n".join(lines)


def _verdict_table(client_manifest: list[dict], verdicts: list[dict]) -> str:
    if not verdicts:
        return "сервер не вернул вердиктов (старый протокол?)"
    by_id = {item["id"]: item for item in client_manifest}
    head = f"{'модуль':<20} {'клиент':>6} {'сервер':>7}  состояние"
    lines = [head, "-" * len(head)]
    for verdict in verdicts:
        module_id = verdict["id"]
        client_version = verdict.get("client", by_id.get(module_id, {}).get("version", "—"))
        lines.append(
            f"{module_id:<20} {str(client_version):>6} {str(verdict.get('server', '—')):>7}  "
            f"{verdict['status']}"
        )
    return "\n".join(lines)


def _check(name: str, value: Any, ok: bool) -> dict:
    return {"name": name, "value": str(value), "ok": bool(ok)}


def _has(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


if __name__ == "__main__":
    entry()


def _display_ok() -> bool:
    import os

    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _reachable(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or "127.0.0.1"
    port = parts.port or 80
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False
