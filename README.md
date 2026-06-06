# Nautilus Folder Emblems

A [Nautilus](https://apps.gnome.org/Nautilus/) extension to tag folders with
colored emblems, right from the file-manager context menu.

Right-click a folder (or several) and pick a color under **Folder Emblem**; a
matching badge is rendered on the folder icon. The choice is stored in a
`.folder-color-emblem` file inside the folder, so it travels with the folder
across copies, moves and syncs.

![Folders tagged with purple, green and orange emblems](assets/screenshot.png)

## Requirements

Nautilus 4x (GNOME 43+) with the `nautilus-python` bindings, installed with
`sudo dnf install nautilus-python` on Fedora or `sudo apt install
python3-nautilus` on Debian/Ubuntu.

The extension itself only uses the Python standard library and `gi`
(PyGObject), both already provided by the `nautilus-python` runtime — there is
nothing else to install.

## Installation

The whole extension is a single self-contained file:
[`src/nautilus_folder_emblems/__init__.py`](src/nautilus_folder_emblems/__init__.py).
Drop it into Nautilus' Python extensions directory and restart Nautilus:

```sh
mkdir -p ~/.local/share/nautilus-python/extensions
curl -fsSL \
  https://raw.githubusercontent.com/vivienm/nautilus-folder-emblems/main/src/nautilus_folder_emblems/__init__.py \
  -o ~/.local/share/nautilus-python/extensions/nautilus_folder_emblems.py
nautilus -q   # restart Nautilus to load the extension
```

The colored emblem icons are generated automatically on first load into
`~/.local/share/icons/hicolor/scalable/emblems/`, and the GTK icon cache is
refreshed.

## Uninstallation

Remove the extension, the generated emblem icons, and restart Nautilus:

```sh
rm -f ~/.local/share/nautilus-python/extensions/nautilus_folder_emblems.py
rm -f ~/.local/share/icons/hicolor/scalable/emblems/emblem-color-*.svg
gtk-update-icon-cache -f -t ~/.local/share/icons/hicolor
nautilus -q
```

This leaves the per-folder `.folder-color-emblem` files untouched. To drop them
too:

```sh
find ~ -type f -name .folder-color-emblem -delete
```

## Usage

- **Tag a folder:** right-click it → **Folder Emblem** → choose a color.
- **Tag several folders at once:** select them, then use the same menu.
- **Remove the emblem:** **Folder Emblem** → **None**.

Available colors: red, orange, yellow, green, blue, purple, gray.

## Configuration

A tagged folder contains a `.folder-color-emblem` file holding the bare color
name, e.g.:

```
blue
```

You can create or edit this file by hand; the emblem updates the next time
Nautilus reads the folder.

## Troubleshooting

The extension never lets an unexpected error reach Nautilus: it degrades
gracefully (no emblem, or an empty menu) and records the traceback instead.
Nautilus does not surface or persist extension errors, so the log lives in a
file you can inspect:

```sh
cat ~/.local/state/nautilus-folder-emblems/extension.log
```

The log rotates automatically and is capped at about 1 MiB, so it is safe to
leave it in place. Set `NAUTILUS_FOLDER_EMBLEMS_LOG_LEVEL=INFO` (or `DEBUG`) in
Nautilus' environment for more verbose output.

## Development

The project is managed with [uv](https://docs.astral.sh/uv/) and
[just](https://github.com/casey/just). The pure logic (color normalization, SVG
rendering, tag I/O) is unit-tested without the GObject bindings, which are
imported lazily so the module stays importable in a plain virtualenv.

```sh
just ci      # ruff, ty, typos, uv audit, pytest
```

For a live development loop, symlink the source file into the extensions
directory instead of copying it:

```sh
mkdir -p ~/.local/share/nautilus-python/extensions
ln -sf "$PWD/src/nautilus_folder_emblems/__init__.py" \
  ~/.local/share/nautilus-python/extensions/nautilus_folder_emblems.py
nautilus -q
```

## License

[MIT](LICENSE)
