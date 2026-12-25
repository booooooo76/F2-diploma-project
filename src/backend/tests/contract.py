"""Звірка відповідей з первинним контрактом docs/api/openapi.yaml (SRS-NFR-OPS-04).

Клієнт інтеграційних тестів викликає ``check_response`` для кожної відповіді, тому
контракт перевіряється всіма тестами API без окремих сценаріїв.
"""

import re
from pathlib import Path
from typing import Any

import httpx2
import yaml
from jsonschema import Draft202012Validator, FormatChecker

SPEC: dict[str, Any] = yaml.safe_load(
    (Path(__file__).parents[3] / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8")
)
PREFIX = "/api/v1"


def resolve(node: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        target: Any = SPEC
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def find_operation(method: str, path: str) -> dict[str, Any] | None:
    """Операція контракту; шляхи без параметрів мають перевагу над шаблонами."""
    for template in sorted(SPEC["paths"], key=lambda p: p.count("{")):
        pattern = re.sub(r"\{[^}]+\}", "[^/]+", template)
        if re.fullmatch(pattern, path):
            operation: dict[str, Any] | None = SPEC["paths"][template].get(method.lower())
            return operation
    return None


def check_response(response: httpx2.Response) -> None:
    request = response.request
    operation = find_operation(request.method, request.url.path.removeprefix(PREFIX))
    if operation is None:
        return  # маршрут поза контрактом: тести 404 і 405
    where = f"{operation['operationId']} {response.status_code}"
    declared = operation["responses"].get(str(response.status_code))
    assert declared is not None, f"{where}: код відповіді не описано в контракті"
    declared = resolve(declared)
    if "Retry-After" in declared.get("headers", {}) and response.status_code >= 400:
        assert "retry-after" in response.headers, f"{where}: немає заголовка Retry-After"
    content = declared.get("content")
    response.read()
    if not content:
        assert not response.content, f"{where}: контракт не передбачає тіла"
        return
    media_type = response.headers["content-type"].split(";")[0]
    assert media_type in content, f"{where}: тип {media_type} не описано в контракті"
    schema = {**content[media_type]["schema"], "components": SPEC["components"]}
    errors = [
        f"{error.json_path}: {error.message}"
        for error in Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(
            response.json()
        )
    ]
    assert not errors, f"{where}: {errors}"
