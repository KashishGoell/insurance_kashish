"""python -m agent_service.evals.run_offline  -> exit 1 if any harness scenario fails."""
import sys

from .cases import CASES, run_case


def main() -> int:
    failed = 0
    for case in CASES:
        try:
            failures = run_case(case)
        except Exception as exc:  # noqa: BLE001 - report crashes as failures, keep going
            failures = [f"crashed: {exc!r}"]
        status = "PASS" if not failures else "FAIL"
        print(f"{status}  {case.name}")
        for f in failures:
            print(f"      - {f}")
        failed += bool(failures)
    print(f"\n{len(CASES) - failed}/{len(CASES)} harness evals passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
