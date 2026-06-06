"""Nautilus extension to tag folders with colored emblems.

This module is a self-contained `nautilus-python` extension: dropping this
single file into ``~/.local/share/nautilus-python/extensions/`` is enough to
add a *Folder Emblem* submenu to the file-manager context menu and to render a
colored badge on tagged folders.

The chosen color is stored in a ``.folder-color-emblem`` file inside each
folder, holding the bare color name (e.g. ``red``). A leading ``NN-`` index
prefix is tolerated when reading (``01-red`` is read as ``red``); writing
always uses the bare name. See :func:`normalize_color` for why.

The module imports :mod:`gi` lazily so that the pure helpers (color handling,
SVG rendering, tag I/O) can be imported and unit-tested in a plain virtualenv
where the GObject introspection bindings are not available.
"""

from __future__ import annotations

import functools
import logging
import logging.handlers
import os
import subprocess
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

logger = logging.getLogger(__name__)
logger.setLevel(os.getenv("NAUTILUS_FOLDER_EMBLEMS_LOG_LEVEL", "WARNING"))


# --------------------------------------------------------------------------- #
# Pure logic (no GObject dependency, fully unit-testable)
# --------------------------------------------------------------------------- #


class Color(StrEnum):
    """An emblem color: its tag name, Adwaita hex, and context-menu glyph.

    The names match an unpublished Nemo predecessor of this extension so that
    existing ``.folder-color-emblem`` files keep working; the hex values were
    refreshed to the GNOME/Adwaita palette. ``glyph`` previews the color in
    menu labels, since Nautilus 4 no longer renders menu-item icons — there is
    no gray circle in Unicode, so ``gray`` uses the black one.

    The enum subclasses :class:`str`, so a member is usable anywhere a color
    name string is expected (``f"{Color.RED}" == "red"``).
    """

    hex: str
    glyph: str

    RED = "red", "#e01b24", "🔴"
    ORANGE = "orange", "#ff7800", "🟠"
    YELLOW = "yellow", "#f6d32d", "🟡"
    GREEN = "green", "#2ec27e", "🟢"
    BLUE = "blue", "#3584e4", "🔵"
    PURPLE = "purple", "#9141ac", "🟣"
    GRAY = "gray", "#6f8396", "⚫"

    def __new__(cls, value: str, hex_color: str, glyph: str) -> Color:
        member = str.__new__(cls, value)
        member._value_ = value
        member.hex = hex_color
        member.glyph = glyph
        return member

    @property
    def emblem_name(self) -> str:
        """Emblem identifier passed to :meth:`Nautilus.FileInfo.add_emblem`.

        >>> Color.RED.emblem_name
        'color-red'
        """
        return f"{EMBLEM_PREFIX}-{self}"

    @property
    def icon_name(self) -> str:
        """Theme icon name backing the emblem.

        >>> Color.RED.icon_name
        'emblem-color-red'
        """
        return f"emblem-{self.emblem_name}"

    @property
    def icon_filename(self) -> str:
        """File name of the SVG icon installed for this color.

        >>> Color.RED.icon_filename
        'emblem-color-red.svg'
        """
        return f"{self.icon_name}.svg"


#: Name of the per-folder file storing the selected color.
TAG_FILENAME: Final = ".folder-color-emblem"

#: Prefix of the generated emblem icons, e.g. ``emblem-color-red``.
#: The part after ``emblem-`` is what :meth:`Nautilus.FileInfo.add_emblem`
#: expects.
EMBLEM_PREFIX: Final = "color"


def normalize_color(raw: str) -> Color | None:
    """Normalize a stored color token to a known :class:`Color`.

    Leading whitespace and an optional ``NN-`` index prefix (as written by the
    legacy Nemo extension) are stripped. Returns ``None`` when the token is
    empty or does not map to a known color.

    >>> normalize_color("red")
    <Color.RED: 'red'>
    >>> normalize_color("01-red")
    <Color.RED: 'red'>
    >>> normalize_color("  blue\\n")
    <Color.BLUE: 'blue'>
    >>> normalize_color("99-unknown") is None
    True
    >>> normalize_color("") is None
    True
    """
    name = raw.strip()
    if not name:
        return None
    # An unpublished predecessor of this extension (written for Nemo) stored
    # the color as an indexed token such as ``01-red`` (the index ordered the
    # generated icons). Drop that leading ``NN-`` so old tags keep working;
    # write_folder_color() always persists the bare name afterwards.
    head, _, tail = name.partition("-")
    if head.isdigit() and tail:
        name = tail
    try:
        return Color(name)
    except ValueError:
        return None


def render_emblem_svg(hex_color: str) -> str:
    """Render a 24x24 rounded-square emblem filled with ``hex_color``.

    >>> svg = render_emblem_svg("#e01b24")
    >>> svg.startswith("<?xml")
    True
    >>> "#e01b24" in svg
    True
    """
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        '<svg width="24" height="24" xmlns="http://www.w3.org/2000/svg">\n'
        f'  <rect width="24" height="24" rx="6" fill="{hex_color}" />\n'
        "</svg>\n"
    )


