"""Import structured program data and run the ministry compliance check.

Examples (Windows PowerShell: set ``$env:PYTHONIOENCODING='utf-8'`` first):

    # 1) create tables + import a program and its four data files
    python scripts/import_compliance.py --init \
        --program data/compliance/program.csv \
        --courses data/compliance/courses.csv \
        --instructors data/compliance/instructors.csv \
        --students data/compliance/students.csv \
        --evaluate

    # 2) import more rows into an existing program and re-evaluate
    python scripts/import_compliance.py --program-id 3 \
        --students data/compliance/students_2026.csv --evaluate

    # 3) train the advisory model (synthetic rules, or your own labelled CSV)
    python scripts/import_compliance.py --train --samples 4000
    python scripts/import_compliance.py --train-csv training.csv

    # 4) list programs
    python scripts/import_compliance.py --list
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.compliance import service  # noqa: E402
from backend.compliance.importers import find_program, import_file  # noqa: E402
from backend.compliance.requirements import ensure_default_requirements  # noqa: E402
from backend.database.init_db import init_db  # noqa: E402
from backend.database.models import Program  # noqa: E402
from backend.database.session import make_session  # noqa: E402
from backend.ml import compliance_model  # noqa: E402


def _print_report(label: str, report: dict) -> None:
    print(
        f"[{label}] created={report['created']} updated={report['updated']} "
        f"skipped={report['skipped']}"
    )
    for error in report.get("errors", []):
        print(f"  ! {error}")


def _resolve_program_id(db, args) -> int | None:
    if args.program_id:
        return args.program_id
    if args.program:
        program = find_program(db, args.program)
        return program.id if program else None
    programs = list(db.query(Program).order_by(Program.id))
    if len(programs) == 1:
        return programs[0].id
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import structured program data + check ministry compliance.")
    parser.add_argument("--init", action="store_true", help="create missing database tables first")
    parser.add_argument("--program", help="program CSV/XLSX (name, code, duration, credit hours...)")
    parser.add_argument("--courses", help="courses CSV/XLSX")
    parser.add_argument("--instructors", help="teaching staff CSV/XLSX")
    parser.add_argument("--students", help="student cohorts CSV/XLSX")
    parser.add_argument("--program-id", type=int, help="target program id for courses/instructors/students")
    parser.add_argument("--created-by", type=int, default=None, help="user id recorded as the importer")
    parser.add_argument("--list", action="store_true", help="list programs and exit")
    parser.add_argument("--evaluate", action="store_true", help="run the compliance check and print a report")
    parser.add_argument("--lang", choices=("ar", "en"), default="ar", help="report language (default: ar)")
    parser.add_argument("--train", action="store_true", help="(re)train the advisory model on synthetic rule data")
    parser.add_argument("--train-csv", help="labelled training CSV (see README for the feature columns)")
    parser.add_argument("--samples", type=int, default=4000, help="synthetic training rows (default 4000)")
    parser.add_argument("--json", action="store_true", help="print the evaluation as JSON instead of text")
    args = parser.parse_args(argv)

    if args.init:
        init_db()

    db = make_session()
    try:
        if args.list and not any([args.program, args.courses, args.instructors, args.students, args.train, args.train_csv]):
            programs = list(db.query(Program).order_by(Program.id.desc()))
            if not programs:
                print("No programs yet. Import one with --program data/compliance/program.csv")
                return 0
            for program in programs:
                print(
                    f"#{program.id}  {program.code or '-'}  {program.name}  "
                    f"({program.duration_years:g} years, {program.total_credit_hours:g} credits)"
                )
            return 0

        if args.program:
            _print_report("program", import_file(db, args.program, "program", created_by=args.created_by))

        program_id = None
        if any([args.courses, args.instructors, args.students]):
            program_id = _resolve_program_id(db, args)
            if program_id is None:
                print(
                    "Could not determine the target program. Pass --program-id (see --list).",
                    file=sys.stderr,
                )
                return 2

        if args.courses:
            _print_report("courses", import_file(db, args.courses, "courses", program_id=program_id, created_by=args.created_by))
        if args.instructors:
            _print_report(
                "instructors",
                import_file(db, args.instructors, "instructors", program_id=program_id, created_by=args.created_by),
            )
        if args.students:
            _print_report("students", import_file(db, args.students, "students", program_id=program_id, created_by=args.created_by))

        ensure_default_requirements(db)

        if args.evaluate:
            if program_id is None:
                if args.program:
                    resolved = find_program(db, args.program)
                    program_id = resolved.id if resolved else None
                elif args.program_id:
                    program_id = args.program_id
            if program_id is None:
                print("Nothing to evaluate: pass --program-id.", file=sys.stderr)
                return 2
            evaluation = service.evaluate_program(
                db,
                program_id,
                settings=None,
                train_model_if_missing=False,
                persist=True,
            )
            if args.json:
                print(json.dumps(evaluation, ensure_ascii=False, indent=2, default=str))
            else:
                print()
                print(service.format_answer(evaluation, metric=None, language=args.lang))

        if args.train_csv:
            payload = compliance_model.train_from_csv(args.train_csv, source=f"csv:{Path(args.train_csv).name}")
            print("Trained model:", json.dumps(payload["metadata"], ensure_ascii=False, indent=2))
        elif args.train:
            requirements = service.active_requirements(db)
            payload = compliance_model.ensure_model(
                [
                    {
                        "metric": r.metric,
                        "operator": r.operator,
                        "threshold": r.threshold,
                        "threshold_max": r.threshold_max,
                    }
                    for r in requirements
                ],
                samples=max(200, min(args.samples, 20000)),
                force=True,
            )
            print("Trained model:", json.dumps(payload["metadata"], ensure_ascii=False, indent=2))

        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
