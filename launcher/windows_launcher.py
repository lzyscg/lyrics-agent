"""Entry point used by the three non-interpreting Windows CMD wrappers."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from launcher.process_control import PortableController


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pi Swimlane Lite portable launcher")
    parser.add_argument("command", choices=("start", "stop", "configure"))
    parser.add_argument("--provider")
    parser.add_argument("--model")
    arguments = parser.parse_args(argv)
    controller = PortableController(Path(__file__).resolve().parents[1])
    try:
        if arguments.command == "start":
            result = controller.start()
        elif arguments.command == "stop":
            result = controller.stop()
        else:
            controller.configure(provider=arguments.provider, model=arguments.model)
            result = {"status": "configured_restart_required"}
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
