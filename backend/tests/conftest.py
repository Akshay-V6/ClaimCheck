import os
import tempfile
from pathlib import Path

import pytest

os.environ["CLAIMCHECK_DB"] = str(Path(tempfile.mkdtemp()) / "test.db")
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


@pytest.fixture
def example_files() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in EXAMPLES.iterdir()}
