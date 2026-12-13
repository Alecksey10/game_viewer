"""Живой стенд часов HUD: снимок в окне без рамки, чтение — как у модуля `clock`.

Окно показывает снимок 1:1 и двигается мышью; регион и OCR те же, что в бою
(`modules.clock.region_for` + `modules.clock.service.OcrService.read_hud_clock`), поэтому в
строке состояния видно, читаются ли часы при текущем положении. Запуск:
`.venv/bin/python -m client.clock_probe static/снимок.jpg`. Документация:
`requirements/modules.md` § 3, `requirements/client_ui.md` § 3.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from client.capture.mss_capture import MssCapture
from modules.clock import region_for
from modules.clock.service import OcrService

POLL = 0.7
BAR = 40
GREEN = (76, 175, 110)
RED = (214, 69, 65)
MUTED = (139, 147, 167)
FONT_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
)

# --- X11 через ctypes: окно без рамки и без оконного менеджера ---------------

CW_BACK_PIXEL = 1 << 1
CW_OVERRIDE_REDIRECT = 1 << 9
CW_EVENT_MASK = 1 << 11
KEY_PRESS = 1
BUTTON_PRESS = 4
BUTTON_RELEASE = 5
MOTION_NOTIFY = 6
EXPOSE = 12
BUTTON1 = 1
SHIFT = 1 << 0
ZPIXMAP = 2
LSB_FIRST = 0
MSB_FIRST = 1
XK_ESCAPE = 0xFF1B
XK_R = 0x72
XK_Q = 0x71
XK_LEFT = 0xFF51
XK_UP = 0xFF52
XK_RIGHT = 0xFF53
XK_DOWN = 0xFF54
EVENT_MASK = (
    (1 << 0)  # KeyPress
    | (1 << 2)  # ButtonPress
    | (1 << 3)  # ButtonRelease
    | (1 << 6)  # PointerMotion
    | (1 << 15)  # Exposure
)


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("background_pixmap", ctypes.c_ulong),
        ("background_pixel", ctypes.c_ulong),
        ("border_pixmap", ctypes.c_ulong),
        ("border_pixel", ctypes.c_ulong),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("cursor", ctypes.c_ulong),
    ]


class XButtonEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("button", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


class XKeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("keycode", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


def _font(size: int):
    for path in FONT_PATHS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


class ProbeWindow:
    """Окно X11 поверх всех: без рамки, без менеджера, 1:1 со снимком."""

    def __init__(self, image: Image.Image, x: int = 0, y: int = 0) -> None:
        self.lib = ctypes.CDLL(ctypes.util.find_library("X11"))
        self._bind()
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("нет X-дисплея: нужен X11 (не Wayland)")
        self.screen = self.lib.XDefaultScreen(self.display)
        self.root = self.lib.XDefaultRootWindow(self.display)
        self.screen_width = self.lib.XDisplayWidth(self.display, self.screen)
        self.screen_height = self.lib.XDisplayHeight(self.display, self.screen)
        self.width, self.height = image.size
        self.window_width = self.width
        self.window_height = self.height + BAR
        self.x, self.y = x, y
        self.image = image.convert("RGB")
        self.canvas = Image.new("RGB", (self.window_width, self.window_height), (12, 13, 17))
        self.canvas.paste(self.image, (0, 0))
        self.status = (False, "—", None, "запуск")
        self.close_rect = (8, 8, 34, 34)
        self.dragging = False
        self._drag_origin = (0, 0)
        self._win_origin = (0, 0)
        self._closed = False
        self._build_window()

    def _bind(self) -> None:
        lib = self.lib
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XDefaultScreen.restype = ctypes.c_int
        lib.XDefaultScreen.argtypes = [ctypes.c_void_p]
        lib.XDefaultRootWindow.restype = ctypes.c_ulong
        lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        lib.XDefaultVisual.restype = ctypes.c_void_p
        lib.XDefaultVisual.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XDefaultDepth.restype = ctypes.c_int
        lib.XDefaultDepth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XDisplayWidth.restype = ctypes.c_int
        lib.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XDisplayHeight.restype = ctypes.c_int
        lib.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XCreateWindow.restype = ctypes.c_ulong
        lib.XCreateWindow.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(XSetWindowAttributes),
        ]
        lib.XCreateGC.restype = ctypes.c_void_p
        lib.XCreateGC.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
        lib.XCreateImage.restype = ctypes.c_void_p
        lib.XCreateImage.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_int,
        ]
        lib.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XMoveWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int]
        lib.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XPutImage.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_uint,
        ]
        lib.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        lib.XStoreName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
        lib.XPending.argtypes = [ctypes.c_void_p]
        lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.XLookupKeysym.restype = ctypes.c_ulong
        lib.XLookupKeysym.argtypes = [ctypes.c_void_p, ctypes.POINTER(XKeyEvent), ctypes.c_int]
        lib.XDestroyWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]

    def _build_window(self) -> None:
        lib = self.lib
        visual = lib.XDefaultVisual(self.display, self.screen)
        depth = lib.XDefaultDepth(self.display, self.screen)
        attrs = XSetWindowAttributes()
        attrs.background_pixel = 0
        attrs.event_mask = EVENT_MASK
        attrs.override_redirect = 1
        self.window = lib.XCreateWindow(
            self.display,
            self.root,
            self.x,
            self.y,
            self.window_width,
            self.window_height,
            0,
            depth,
            1,  # InputOutput
            visual,
            CW_BACK_PIXEL | CW_OVERRIDE_REDIRECT | CW_EVENT_MASK,
            ctypes.byref(attrs),
        )
        self.gc = lib.XCreateGC(self.display, self.window, 0, None)
        self._pixels = ctypes.create_string_buffer(self.window_width * self.window_height * 4)
        lib.XStoreName(self.display, self.window, b"clock probe")
        self._ximage = lib.XCreateImage(
            self.display,
            visual,
            depth,
            ZPIXMAP,
            0,
            ctypes.cast(self._pixels, ctypes.c_void_p),
            self.window_width,
            self.window_height,
            32,
            self.window_width * 4,
        )
        lib.XMapRaised(self.display, self.window)
        # фокус не захватываем: клавиши работают, когда курсор над окном (PointerRoot)
        self._flush()

    def _flush(self) -> None:
        self.lib.XFlush(self.display)

    def draw(self, status: tuple[bool, str, float | None, str]) -> None:
        """Перерисовать строку состояния и отправить окно на экран."""
        import numpy as np

        self.status = status
        self.canvas.paste(self.image, (0, 0))
        draw = ImageDraw.Draw(self.canvas)
        top = self.height
        draw.rectangle([0, top, self.window_width - 1, self.window_height - 1], fill=(12, 13, 17))
        ok, value, age, hint = status
        color = GREEN if ok else RED
        text = value if ok else "не прочитано"
        if age is not None:
            text = f"{text}   ({'через' if ok else 'последнее чтение'} {age:.1f} с)"
        draw.ellipse([10, top + 14, 22, top + 26], fill=color)
        draw.text((32, top + 9), text, font=_font(19), fill=(232, 232, 236))
        caption = f"{hint}   смещение +{self.x}+{self.y}"
        width = draw.textlength(caption, font=_font(15))
        draw.text(
            (self.window_width - 12 - width, top + 13),
            caption,
            font=_font(15),
            fill=MUTED,
        )
        # закрыть можно мышью: окно без менеджера, крестика в рамке у него нет
        draw.rounded_rectangle(self.close_rect, radius=6, fill=(20, 22, 28))
        draw.text((15, 8), "×", font=_font(18), fill=(232, 232, 236))
        pixels = np.asarray(self.canvas)
        bgra = np.empty((pixels.shape[0], pixels.shape[1], 4), dtype=np.uint8)
        bgra[..., 0] = pixels[..., 2]
        bgra[..., 1] = pixels[..., 1]
        bgra[..., 2] = pixels[..., 0]
        bgra[..., 3] = 255
        ctypes.memmove(self._pixels, bgra.ctypes.data, bgra.nbytes)
        self.lib.XPutImage(
            self.display,
            self.window,
            self.gc,
            self._ximage,
            0,
            0,
            0,
            0,
            self.window_width,
            self.window_height,
        )
        self._flush()

    def move(self, x: int, y: int) -> None:
        # хотя бы 40 пикселей окна остаются на экране: иначе его не вернуть мышью
        x = max(40 - self.window_width, min(x, self.screen_width - 40))
        y = max(40 - self.window_height, min(y, self.screen_height - 40))
        self.x, self.y = x, y
        self.lib.XMoveWindow(self.display, self.window, x, y)
        self._flush()

    def poll(self) -> list:
        """Обработать накопленные события: перетаскивание, клавиши, перерисовка."""
        events = []
        event = ctypes.create_string_buffer(192)
        while self.lib.XPending(self.display):
            self.lib.XNextEvent(self.display, event)
            kind = ctypes.cast(event, ctypes.POINTER(ctypes.c_int)).contents.value
            events.append(kind)
            if kind == BUTTON_PRESS:
                button = ctypes.cast(event, ctypes.POINTER(XButtonEvent)).contents
                if self._in_close(button.x, button.y):
                    self._closed = True
                elif button.button == BUTTON1:
                    self.dragging = True
                    self._drag_origin = (button.x_root, button.y_root)
                    self._win_origin = (self.x, self.y)
                    self.lib.XRaiseWindow(self.display, self.window)
            elif kind == MOTION_NOTIFY and self.dragging:
                motion = ctypes.cast(event, ctypes.POINTER(XButtonEvent)).contents
                self.move(
                    self._win_origin[0] + motion.x_root - self._drag_origin[0],
                    self._win_origin[1] + motion.y_root - self._drag_origin[1],
                )
            elif kind == BUTTON_RELEASE:
                self.dragging = False
            elif kind == KEY_PRESS:
                key = ctypes.cast(event, ctypes.POINTER(XKeyEvent)).contents
                keysym = self.lib.XLookupKeysym(self.display, ctypes.byref(key), 0)
                step = 10 if key.state & SHIFT else 1
                if keysym in (XK_ESCAPE, XK_Q):
                    self._closed = True
                elif keysym == XK_R:
                    self.move(0, 0)
                elif keysym == XK_LEFT:
                    self.move(self.x - step, self.y)
                elif keysym == XK_RIGHT:
                    self.move(self.x + step, self.y)
                elif keysym == XK_UP:
                    self.move(self.x, self.y - step)
                elif keysym == XK_DOWN:
                    self.move(self.x, self.y + step)
        if EXPOSE in events:
            self.draw(self.status)
        return [kind for kind in events]

    def _in_close(self, x: int, y: int) -> bool:
        left, top, right, bottom = self.close_rect
        return left <= x <= right and top <= y <= bottom

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self.lib.XDestroyWindow(self.display, self.window)
        self.lib.XCloseDisplay(self.display)


def main(argv: list[str] | None = None) -> int:
    """Открыть снимок и печатать чтение часов на каждом шаге опроса."""
    args = list(sys.argv[1:] if argv is None else argv)
    path = Path(args[0]) if args else sorted(Path("static").glob("*.jpg"))[0]
    region = region_for(*MssCapture().size())
    window = ProbeWindow(Image.open(path))
    capture = MssCapture()
    ocr = OcrService()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clock-probe")
    pending: Future | None = None
    last_poll = 0.0
    last_ok: float | None = None
    started = time.monotonic()
    print(
        f"{path.name}: окно у левого верхнего угла, регион {region}. "
        "Мышью — двигать, Shift+стрелки — шаг 10, R — в угол, "
        "× в углу или Esc (курсор над окном) — выход.",
        flush=True,
    )
    try:
        while not window.closed:
            window.poll()
            now = time.monotonic()
            if pending is not None and pending.done():
                value = pending.result()
                pending = None
                if value is not None:
                    last_ok = now
                ok = value is not None
                age = None if last_ok is None else now - last_ok
                result = value["clock"] if value is not None else "—"
                window.draw((ok, result, age, "прочитано" if ok else "нет"))
                lost = "" if age is None else f" {age:.1f} с"
                print(
                    f"{value['clock'] if value else '—'}  "
                    f"{'ок' if ok else f'нет чтения{lost}'}  +{window.x}+{window.y}",
                    flush=True,
                )
            if pending is None and now - last_poll >= POLL:
                last_poll = now
                frame = capture.grab(region)
                pending = pool.submit(ocr.read_hud_clock, frame.png)
            time.sleep(0.02)
    finally:
        pool.shutdown(wait=False)
        window.close()
        print(f"стенд закрыт через {time.monotonic() - started:.1f} с", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
