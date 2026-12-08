"""Ядро: контракт, реестр, куча, шина, уведомления и экземпляры модулей. Без I/O."""
from . import compat, shapes
from .contract import Contract, Need
from .events import Event, EventKind, Inbox
from .heap import Heap, ValueView
from .module import Ctx, Module, Unsatisfied, define
from .notice import LEVELS, Notice
from .ports import ClientLink
from .registry import Registry, RegistryError
from .runtime import RuntimeCtx, SessionRuntime
from .wire import jsonable

__all__ = [
    "Ctx",
    "ClientLink",
    "Contract",
    "Event",
    "EventKind",
    "Heap",
    "Inbox",
    "LEVELS",
    "Module",
    "Need",
    "Notice",
    "Registry",
    "RegistryError",
    "RuntimeCtx",
    "SessionRuntime",
    "Unsatisfied",
    "ValueView",
    "compat",
    "define",
    "jsonable",
    "shapes",
]
