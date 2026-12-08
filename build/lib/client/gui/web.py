"""Web-адаптер GUI: страница, WebSocket состояния и последний снимок.

Отображение по одному стандарту: карточки значений и уведомления с уровнями.
`requirements/client_ui.md` § 3.
"""
from __future__ import annotations

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from client import config
from client.logic.actions import ClientActions
from client.logic.state import ClientState
from services import BAR_PALETTE

from .cards import build_cards

PAGE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Dota data</title>
<style>
  :root { color-scheme: dark; --bg:#0f1115; --panel:#171a21; --line:#262b36; --text:#e8e8ec;
          --muted:#8b93a7; --info:#3d7bd6; --success:#2e8b57; --warning:#c98a1b; --alert:#c0392b; }
  * { box-sizing: border-box; }
  body { font-family: system-ui, sans-serif; margin: 0; padding: 20px; background: var(--bg); color: var(--text); }
  header { display: flex; gap: 12px; align-items: center; margin-bottom: 16px; }
  .status { padding: 4px 10px; border-radius: 999px; background: #333; font-size: 13px; }
  .status.online { background: var(--success); }
  button { padding: 8px 14px; border-radius: 8px; border: 0; cursor: pointer; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
  .card h3 { margin: 0 0 8px; font-size: 13px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  .row { display: flex; justify-content: space-between; gap: 12px; padding: 3px 0; font-size: 14px; }
  .row span:first-child { color: var(--muted); }
  .row span:last-child { text-align: right; }
  .wide { grid-column: 1 / -1; }
  .colors { display: flex; flex-direction: column; gap: 8px; }
  .color-row { display: flex; align-items: center; gap: 8px; font-size: 14px; }
  .color-row .hero { min-width: 160px; color: var(--muted); }
  .color-row select { padding: 6px 8px; border-radius: 6px; background: #12151b; color: var(--text); border: 1px solid var(--line); }
  .hint { color: var(--muted); font-size: 13px; }
  .server { display: flex; gap: 8px; align-items: center; color: var(--muted); font-size: 13px; margin-left: auto; }
  .server input { padding: 6px 8px; border-radius: 6px; background: #12151b; color: var(--text); border: 1px solid var(--line); width: 260px; }
  #frame { max-width: 100%; border-radius: 10px; border: 1px solid var(--line); min-height: 60px; }
  ul.notices { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; max-height: 360px; overflow: auto; }
  li.notice { border-left: 4px solid var(--info); background: var(--panel); padding: 8px 12px; border-radius: 8px; }
  li.notice .meta { display: flex; gap: 10px; font-size: 12px; color: var(--muted); margin-bottom: 2px; }
  li.notice.success { border-color: var(--success); }
  li.notice.warning { border-color: var(--warning); }
  li.notice.alert { border-color: var(--alert); }
  details { margin-top: 16px; color: var(--muted); }
  pre { background: #12151b; color: var(--text); padding: 12px; border-radius: 8px; overflow: auto; white-space: pre-wrap; max-height: 320px; }
</style>
</head>
<body>
<header>
  <span id="status" class="status">offline</span>
  <button id="capture">Снимок экрана</button>
  <label class="server">Сервер
    <input id="server" spellcheck="false" placeholder="ws://127.0.0.1:8000/link">
    <button id="connect">Подключиться</button>
  </label>
</header>
<main class="grid">
  <section class="wide card"><h3>Снимок экрана</h3><img id="frame" alt="снимок экрана"></section>
  <section class="wide"><div class="grid" id="cards"></div></section>
  <section class="wide card">
    <h3>Цвета героев: правка</h3>
    <div class="colors" id="colorsPanel"></div>
  </section>
  <section class="wide card"><h3>Уведомления</h3><ul class="notices" id="notices"></ul></section>
  <section class="wide"><details><summary>Данные (JSON)</summary><pre id="values">{}</pre></details></section>
</main>
<script>
const statusEl = document.getElementById("status");
const cardsEl = document.getElementById("cards");
const noticesEl = document.getElementById("notices");
const valuesEl = document.getElementById("values");
const frameEl = document.getElementById("frame");
const colorsPanelEl = document.getElementById("colorsPanel");
const serverEl = document.getElementById("server");
let colorsShown = null;

function fieldEl(field) {
  const row = document.createElement("div");
  row.className = "row";
  const label = document.createElement("span");
  label.textContent = field.label;
  const value = document.createElement("span");
  value.textContent = field.value;
  row.append(label, value);
  return row;
}

function cardEl(card) {
  const el = document.createElement("article");
  el.className = "card";
  const title = document.createElement("h3");
  title.textContent = card.title;
  el.appendChild(title);
  for (const field of card.fields || []) el.appendChild(fieldEl(field));
  return el;
}

function noticeEl(notice) {
  const el = document.createElement("li");
  el.className = "notice " + notice.level;
  const meta = document.createElement("div");
  meta.className = "meta";
  const source = document.createElement("span");
  source.textContent = notice.source;
  const time = document.createElement("span");
  time.textContent = notice.at ? new Date(notice.at * 1000).toLocaleTimeString() : "";
  meta.append(source, time);
  const text = document.createElement("div");
  text.textContent = notice.text;
  el.append(meta, text);
  return el;
}

function colorRow(hero, current, palette) {
  const row = document.createElement("div");
  row.className = "color-row";
  const name = document.createElement("span");
  name.className = "hero";
  name.textContent = hero;
  const select = document.createElement("select");
  for (const color of palette) {
    const option = document.createElement("option");
    option.value = color;
    option.textContent = color;
    if (color === current) option.selected = true;
    select.appendChild(option);
  }
  select.onchange = () => post("/colors/override", {hero: hero, color: select.value});
  const again = document.createElement("button");
  again.textContent = "↻";
  again.title = "Переизвлечь цвет";
  again.onclick = () => post("/colors/refresh", {hero: hero});
  row.append(name, select, again);
  return row;
}

function renderColors(view) {
  const colors = ((view.values || {}).hero_colors || {}).colors || {};
  const palette = view.palette || [];
  const shown = JSON.stringify([colors, palette]);
  if (shown === colorsShown) return;
  colorsShown = shown;
  const nodes = Object.keys(colors).map((hero) => colorRow(hero, colors[hero], palette));
  if (!nodes.length) {
    const hint = document.createElement("div");
    hint.className = "hint";
    hint.textContent = "Цвета ещё не определены.";
    nodes.push(hint);
  }
  const all = document.createElement("button");
  all.textContent = "Переизвлечь все";
  all.onclick = () => post("/colors/refresh", {});
  nodes.push(all);
  colorsPanelEl.replaceChildren(...nodes);
}

async function post(path, body) {
  await fetch(path, {
    method: "POST",
    headers: {"content-type": "application/json"},
    body: JSON.stringify(body),
  });
}

function render(view) {
  statusEl.textContent = view.status;
  statusEl.classList.toggle("online", view.status === "online");
  if (view.server && document.activeElement !== serverEl) serverEl.value = view.server;
  renderColors(view);
  cardsEl.replaceChildren(...(view.cards || []).map(cardEl));
  noticesEl.replaceChildren(...(view.notifications || []).slice().reverse().map(noticeEl));
  valuesEl.textContent = JSON.stringify(view.values, null, 2);
}

const ws = new WebSocket(`ws://${location.host}/state`);
ws.onmessage = (event) => render(JSON.parse(event.data));
ws.onclose = () => setTimeout(() => location.reload(), 2000);

document.getElementById("capture").onclick = () => fetch("/capture", {method: "POST"});

document.getElementById("connect").onclick = async () => {
  const response = await fetch("/server", {
    method: "POST",
    headers: {"content-type": "application/json"},
    body: JSON.stringify({url: serverEl.value}),
  });
  const data = await response.json();
  if (!data.ok) alert(data.error);
  else serverEl.value = data.server;
};

setInterval(() => { frameEl.src = `/frame.png?t=${Date.now()}`; }, 1000);
</script>
</body>
</html>
"""


def create_view(snapshot: dict, server: str | None = None) -> dict:
    """Снимок состояния плюс карточки, палитра и адрес сервера: JavaScript только рисует."""
    return {
        **snapshot,
        "cards": build_cards(snapshot.get("values") or {}),
        "palette": list(BAR_PALETTE),
        "server": server,
    }


class ColorEdit(BaseModel):
    hero: str
    color: str


class ColorRefresh(BaseModel):
    hero: str | None = None


class ServerSetting(BaseModel):
    url: str


def create_gui_app(state: ClientState, actions: ClientActions, link=None) -> FastAPI:
    app = FastAPI(title="Dota data GUI")
    server = {"url": getattr(link, "url", None)}

    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        return PAGE

    @app.post("/capture")
    async def capture() -> dict:
        await actions.capture()
        return {"ok": True}

    @app.post("/colors/override")
    async def override_color(body: ColorEdit) -> dict:
        await actions.override_color(body.hero, body.color)
        return {"ok": True}

    @app.post("/colors/refresh")
    async def refresh_colors(body: ColorRefresh | None = None) -> dict:
        await actions.refresh_colors(body.hero if body else None)
        return {"ok": True}

    @app.post("/server")
    async def set_server(body: ServerSetting) -> dict:
        """Сменить адрес сервера: линк переподключится, адрес запомнится в настройках."""
        try:
            url = config.normalize(body.url)
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        server["url"] = url
        if link is not None:
            await link.set_url(url)
        try:
            path = config.save(url)
            state.notify("info", "client", f"сервер: {url} (запомнен в {path})")
        except OSError as error:
            state.notify("warning", "client", f"сервер: {url}, не удалось запомнить: {error}")
        return {"ok": True, "server": url}

    @app.get("/frame.png")
    async def frame() -> Response:
        if state.image is None:
            return Response(status_code=404)
        return Response(content=state.image, media_type="image/png")

    @app.websocket("/state")
    async def state_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        queue = state.subscribe()
        try:
            await websocket.send_json(create_view(state.snapshot(), server["url"]))
            while True:
                await websocket.send_json(create_view(await queue.get(), server["url"]))
        except WebSocketDisconnect:
            pass
        finally:
            state.unsubscribe(queue)

    return app
