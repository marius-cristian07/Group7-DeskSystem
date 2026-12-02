"""Fails the build when a layer rule from docs/plan/01-architecture.md is broken."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT.name
WEB_AND_DB = {"fastapi", "starlette", "pydantic", "sqlalchemy", "psycopg", "alembic", "httpx"}


def python_files(layer):
    return sorted((ROOT / layer).rglob("*.py"))


def imported_modules(path):
    package = [PACKAGE, *path.relative_to(ROOT).parts[:-1]]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            yield from (f"{module}.{alias.name}" for alias in node.names)


def inside(module, prefix):
    return module == prefix or module.startswith(prefix + ".")


@pytest.mark.parametrize("path", python_files("Domain"), ids=str)
def test_domain_depends_only_on_itself_and_stdlib(path):
    for module in imported_modules(path):
        top = module.split(".")[0]
        allowed = inside(module, f"{PACKAGE}.Domain") or (
            top in sys.stdlib_module_names and top != "os"
        )
        assert allowed, f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("UI"), ids=str)
def test_ui_never_reaches_data(path):
    for module in imported_modules(path):
        assert not inside(module, f"{PACKAGE}.Data"), f"{path.name} imports {module}"
        assert module.split(".")[0] not in {"sqlalchemy", "psycopg", "alembic", "httpx"}, (
            f"{path.name} imports {module}"
        )
        assert not inside(module, f"{PACKAGE}.main"), f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("Data"), ids=str)
def test_data_never_reaches_ui(path):
    for module in imported_modules(path):
        assert not inside(module, f"{PACKAGE}.UI"), f"{path.name} imports {module}"
        assert module.split(".")[0] not in {"fastapi", "starlette"}, f"{path.name} imports {module}"


@pytest.mark.parametrize("path", python_files("Domain") + python_files("UI"), ids=str)
def test_only_the_engine_moves_desks(path):
    if path.name == "movement_engine.py":
        return
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in {"set_target", "stop_desk"}, f"{path.name} moves a desk"


@pytest.mark.parametrize("path", python_files("Domain"), ids=str)
def test_domain_uses_the_clock_port(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = getattr(node.func.value, "id", getattr(node.func.value, "attr", ""))
            assert not (owner in {"datetime", "date"} and node.func.attr in {"now", "utcnow", "today"}), (
                f"{path.name} reads the system clock"
            )
