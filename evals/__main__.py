import sys

from evals.harness import main

if __name__ == "__main__":
    results = main(sys.argv[1:])
    sys.exit(1 if any(r["status"] == "fail" and r["severity"] == "critical" for r in results) else 0)
