"""Галерея героев: официальные арты 256x144 и имена, кэш в `data/gallery/`.

Арт `heroes/{slug}.png` — тот же, что HUD показывает в верхней панели, поэтому
сравнение не требует разметки пикселей: имя берётся из имени файла. Список
героев — OpenDota, картинки — CDN Valve. Скачивание — только в обучении
(`train.py --fetch`), модуль читает уже готовую модель.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

LIST_URL = "https://api.opendota.com/api/heroes"
ART_URL = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/{slug}.png"
ART_SIZE = (256, 144)


HEADERS = {"User-Agent": "dota-gamedata-hero-guess/1.0"}


def _get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def ensure(directory: Path | str, fetch: bool = True, timeout: float = 20.0) -> dict[str, str]:
    """Готовит кэш и отдаёт «slug → имя героя»; без `fetch` только читает."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    catalog = directory / "heroes.json"
    if catalog.exists():
        heroes = json.loads(catalog.read_text("utf-8"))
    elif fetch:
        heroes = json.loads(_get(LIST_URL, timeout))
        catalog.write_text(json.dumps(heroes, ensure_ascii=False, indent=1), "utf-8")
    else:
        raise FileNotFoundError(
            f"нет галереи {catalog}: запустите обучение с --fetch"
        )
    names = {
        hero["name"].replace("npc_dota_hero_", ""): hero["localized_name"]
        for hero in heroes
    }
    failed: list[str] = []
    for slug in names:
        path = directory / f"{slug}.png"
        if path.exists() and path.stat().st_size > 1024:
            continue
        if not fetch:
            failed.append(slug)
            continue
        try:
            path.write_bytes(_get(ART_URL.format(slug=slug), timeout))
        except OSError as error:
            failed.append(f"{slug}: {error}")
    if failed:
        raise RuntimeError(
            f"галерея неполная ({len(failed)}): " + ", ".join(failed[:5])
        )
    return names
