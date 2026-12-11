"""Import saved diagnostic exports locally; no network or device commands."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.session_archive import SessionArchive, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("exports", nargs="*", type=Path)
    args = parser.parse_args()
    archive = SessionArchive(args.archive)
    for path in args.exports:
        archive.ingest(json.loads(path.read_text(encoding="utf-8-sig")))
    print(json.dumps(summarize(args.archive), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
