from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
REAL_NOTES = Path(__file__).parent.parent / "notes"


@pytest.fixture
def fixture():
    def _get(name: str) -> Path:
        return FIXTURES / name

    return _get
