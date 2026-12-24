"""ServerScore command line: validate the data, build the page, scan.

    serverscore validate data/scoreboard.json
    serverscore build data/scoreboard.json --out site/index.html
    serverscore scan data/scoreboard.json server-filesystem
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from . import runner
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

    p_scan = sub.add_parser(
        "scan",
        help="Scan one watchlist server with MCPProbe and record the "
        "result (or the honest failure) in the data file.",
    )
    p_scan.add_argument("data", help="Path to the scoreboard JSON file.")
    p_scan.add_argument("name", help="Watchlist name of the server to scan.")
    p_scan.add_argument(
        "--timeout", type=float, default=600,
        help="Overall scan timeout in seconds (default: 600; a first "
        "npx run may need to download the server package).",
    )
    p_scan.add_argument(
        "--mcpprobe", default=None,
        help="Path to the mcpprobe executable (default: find it on "
        "PATH, else run it as a Python module).",
    )
    p_scan.add_argument(
        "--report-out", default=None,
        help="Also save the raw MCPProbe report JSON to this path.",
    )
    p_scan.add_argument(
        "--scan-report", default=None,
        help="Value to store in the entry's scan_report field after a "
        "successful scan (for example the URL of the saved raw report).",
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

    if args.command == "scan":
        try:
            data = load_scoreboard(args.data)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raw: dict = {}

        def invoke(server, timeout):
            report = runner.invoke_mcpprobe(
                server, timeout=timeout, mcpprobe=args.mcpprobe
            )
            raw["report"] = report
            return report

        try:
            summary = runner.run_scan(
                data, args.name, timeout=args.timeout, invoke=invoke
            )
        except runner.ScanError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.report_out and "report" in raw:
            report_path = Path(args.report_out)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(raw["report"], indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(f"wrote raw MCPProbe report to {report_path}")
        if args.scan_report and summary["outcome"] == "scanned":
            entry = next(
                s for s in data["servers"] if s["name"] == args.name
            )
            entry["scan_report"] = args.scan_report
        errors = validate_scoreboard(data)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            print(
                "error: scan result failed validation; data file "
                "left unchanged",
                file=sys.stderr,
            )
            return 1
        Path(args.data).write_text(
            json.dumps(data, sort_keys=True) + "\n", encoding="utf-8"
        )
        if summary["outcome"] == "scanned":
            print(
                f"{summary['name']}: scanned on {summary['date']}, "
                f"score {summary['score']} ({summary['grade']})"
            )
        else:
            print(
                f"{summary['name']}: unreachable on {summary['date']} "
                f"({summary['reason']})"
            )
        return 0

    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
