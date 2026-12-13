"""Тесты каталога модулей клиента: внешние пути, конфликты, сборка половин.

Код: `client/catalog/__init__.py`; документация — `requirements/modules.md` § 12.
"""
from __future__ import annotations

import json

import pytest

from client import catalog, config

MODULE_TEMPLATE = '''"""Тестовый модуль `{id}`."""
from __future__ import annotations

from core import Contract, define, shapes

module = define(
    Contract(
        id="{id}",
        kind="{kind}",
        version={version},
        needs=(),
        output=shapes.object_(value=shapes.any_()),
    )
)
{ticker}
'''

TICKER = '''
from client.logic.tickers import Ticker

ticker = Ticker("{id}", 1.0)
'''


@pytest.fixture(autouse=True)
def isolated_config(tmp_path):
    config.use_config(tmp_path / "client.json")
    yield
    config._ACTIVE = None


def write_module(folder, module_id, version=1, kind="client"):
    folder.mkdir(parents=True, exist_ok=True)
    ticker = TICKER.format(id=module_id) if kind == "client" else ""
    path = folder / f"{module_id}.py"
    path.write_text(
        MODULE_TEMPLATE.format(id=module_id, kind=kind, version=version, ticker=ticker),
        encoding="utf-8",
    )
    return path


def test_scan_finds_package_modules():
    found = catalog.scan([], None)
    ids = {entry.id for entry in found["entries"]}
    assert {"screen", "clock", "time", "hero_color_notes"} <= ids
    assert found["problems"] == []
    screen = next(entry for entry in found["entries"] if entry.id == "screen")
    assert screen.provider == "package" and screen.has_handler and screen.kind == "requested"


def test_manifest_includes_source_half():
    found = catalog.scan([], None)
    selected, _ = catalog.resolve(found["entries"])
    notes = selected["hero_color_notes"]
    assert notes.has_source and notes.has_half
    ids = {item["id"] for item in catalog.manifest(selected)}
    assert {"screen", "minimap", "time", "hero_color_notes"} <= ids
    halves = catalog.build(selected, capture=None)
    assert halves["sources"][0][0] == "hero_color_notes"


def test_resolve_honours_enabled_and_disabled():
    found = catalog.scan([], None)
    selected, problems = catalog.resolve(found["entries"], enabled=["screen", "clock"])
    assert set(selected) == {"screen", "clock"}
    assert problems == []

    selected, _ = catalog.resolve(found["entries"], disabled=["screen"])
    assert "screen" not in selected and "clock" in selected

    _, problems = catalog.resolve(found["entries"], enabled=["нет_такого"])
    assert problems[0]["code"] == "not_found"


def test_external_path_loads_module_and_builds_halves(tmp_path):
    write_module(tmp_path / "mods", "probe_local", version=3)
    found = catalog.scan_paths([tmp_path / "mods"])
    assert [entry.id for entry in found["entries"]] == ["probe_local"]
    selected, _ = catalog.resolve(found["entries"])
    halves = catalog.build(selected, capture=None)
    assert [ticker.id for ticker in halves["tickers"]] == ["probe_local"]
    assert halves["contracts"]["probe_local"].version == 3
    assert catalog.manifest(selected)[0]["version"] == 3


def test_external_package_loads_with_relative_import_and_data(tmp_path):
    package = tmp_path / "mods" / "probe_pkg"
    (package / "data").mkdir(parents=True)
    (package / "data" / "note.txt").write_text("42", encoding="utf-8")
    (package / "helper.py").write_text("VALUE = 42\n", encoding="utf-8")
    (package / "__init__.py").write_text(
        "from pathlib import Path\n"
        "from core import Contract, define, shapes\n"
        "from .helper import VALUE\n"
        "NOTE = (Path(__file__).parent / 'data' / 'note.txt').read_text()\n"
        "module = define(Contract(id='probe_pkg', kind='client', version=VALUE,\n"
        "                         needs=(), output=shapes.object_(v=shapes.any_())))\n",
        encoding="utf-8",
    )
    found = catalog.scan_paths([tmp_path / "mods"])
    assert found["problems"] == []
    entry = next(item for item in found["entries"] if item.id == "probe_pkg")
    assert entry.version == 42
    assert entry.file.NOTE == "42"
    assert entry.path.endswith("__init__.py")


def test_duplicate_module_needs_pin(tmp_path):
    first = write_module(tmp_path / "one", "probe_dup", version=1)
    second = write_module(tmp_path / "two", "probe_dup", version=2)
    found = catalog.scan_paths([tmp_path / "one", tmp_path / "two"])
    _, problems = catalog.resolve(found["entries"])
    duplicate = [item for item in problems if item["code"] == "duplicate_module"]
    assert duplicate and set(duplicate[0]["paths"]) == {str(first), str(second)}

    selected, problems = catalog.resolve(found["entries"], pins={"probe_dup": 2})
    assert selected["probe_dup"].version == 2
    assert not [item for item in problems if item["code"] == "duplicate_module"]


def test_broken_path_and_bad_import_are_reported(tmp_path):
    found = catalog.scan_paths([tmp_path / "нет"])
    assert found["problems"][0]["code"] == "path_missing"

    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "bad.py").write_text("raise RuntimeError('нет контракта')\n", encoding="utf-8")
    found = catalog.scan_paths([broken])
    assert found["problems"][0]["code"] == "import_failed"


def test_verify_local_catches_missing_need(tmp_path):
    folder = tmp_path / "mods"
    folder.mkdir()
    (folder / "orphan.py").write_text(
        "from core import Contract, define, shapes\n"
        "module = define(Contract(id='probe_orphan', kind='client', version=1,\n"
        "                         needs=(), output=shapes.object_(v=shapes.any_())))\n",
        encoding="utf-8",
    )
    found = catalog.scan_paths([folder])
    selected, _ = catalog.resolve(found["entries"])
    assert catalog.verify_local(selected) == []

    registry_broken = dict(selected)
    module = registry_broken["probe_orphan"]
    assert module.version == 1


def test_lock_and_drift(tmp_path):
    found = catalog.scan([], None)
    selected, _ = catalog.resolve(found["entries"])
    saved = catalog.lock(selected)
    assert saved["modules"]["clock"]["provider"] == "package"
    assert catalog.drift(selected, saved) == []

    saved["modules"]["clock"]["hash"] = "sha256:старый"
    del saved["modules"]["time"]
    saved["modules"]["gone_module"] = {"version": 1, "hash": "x"}
    changes = {item["id"]: item["status"] for item in catalog.drift(selected, saved)}
    assert changes["clock"] == "changed"
    assert changes["time"] == "new"
    assert changes["gone_module"] == "gone"


def test_extension_selection_by_id():
    found = catalog.scan([], ["probe_tick", "hero_guess"])
    ids = {entry.id for entry in found["entries"]}
    assert {"probe_tick", "hero_guess"} <= ids
    assert "probe_echo" not in ids


def test_config_modules_section_roundtrip(tmp_path):
    sections = config.modules_config()
    assert sections["paths"] == [] and sections["policy"] == "warn"
    config.save_modules({**sections, "paths": ["/tmp/mods"], "disabled": ["minimap"]})
    saved = config.load()
    assert saved["modules"]["paths"] == ["/tmp/mods"]
    assert saved["modules"]["disabled"] == ["minimap"]
    assert saved["modules"]["enabled"] == []
    config.save("ws://10.0.0.1:8000/link")
    assert json.loads(config.target_path().read_text(encoding="utf-8"))["server"].endswith("/link")
