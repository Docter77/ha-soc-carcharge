"""Build the self-contained HA bundle from the canonical offline core."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "carcharge_core"
target = ROOT / "custom_components/carcharge_observer/core"
target.mkdir(parents=True, exist_ok=True)
for path in source.glob("*.py"):
    dest = target / path.name
    dest.write_bytes(path.read_bytes())
    assert hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(dest.read_bytes()).digest()
print("Core bundle synchronized")
