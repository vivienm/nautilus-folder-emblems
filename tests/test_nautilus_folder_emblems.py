from pathlib import Path

import pytest

from nautilus_folder_emblems import (
    COLOR_GLYPHS,
    COLORS,
    TAG_FILENAME,
    emblem_name,
    icon_filename,
    icon_name,
    install_icons,
    normalize_color,
    read_folder_color,
    render_emblem_svg,
    write_folder_color,
)


@pytest.mark.parametrize("color", list(COLORS))
def test_normalize_known_color_is_identity(color: str) -> None:
    assert normalize_color(color) == color


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("red", "red"),
        ("01-red", "red"),  # legacy Nemo prefix
        ("07-gray", "gray"),
        ("  blue\n", "blue"),
        ("\tgreen ", "green"),
    ],
)
def test_normalize_strips_legacy_prefix_and_whitespace(
    raw: str,
    expected: str,
) -> None:
    assert normalize_color(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "magenta", "99-unknown", "12-"])
def test_normalize_rejects_unknown(raw: str) -> None:
    assert normalize_color(raw) is None


def test_every_color_has_a_glyph() -> None:
    assert set(COLOR_GLYPHS) == set(COLORS)


def test_emblem_and_icon_naming() -> None:
    assert emblem_name("red") == "color-red"
    assert icon_name("red") == "emblem-color-red"
    assert icon_filename("red") == "emblem-color-red.svg"


def test_render_emblem_svg_contains_color_and_dimensions() -> None:
    svg = render_emblem_svg("#e01b24")
    assert svg.startswith("<?xml")
    assert "#e01b24" in svg
    assert 'width="24"' in svg
    assert 'height="24"' in svg


def test_render_emblem_svg_is_deterministic() -> None:
    assert render_emblem_svg("#abcdef") == render_emblem_svg("#abcdef")


def test_write_then_read_round_trip(tmp_path: Path) -> None:
    write_folder_color(tmp_path, "blue")
    assert (tmp_path / TAG_FILENAME).read_text() == "blue\n"
    assert read_folder_color(tmp_path) == "blue"


def test_write_drops_legacy_prefix(tmp_path: Path) -> None:
    # A folder tagged by the old extension should be rewritten cleanly.
    (tmp_path / TAG_FILENAME).write_text("01-red\n")
    assert read_folder_color(tmp_path) == "red"
    write_folder_color(tmp_path, read_folder_color(tmp_path))
    assert (tmp_path / TAG_FILENAME).read_text() == "red\n"


def test_clearing_color_removes_tag(tmp_path: Path) -> None:
    write_folder_color(tmp_path, "green")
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
    for color in COLORS:
        icon = tmp_path / icon_filename(color)
        assert icon.exists()
        assert COLORS[color] in icon.read_text()


def test_install_icons_is_idempotent(tmp_path: Path) -> None:
    install_icons(emblem_dir=tmp_path, update_cache=False)
    assert install_icons(emblem_dir=tmp_path, update_cache=False) is False
