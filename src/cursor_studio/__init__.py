"""Cursor Studio — Portable single-image to 17-state Windows & macOS cursor and sticker studio."""

from cursor_studio.config import load_dotenv_files

__version__ = "1.0.0rc20"

# Automatically load local .env without overriding explicit process environment variables
load_dotenv_files()
