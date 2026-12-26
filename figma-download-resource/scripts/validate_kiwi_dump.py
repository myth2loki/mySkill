#!/usr/bin/env python3
import json
import sys
from pathlib import Path


def fail(message: str) -> None:
    print(f"figma-kiwi validation failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    dump_dir = Path(sys.argv[1])
    node_id = sys.argv[2].replace(":", "-")

    coverage_path = dump_dir / "coverage.json"
    scene_path = dump_dir / "scenegraph.json"
    if not coverage_path.exists() or not scene_path.exists():
        fail("missing coverage.json or scenegraph.json")

    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    if coverage.get("status") != "PASS":
        fail(f"coverage status is {coverage.get('status')!r}")

    scene = json.loads(scene_path.read_text(encoding="utf-8"))
    if not isinstance(scene, list) or not scene:
        fail("empty scenegraph")

    normalized = node_id.lower()
    matches = []
    for node in scene:
        guid = node.get("guid", {})
        current = f"{guid.get('sessionID')}-{guid.get('localID')}".lower()
        if current == normalized:
            matches.append(node)

    if len(matches) != 1:
        fail(f"expected one target node {node_id}, found {len(matches)}")
    if matches[0].get("visible") is False:
        fail(f"target node {node_id} is hidden")

    print(f"figma-kiwi validation: PASS ({node_id})")


if __name__ == "__main__":
    main()
