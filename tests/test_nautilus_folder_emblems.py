import logging
import logging.handlers
from pathlib import Path

import pytest

import nautilus_folder_emblems
from nautilus_folder_emblems import (
    TAG_FILENAME,
    Color,
    _guard,
    install_icons,
    normalize_color,
    read_folder_color,
    render_emblem_svg,
    setup_file_logging,
    state_log_path,
    user_emblem_dir,
    user_icon_theme_dir,
    write_folder_color,
)


@pytest.mark.parametrize("color", list(Color))
def test_normalize_known_color_is_identity(color: Color) -> None:
    assert normalize_color(color) is color


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("red", Color.RED),
        ("01-red", Color.RED),  # legacy Nemo prefix
        ("07-gray", Color.GRAY),
        ("  blue\n", Color.BLUE),
        ("\tgreen ", Color.GREEN),
    ],
)
def test_normalize_strips_legacy_prefix_and_whitespace(
    raw: str,
    expected: Color,
) -> None:
    assert normalize_color(raw) is expected


@pytest.mark.parametrize("raw", ["", "   ", "magenta", "99-unknown", "12-"])
def test_normalize_rejects_unknown(raw: str) -> None:
    assert normalize_color(raw) is None


def test_every_color_carries_hex_and_glyph() -> None:
    for color in Color:
        assert color.hex.startswith("#")
        assert color.glyph


def test_emblem_and_icon_naming() -> None:
    assert Color.RED.emblem_name == "color-red"
    assert Color.RED.icon_name == "emblem-color-red"
    assert Color.RED.icon_filename == "emblem-color-red.svg"


def test_render_emblem_svg_contains_color_and_dimensions() -> None:
    svg = render_emblem_svg("#e01b24")
    assert svg.startswith("<?xml")
    assert "#e01b24" in svg
    assert 'width="24"' in svg
    assert 'height="24"' in svg


def test_render_emblem_svg_is_deterministic() -> None:
    assert render_emblem_svg("#abcdef") == render_emblem_svg("#abcdef")


def test_write_then_read_round_trip(tmp_path: Path) -> None:
    write_folder_color(tmp_path, Color.BLUE)
    assert (tmp_path / TAG_FILENAME).read_text() == "blue\n"
    assert read_folder_color(tmp_path) is Color.BLUE


def test_write_drops_legacy_prefix(tmp_path: Path) -> None:
    # A folder tagged by the old extension should be rewritten cleanly.
    (tmp_path / TAG_FILENAME).write_text("01-red\n")
    assert read_folder_color(tmp_path) is Color.RED
    write_folder_color(tmp_path, read_folder_color(tmp_path))
    assert (tmp_path / TAG_FILENAME).read_text() == "red\n"


def test_clearing_color_removes_tag(tmp_path: Path) -> None:
    write_folder_color(tmp_path, Color.GREEN)
    write_folder_color(tmp_path, None)
    assert not (tmp_path / TAG_FILENAME).exists()
    assert read_folder_color(tmp_path) is None


def test_clearing_missing_tag_is_noop(tmp_path: Path) -> None:
    write_folder_color(tmp_path, None)  # must not raise
    assert read_folder_color(tmp_path) is None


def test_read_unknown_color_returns_none(tmp_path: Path) -> None:
    (tmp_path / TAG_FILENAME).write_text("chartreuse\n")
    assert read_folder_color(tmp_path) is None


def test_install_icons_creates_all_svgs(tmp_path: Path) -> None:
    changed = install_icons(emblem_dir=tmp_path, update_cache=False)
    assert changed is True
    for color in Color:
        icon = tmp_path / color.icon_filename
        assert icon.exists()
        assert color.hex in icon.read_text()


def test_install_icons_is_idempotent(tmp_path: Path) -> None:
    install_icons(emblem_dir=tmp_path, update_cache=False)
    assert install_icons(emblem_dir=tmp_path, update_cache=False) is False


