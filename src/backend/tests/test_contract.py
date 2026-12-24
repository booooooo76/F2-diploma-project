"""SRS-NFR-OPS-04: реалізовані операції збігаються з контрактом docs/api/openapi.yaml."""

import re
from typing import Any

from babelshelf.config import Settings
from babelshelf.main import create_app
from tests.contract import PREFIX, SPEC, resolve

METHODS = {"get", "post", "put", "patch", "delete"}


def _operations(spec: dict[str, Any], prefix: str = "") -> dict[str, tuple[str, str, set[str]]]:
    """operationId → метод, шлях без імен параметрів, імена параметрів запиту й заголовків."""
    return {
        operation["operationId"]: (
            method,
            re.sub(r"\{[^}]+\}", "{}", path.removeprefix(prefix)),
            {
                parameter["name"].lower()
                for parameter in map(resolve, operation.get("parameters", []))
                if parameter["in"] in ("query", "header")
            },
        )
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


def test_implemented_operations_match_contract(settings: Settings) -> None:
    contract = _operations(SPEC)
    implemented = _operations(create_app(settings).openapi(), PREFIX)

    assert implemented
    assert implemented == {name: contract.get(name) for name in implemented}
