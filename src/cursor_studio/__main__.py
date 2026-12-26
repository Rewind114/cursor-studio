"""Module entrypoint supporting `python -m cursor_studio`."""

from cursor_studio.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