def test_emblem_dir_lives_under_theme_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", "/tmp/data")
    assert user_icon_theme_dir() == Path("/tmp/data/icons/hicolor")
    assert user_emblem_dir() == Path("/tmp/data/icons/hicolor/scalable/emblems")
    # The cache must be refreshed on the theme dir, two levels up from emblems.
    assert user_emblem_dir().parents[1] == user_icon_theme_dir()


def test_install_icons_refreshes_cache_on_theme_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Lay the emblems dir out as it really is, under .../icons/hicolor.
    theme_dir = tmp_path / "icons" / "hicolor"
    emblem_dir = theme_dir / "scalable" / "emblems"
    calls: list[list[str]] = []
    monkeypatch.setattr(
        nautilus_folder_emblems.subprocess,
        "run",
        lambda cmd, **kwargs: calls.append(cmd),
    )

    assert install_icons(emblem_dir=emblem_dir, update_cache=True) is True

    # gtk-update-icon-cache must point at the theme dir (holding index.theme),
    # not at its parent .../icons. Pinning the whole command also guards the
    # flags against regressions.
    assert calls == [["gtk-update-icon-cache", "-f", "-t", str(theme_dir)]]


def test_install_icons_skips_cache_when_nothing_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    emblem_dir = tmp_path / "icons" / "hicolor" / "scalable" / "emblems"
    install_icons(emblem_dir=emblem_dir, update_cache=False)  # populate first
    calls: list[list[str]] = []
    monkeypatch.setattr(
        nautilus_folder_emblems.subprocess,
        "run",
        lambda cmd, **kwargs: calls.append(cmd),
    )

    assert install_icons(emblem_dir=emblem_dir, update_cache=True) is False
    assert calls == []


def test_state_log_path_honors_xdg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", "/tmp/state")
    assert state_log_path() == Path("/tmp/state/nautilus-folder-emblems/extension.log")


@pytest.fixture
def _detached_logger() -> object:
    """Run a test with the module logger isolated and restored afterwards."""
    logger = nautilus_folder_emblems.logger
    saved = logger.handlers[:]
    logger.handlers.clear()
    try:
        yield
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers[:] = saved


@pytest.mark.usefixtures("_detached_logger")
def test_setup_file_logging_writes_and_is_idempotent(tmp_path: Path) -> None:
    log_path = tmp_path / "sub" / "extension.log"
    setup_file_logging(log_path=log_path)
    setup_file_logging(log_path=log_path)  # second call must not add a handler
    handlers = [
        h
        for h in nautilus_folder_emblems.logger.handlers
        if isinstance(h, logging.handlers.RotatingFileHandler)
    ]
    assert len(handlers) == 1

    nautilus_folder_emblems.logger.error("boom")
    assert "boom" in log_path.read_text()


@pytest.mark.usefixtures("_detached_logger")
def test_setup_file_logging_caps_total_size(tmp_path: Path) -> None:
    log_path = tmp_path / "extension.log"
    setup_file_logging(log_path=log_path)
    for _ in range(5000):
        nautilus_folder_emblems.logger.error("x" * 200)
    total = sum(p.stat().st_size for p in tmp_path.glob("extension.log*"))
    # At most (backupCount + 1) files of maxBytes each, plus a small slack.
    assert total <= 5 * nautilus_folder_emblems._LOG_MAX_BYTES


def test_guard_logs_and_returns_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    @_guard(fallback="safe")
    def boom() -> str:
        raise RuntimeError("nope")

    with caplog.at_level(logging.ERROR, logger=nautilus_folder_emblems.__name__):
        assert boom() == "safe"
    assert "Unhandled error in boom" in caplog.text
    assert "nope" in caplog.text


def test_guard_passes_through_on_success() -> None:
    @_guard(fallback=0)
    def add(a: int, b: int) -> int:
        return a + b

    assert add(2, 3) == 5
