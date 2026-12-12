"""Keeps `make check` green before real tests exist (pytest exits 5 with zero tests)."""

import swing_edge


def test_package_imports() -> None:
    assert swing_edge is not None
