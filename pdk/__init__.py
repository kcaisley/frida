"""FRIDA local PDK packages, styled after HDL21 PDK packages.

Each kit is a repository of its own beside this one (``../pdk/<kit>``), reached through the relative
link ``pdk/<kit>`` here; a kit that is not there is not installed (``has``)."""

from importlib.util import find_spec


def has(kit: str, part: str = "") -> bool:
    """Whether ``kit`` is installed and, with ``part``, holds that module of it (``"hdl21"``,
    ``"klayout.lvs"``): ``find_spec`` alone raises for a module of a kit that is not there."""
    try:
        return find_spec(".".join(filter(None, ("pdk", kit, part)))) is not None
    except ModuleNotFoundError:
        return False
