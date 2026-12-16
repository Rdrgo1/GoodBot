"""Start GoodBot: the desktop window by default, or the terminal interface with --cli."""

import argparse
import logging
import sys

from . import __version__, config
from .store import Store


def main(argv=None):
    """Parse arguments, open the data store and run the chosen interface."""
    parser = argparse.ArgumentParser(prog="goodbot", description="GoodBot, a local personal assistant.")
    parser.add_argument("--cli", action="store_true", help="use the terminal interface")
    parser.add_argument("--version", action="version", version=f"GoodBot {__version__}")
    args = parser.parse_args(argv)

    settings = config.load()
    data = config.data_dir()
    data.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data / "goodbot.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    store = Store(data / "goodbot.sqlite3")

    if args.cli:
        from .cli import TerminalApp
        TerminalApp(store, settings, config.save).loop()
        return 0
    try:
        from .gui import run
    except ImportError as error:  # tkinter is a separate package on Debian/Ubuntu/Mint
        print(f"The graphical interface needs Tkinter ({error}).\n"
              "Install it with: sudo apt install python3-tk\n"
              "Or use the terminal interface: goodbot --cli", file=sys.stderr)
        return 1
    return run(store, settings)


if __name__ == "__main__":
    sys.exit(main())