def read_folder_color(folder: Path) -> Color | None:
    """Read and normalize the color tag stored in ``folder``.

    Returns ``None`` when no (valid) tag is present.
    """
    tag_path = folder / TAG_FILENAME
    try:
        raw = tag_path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None
    color = normalize_color(raw)
    if color is None and raw.strip():
        logger.warning("Ignoring unknown color %r in %s", raw.strip(), tag_path)
    return color


def write_folder_color(folder: Path, color: Color | None) -> None:
    """Write (or clear, when ``color`` is ``None``) the color tag of ``folder``.

    The bare color name is always written, dropping any legacy index prefix.
    """
    tag_path = folder / TAG_FILENAME
    if color is None:
        tag_path.unlink(missing_ok=True)
    else:
        tag_path.write_text(f"{color}\n", encoding="utf-8")


def user_icon_theme_dir() -> Path:
    """Return the per-user ``hicolor`` icon theme directory (XDG aware).

    This is the directory holding ``index.theme`` and the one
    ``gtk-update-icon-cache`` must be pointed at.
    """
    data_home = os.getenv("XDG_DATA_HOME") or "~/.local/share"
    return Path(data_home).expanduser() / "icons" / "hicolor"


def user_emblem_dir() -> Path:
    """Return the per-user scalable emblems directory (XDG aware)."""
    return user_icon_theme_dir() / "scalable" / "emblems"


def state_log_path() -> Path:
    """Return the path of the rotating log file (XDG state directory)."""
    state_home = os.getenv("XDG_STATE_HOME") or "~/.local/state"
    return Path(state_home).expanduser() / "nautilus-folder-emblems" / "extension.log"


def install_icons(*, emblem_dir: Path | None = None, update_cache: bool = True) -> bool:
    """Generate any missing emblem SVGs and refresh the GTK icon cache.

    Returns ``True`` when at least one icon file was created or updated.
    """
    target = emblem_dir if emblem_dir is not None else user_emblem_dir()
    target.mkdir(parents=True, exist_ok=True)
    changed = False
    for color in Color:
        icon_path = target / color.icon_filename
        content = render_emblem_svg(color.hex)
        if icon_path.exists() and icon_path.read_text(encoding="utf-8") == content:
            continue
        icon_path.write_text(content, encoding="utf-8")
        changed = True
        logger.info("Wrote emblem icon %s", icon_path)
    if changed and update_cache:
        _update_icon_cache(target.parents[1])  # .../scalable/emblems -> theme dir
    return changed


def _update_icon_cache(theme_dir: Path) -> None:
    """Best-effort refresh of the GTK icon cache for ``theme_dir``."""
    try:
        subprocess.run(
            ["gtk-update-icon-cache", "-f", "-t", str(theme_dir)],
            check=False,
            capture_output=True,
        )
    except FileNotFoundError:
        logger.debug("gtk-update-icon-cache not found; skipping cache refresh")


# --------------------------------------------------------------------------- #
# Crash logging
# --------------------------------------------------------------------------- #

#: Keep the log small: at most ``_LOG_BACKUP_COUNT + 1`` files of this size.
_LOG_MAX_BYTES: Final = 256 * 1024
_LOG_BACKUP_COUNT: Final = 3


def setup_file_logging(*, log_path: Path | None = None) -> None:
    """Send this module's log records to a size-bounded rotating file.

    Nautilus has no visible error reporting for extensions and does not persist
    its own stderr, so unexpected failures would otherwise vanish. Logging to
    ``~/.local/state/nautilus-folder-emblems/extension.log`` keeps a small,
    inspectable trail. The total size is capped at roughly
    ``(_LOG_BACKUP_COUNT + 1) * _LOG_MAX_BYTES`` (~1 MiB).

    Failing to set up logging must never break the extension, so any error here
    is swallowed (the extension just runs without a log file).
    """
    path = log_path if log_path is not None else state_log_path()
    if any(
        isinstance(h, logging.handlers.RotatingFileHandler) for h in logger.handlers
    ):
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path,
            maxBytes=_LOG_MAX_BYTES,
            backupCount=_LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s"),
        )
        logger.addHandler(handler)
    except OSError:
        logger.warning("Could not open log file %s", path, exc_info=True)


class _GuardDecorator[F](Protocol):
    """A decorator that preserves the wrapped signature, widening the return.

    Spelling the result of :func:`_guard` as a generic ``Protocol`` keeps the
    decorated callable's parameters and return type intact while adding the
    fallback type ``F`` to the result, which a plain ``Callable`` alias cannot
    express (``P`` and ``R`` are bound by ``__call__``, not by ``_guard``).
    """

    def __call__[**P, R](self, method: Callable[P, R]) -> Callable[P, R | F]: ...


