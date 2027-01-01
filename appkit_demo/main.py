"""Runs this app alone. ``rxconfig.py`` names this module."""

from appkit_apps.standalone import run_standalone
from appkit_demo.design import DESIGN
from appkit_demo.plugin import plugin

app = run_standalone(plugin, design=DESIGN, data_dir="uploaded_files")
