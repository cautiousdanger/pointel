"""Allow `python -m app.cli` via package; prefer `python -m app.cli`."""

from app.cli import main

if __name__ == "__main__":
    main()
