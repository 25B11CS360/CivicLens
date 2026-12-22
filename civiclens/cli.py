"""Command line interface: build, status and serve."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__


def _cmd_build(args: argparse.Namespace) -> int:
    from .pipeline import DataIntegrator
    try:
        integrator = DataIntegrator.from_config(
            root=args.root,
            config_dir=args.config_dir,
            sources_path=args.sources,
            today=None,
        )
        run = integrator.run(only=args.only, include_disabled=args.include_disabled, write=True)
    except Exception as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return 2

    print(f"CivicLens build {run.run_id}")
    print(f"Finished: {run.finished_at}  |  duration: {run.summary['duration_seconds']}s")
    print("")
    header = f"{'Dataset':<24} {'Status':<8} {'Raw':>6} {'Clean':>6} {'Dup':>5} {'Reject':>6} {'Complete':>9} {'Source date':<12} {'Freshness':<10}"
    print(header)
    print("-" * len(header))
    for result in run.datasets:
        d = result.dataset
        print(
            f"{d['dataset_id'][:24]:<24} {d['status']:<8} {d['raw_count']:>6} {d['clean_count']:>6} "
            f"{d['duplicates_removed']:>5} {d['rejected_count']:>6} {d['completeness_pct']:>8.2f}% "
            f"{(d['source_updated_at'] or 'not supplied'):<12} {d['freshness_status']:<10}"
        )
        if d["error"]:
            print(f"  ERROR: {d['error']}")
    s = run.summary
    print("-" * len(header))
    print(
        f"TOTAL records={s['clean_records']}  datasets_ready={s['datasets_ready']}/{s['datasets_total']}  "
        f"duplicates_removed={s['duplicates_removed']}  rejected={s['rejected_records']}  "
        f"mean_completeness={s['mean_completeness_pct']}%"
    )
    print(f"Database: {run.db_path}")
    print(f"Exports : {run.export_dir}")
    if not args.quiet:
        for result in run.datasets:
            for warning in result.dataset["warnings"]:
                print(f"  warning [{result.dataset['dataset_id']}]: {warning}")
    if not run.ok:
        print("One or more sources did not produce clean records. See table above.", file=sys.stderr)
        return 1
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    from .store import CivicLensStore
    db_path = Path(args.db) if args.db else Path(args.root).resolve() / "data" / "processed" / "civiclens.db"
    try:
        overview = CivicLensStore(db_path).overview()
    except Exception as exc:
        print(f"STATUS FAILED: {exc}", file=sys.stderr)
        return 2
    k = overview["kpis"]
    print(f"CivicLens data status  |  run {overview['run']['run_id']}  |  finished {overview['run']['finished_at']}")
    print(f"Records: {k['records']}  |  Datasets ready: {k['datasets_ready']}/{k['datasets_total']}  |  "
          f"Departments: {k['departments']}  |  Locations: {k['locations']}  |  "
          f"Mean completeness: {k['mean_completeness_pct']}%")
    print(f"Duplicates removed: {k['duplicates_removed']}  |  Quarantined: {k['rejected_records']}  |  "
          f"Missing source dates: {k['missing_source_dates']}  |  Freshness: {overview['freshness']}")
    for dataset in overview["datasets"]:
        print(f"  - {dataset['dataset_id']}: {dataset['clean_count']} records, "
              f"{dataset['completeness_pct']}% complete, status={dataset['status']}, "
              f"freshness={dataset['freshness_status']}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn
    if args.db:
        os.environ["CIVICLENS_DB"] = str(Path(args.db).resolve())
    print(f"CivicLens console: http://{args.host}:{args.port}  |  API docs: http://{args.host}:{args.port}/docs")
    uvicorn.run("app:app", host=args.host, port=args.port, reload=args.reload, log_level="info")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="civiclens", description="CivicLens unified data collection and integration module")
    parser.add_argument("--version", action="version", version=f"civiclens {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="Import, clean, standardise, link and export all enabled sources")
    build.add_argument("--root", default=".", help="Project root directory (default: current directory)")
    build.add_argument("--config-dir", default="config", help="Configuration directory relative to root")
    build.add_argument("--sources", default=None, help="Alternative sources JSON (relative to root or absolute)")
    build.add_argument("--only", nargs="+", metavar="DATASET_ID", help="Process only these dataset IDs")
    build.add_argument("--include-disabled", action="store_true", help="Also process sources marked enabled=false")
    build.add_argument("--quiet", action="store_true", help="Hide per-source warnings")
    build.set_defaults(func=_cmd_build)

    status = sub.add_parser("status", help="Show the latest build stored in SQLite")
    status.add_argument("--root", default=".")
    status.add_argument("--db", default=None, help="Path to civiclens.db")
    status.set_defaults(func=_cmd_status)

    serve = sub.add_parser("serve", help="Start the REST API and console UI")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.add_argument("--db", default=None, help="Path to civiclens.db (default: data/processed/civiclens.db)")
    serve.set_defaults(func=_cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
