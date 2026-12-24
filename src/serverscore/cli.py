"""ServerScore command line: validate the data, build the page.

    serverscore validate data/scoreboard.json
    serverscore build data/scoreboard.json --out site/index.html
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .render import render_html
from .validate import load_scoreboard, validate_file, validate_scoreboard


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="serverscore",
        description="Validate ServerScore data and render the scoreboard.",
    )
    parser.add_argument("--version", action="version",
                        version=f"serverscore {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_validate = sub.add_parser(
        "validate", help="Validate a scoreboard data file."
    )
    p_validate.add_argument("data", help="Path to the scoreboard JSON file.")

    p_build = sub.add_parser(
        "build", help="Render the scoreboard HTML page from a data file."
    )
    p_build.add_argument("data", help="Path to the scoreboard JSON file.")
    p_build.add_argument(
        "--out", required=True,
        help="Where to write the single self-contained HTML page.",
    )

    args = parser.parse_args(argv)

    if args.command == "validate":
        errors = validate_file(args.data)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"{args.data}: valid")
        return 0

    if args.command == "build":
        errors = validate_file(args.data)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        data = load_scoreboard(args.data)
        validate_scoreboard(data)  # already checked; load for rendering
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_html(data), encoding="utf-8")
        print(f"wrote {out}")
        return 0

    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
