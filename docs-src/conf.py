"""Sphinx configuration for the MW75 EEG Streamer documentation."""

import sys
import tomllib
from pathlib import Path

from sphinx.ext.autodoc.mock import _MockObject

ROOT = Path(__file__).resolve().parent.parent

# Document the package in this checkout, not an installed copy
sys.path.insert(0, str(ROOT))

# pyproject.toml is the single source of truth for the version
with (ROOT / "pyproject.toml").open("rb") as pyproject:
    release = tomllib.load(pyproject)["project"]["version"]
version = release

project = "MW75 EEG Streamer"
author = "Arctop"
copyright = "2025-2026, Arctop"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "sphinx_autodoc_typehints",
    "myst_parser",
]

root_doc = "index"
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

# -- API reference -----------------------------------------------------------

# Platform-specific and optional modules are mocked, so the API pages build on
# any OS (the docs workflow runs on Linux) without PyObjC or pylsl
autodoc_mock_imports = ["objc", "Foundation", "IOBluetooth", "pylsl"]

# device/rfcomm_manager.py has an ``IOBluetoothDevice | None`` annotation that
# Python evaluates at import time (before 3.14), and Sphinx's mock objects do
# not support ``|``. Without this, the macOS modules (and, on macOS, the whole
# package) fail to import under the mocks above.
if "__or__" not in vars(_MockObject):  # hasattr() would find type.__or__
    _MockObject.__or__ = _MockObject.__ror__ = lambda self, other: self

autodoc_member_order = "bysource"
# Constructor arguments are documented in __init__ docstrings
autoclass_content = "both"
autodoc_default_options = {
    "members": True,
    "undoc-members": True,
    "show-inheritance": True,
}
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented"

# Docstrings use the Google style ("Args:", "Returns:")
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_include_init_with_doc = False
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_attr_annotations = True

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "bleak": ("https://bleak.readthedocs.io/en/latest/", None),
}
# Without a timeout, a stalled download hangs the build
intersphinx_timeout = 30

# -- HTML output --------------------------------------------------------------

html_theme = "furo"
html_title = f"MW75 EEG Streamer {release}"
html_favicon = "../docs/favicon.svg"
html_theme_options = {
    "source_repository": "https://github.com/arctop/mw75-streamer/",
    "source_branch": "main",
    "source_directory": "docs-src/",
    # Brand indigo from the landing page, darkened for readable links
    "light_css_variables": {
        "color-brand-primary": "#5a67d8",
        "color-brand-content": "#5a67d8",
    },
    "dark_css_variables": {
        "color-brand-primary": "#a3bffa",
        "color-brand-content": "#a3bffa",
    },
}

# -- Markdown (MyST) ----------------------------------------------------------

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "fieldlist",
    "substitution",
    "tasklist",
]
