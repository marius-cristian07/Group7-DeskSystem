"""Standalone entry point for the isolated cleaning storage tests."""
import sys
from pathlib import Path


def main():
    import pytest

    return pytest.main([str(Path(__file__).with_name("test_cleaning_storage.py")), "-q"])


if __name__ == "__main__":
    sys.exit(main())