def _guard[F](fallback: F) -> _GuardDecorator[F]:
    """Wrap a provider method so any exception is logged, not propagated.

    Nautilus calls these methods directly; an unhandled exception there can
    crash the extension (and has, in its Nemo predecessor, on corner cases such
    as unreadable folders). Instead we log the full traceback and return
    ``fallback`` — degrading gracefully (no emblem / no menu).
    """

    def decorator[**P, R](method: Callable[P, R]) -> Callable[P, R | F]:
        @functools.wraps(method)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R | F:
            try:
                return method(*args, **kwargs)
            except Exception:
                name = getattr(method, "__name__", repr(method))
                logger.exception("Unhandled error in %s", name)
                return fallback

        return wrapper

    return decorator


# --------------------------------------------------------------------------- #
# Nautilus provider (only defined when the GObject bindings are available)
# --------------------------------------------------------------------------- #

if TYPE_CHECKING:
    from gi.repository import Nautilus  # ty: ignore[unresolved-import]

try:
    import gi  # ty: ignore[unresolved-import]

    gi.require_version("Nautilus", "4.1")
    from gi.repository import (  # ty: ignore[unresolved-import]
        GObject,
        Nautilus,
    )

    _HAS_GI = True
except ImportError, ValueError:  # pragma: no cover - depends on host bindings
    _HAS_GI = False


if _HAS_GI:  # pragma: no cover - requires the Nautilus runtime

    class FolderColorEmblemProvider(
        GObject.GObject,
        Nautilus.InfoProvider,
        Nautilus.MenuProvider,
    ):
        """Render color emblems and expose a context-menu color picker."""

        def __init__(self) -> None:
            super().__init__()
            setup_file_logging()
            try:
                install_icons()
            except Exception:
                logger.exception("Could not install emblem icons")

        # -- InfoProvider --------------------------------------------------- #

        @_guard(fallback=Nautilus.OperationResult.COMPLETE)
        def update_file_info(
            self,
            file_info: Nautilus.FileInfo,
        ) -> Nautilus.OperationResult:
            if file_info.get_uri_scheme() != "file" or not file_info.is_directory():
                return Nautilus.OperationResult.COMPLETE
            path = file_info.get_location().get_path()
            if path is None:
                return Nautilus.OperationResult.COMPLETE
            color = read_folder_color(Path(path))
            if color is not None:
                file_info.add_emblem(color.emblem_name)
            return Nautilus.OperationResult.COMPLETE

        # -- MenuProvider --------------------------------------------------- #

        @_guard(fallback=[])
        def get_file_items(
            self,
            files: list[Nautilus.FileInfo],
        ) -> list[Nautilus.MenuItem]:
            folders = [
                f for f in files if f.is_directory() and f.get_uri_scheme() == "file"
            ]
            if not folders:
                return []
            return [self._build_menu(folders)]

        @_guard(fallback=[])
        def get_background_items(
            self,
            current_folder: Nautilus.FileInfo,
        ) -> list[Nautilus.MenuItem]:
            if (
                not current_folder.is_directory()
                or current_folder.get_uri_scheme() != "file"
            ):
                return []
            return [self._build_menu([current_folder], suffix="Background")]

        # -- helpers -------------------------------------------------------- #

        def _build_menu(
            self,
            folders: list[Nautilus.FileInfo],
            *,
            suffix: str = "",
        ) -> Nautilus.MenuItem:
            top = Nautilus.MenuItem(
                name=f"FolderColorEmblem::Top{suffix}",
                label="Folder Emblem",
                tip="Set a colored emblem on the folder",
            )
            submenu = Nautilus.Menu()

            clear = Nautilus.MenuItem(
                name=f"FolderColorEmblem::None{suffix}",
                # ❌ is a full-width emoji like the color circles, so the labels
                # stay aligned (a plain ✕ is narrower and shifts the text).
                label="❌  None",
            )
            clear.connect("activate", self._on_activate, folders, None)
            submenu.append_item(clear)

            for color in Color:
                # Nautilus 4 (GTK4) dropped icon rendering for extension menu
                # items (the ``icon`` property is a deprecated no-op), so the
                # only way to show a color is a glyph in the label itself.
                item = Nautilus.MenuItem(
                    name=f"FolderColorEmblem::{color}{suffix}",
                    label=f"{color.glyph}  {color.capitalize()}",
                )
                item.connect("activate", self._on_activate, folders, color)
                submenu.append_item(item)

            top.set_submenu(submenu)
            return top

        @_guard(fallback=None)
        def _on_activate(
            self,
            _menu_item: Nautilus.MenuItem,
            folders: list[Nautilus.FileInfo],
            color: Color | None,
        ) -> None:
            for file_info in folders:
                path = file_info.get_location().get_path()
                if path is None:
                    continue
                try:
                    write_folder_color(Path(path), color)
                except OSError:
                    logger.exception("Could not update emblem for %s", path)
                    continue
                file_info.invalidate_extension_info()


if __name__ == "__main__":
    install_icons()
