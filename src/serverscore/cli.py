"""ServerScore command line: validate the data, build the page, scan.

    serverscore validate data/scoreboard.json
    serverscore build data/scoreboard.json --out site/index.html
    serverscore scan data/scoreboard.json server-filesystem
    serverscore scan-all data/scoreboard.json --reports-dir scans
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

    p_scan_all = sub.add_parser(
        "scan-all",
        help="Scan every watchlist server with MCPProbe and record "
        "each result. One server's failure never blocks the others; "
        "the data file is written once, only if the full result "
        "still validates.",
    )
    p_scan_all.add_argument("data", help="Path to the scoreboard JSON file.")
    p_scan_all.add_argument(
        "--timeout", type=float, default=600,
        help="Per-server scan timeout in seconds (default: 600).",
    )
    p_scan_all.add_argument(
        "--mcpprobe", default=None,
        help="Path to the mcpprobe executable (default: find it on "
        "PATH, else run it as a Python module).",
    )
    p_scan_all.add_argument(
        "--reports-dir", default=None,
        help="Save each raw MCPProbe report JSON into this directory "
        "as <name>-<date>.json.",
    )
    p_scan_all.add_argument(
        "--scan-report-base", default=None,
        help="Base URL for the stored scan_report links: after a "
        "successful scan the entry's scan_report becomes "
        "<base>/<name>-<date>.json. Requires --reports-dir.",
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

    if args.command == "scan-all":
        if args.scan_report_base and not args.reports_dir:
            print(
                "error: --scan-report-base requires --reports-dir",
                file=sys.stderr,
            )
            return 2
        try:
            data = load_scoreboard(args.data)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raw_reports: dict[str, dict] = {}

        def invoke(server, timeout):
            report = runner.invoke_mcpprobe(
                server, timeout=timeout, mcpprobe=args.mcpprobe
            )
            raw_reports[server["name"]] = report
            return report

        summaries = runner.run_scan_all(
            data, timeout=args.timeout, invoke=invoke
        )
        reports_dir = Path(args.reports_dir) if args.reports_dir else None
        for summary in summaries:
            name = summary["name"]
            if reports_dir is not None and name in raw_reports:
                reports_dir.mkdir(parents=True, exist_ok=True)
                report_path = (
                    reports_dir / f"{name}-{summary['date']}.json"
                )
                report_path.write_text(
                    json.dumps(
                        raw_reports[name], indent=2, sort_keys=True
                    ) + "\n",
                    encoding="utf-8",
                )
                print(f"wrote raw MCPProbe report to {report_path}")
            if (
                args.scan_report_base
                and summary["outcome"] == "scanned"
            ):
                entry = next(
                    s for s in data["servers"] if s["name"] == name
                )
                entry["scan_report"] = (
                    f"{args.scan_report_base.rstrip('/')}/"
                    f"{name}-{summary['date']}.json"
                )
        errors = validate_scoreboard(data)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            print(
                "error: scan-all results failed validation; data "
                "file left unchanged",
                file=sys.stderr,
            )
            return 1
        Path(args.data).write_text(
            json.dumps(data, sort_keys=True) + "\n", encoding="utf-8"
        )
        for summary in summaries:
            if summary["outcome"] == "scanned":
                print(
                    f"{summary['name']}: scanned on {summary['date']}, "
                    f"score {summary['score']} ({summary['grade']})"
                )
            else:
                print(
                    f"{summary['name']}: unreachable on "
                    f"{summary['date']} ({summary['reason']})"
                )
        return 0

    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
