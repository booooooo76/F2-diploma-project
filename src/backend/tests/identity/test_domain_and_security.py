"""Модульні тести identity без бази даних і мережі: правила, Argon2id, JWT, UUIDv7."""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from babelshelf.modules.identity.adapters.security import (
    AUDIENCE,
    ISSUER,
    Argon2PasswordHasher,
    JwtAccessTokenCodec,
)
from babelshelf.modules.identity.domain.errors import (
    InvalidAccessTokenError,
    InvalidTimezoneError,
    WeakPasswordError,
)
from babelshelf.modules.identity.domain.model import Role, Tone, User
from babelshelf.modules.identity.domain.policies import check_password, check_timezone
from babelshelf.shared.ids import uuid7

COMPROMISED = frozenset({"password1234"})


# --- SRS-NFR-SEC-01: політика паролів ----------------------------------------------------


@pytest.mark.parametrize("password", ["a" * 11, "a" * 129, ""])
def test_password_length_outside_12_to_128_is_rejected(password: str) -> None:
    with pytest.raises(WeakPasswordError):
        check_password(password, COMPROMISED)


def test_compromised_password_is_rejected_case_insensitively() -> None:
    with pytest.raises(WeakPasswordError):
        check_password("PassWord1234", COMPROMISED)


def test_long_unique_passphrase_is_accepted() -> None:
    check_password("корінці на полиці 2026", COMPROMISED)


@pytest.mark.parametrize("name", ["Europe", "America/Argentina", "", "../etc/passwd", "Factory"])
def test_timezone_group_or_path_is_rejected(name: str) -> None:
    with pytest.raises(InvalidTimezoneError):
        check_timezone(name)


def test_timezone_must_be_iana_identifier() -> None:
    check_timezone("Europe/Kyiv")
    with pytest.raises(InvalidTimezoneError):
        check_timezone("Kyiv/Ukraine")


# --- SRS-NFR-SEC-02: Argon2id ------------------------------------------------------------


def test_argon2_hash_uses_required_parameters_and_verifies() -> None:
    hasher = Argon2PasswordHasher()
    stored = hasher.hash("correct horse battery staple")

    assert stored.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert hasher.verify(stored, "correct horse battery staple")
    assert not hasher.verify(stored, "wrong password value")
    assert not hasher.verify("not a hash", "anything at all")


def test_hash_with_old_parameters_needs_rehash() -> None:
    from argon2 import PasswordHasher

    old = PasswordHasher(time_cost=1, memory_cost=8 * 1024, parallelism=1).hash("x" * 12)

    assert Argon2PasswordHasher().needs_rehash(old)


# --- SRS-NFR-SEC-03: access-токен JWT ES256 ----------------------------------------------


def _user() -> User:
    return User(
        id=uuid7(),
        email="reader@example.com",
        password_hash="-",
        role=Role.READER,
        tone=Tone.CLASSIC,
        timezone="Europe/Kyiv",
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def codec() -> JwtAccessTokenCodec:
    return JwtAccessTokenCodec(ec.generate_private_key(ec.SECP256R1()))


def test_token_roundtrip_carries_user_and_role(codec: JwtAccessTokenCodec) -> None:
    user = _user()

    claims = codec.decode(codec.issue(user))

    assert claims.user_id == user.id
    assert claims.role is Role.READER


def test_token_header_has_es256_and_key_id(codec: JwtAccessTokenCodec) -> None:
    header = jwt.get_unverified_header(codec.issue(_user()))

    assert header["alg"] == "ES256"
    assert header["kid"]


def test_token_signed_by_other_key_is_rejected(codec: JwtAccessTokenCodec) -> None:
    other = JwtAccessTokenCodec(ec.generate_private_key(ec.SECP256R1()))

    with pytest.raises(InvalidAccessTokenError):
        codec.decode(other.issue(_user()))


def test_expired_token_is_rejected(codec: JwtAccessTokenCodec) -> None:
    key = codec._private_key
    past = datetime.now(UTC) - timedelta(hours=1)
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(uuid.uuid4()),
            "role": "reader",
            "iat": past,
            "exp": past + timedelta(minutes=15),
            "jti": "x",
        },
        key,
        algorithm="ES256",
    )

    with pytest.raises(InvalidAccessTokenError):
        codec.decode(token)


def _b64(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def test_alg_none_token_is_rejected(codec: JwtAccessTokenCodec) -> None:
    payload = jwt.decode(codec.issue(_user()), options={"verify_signature": False})
    forged = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(payload)}."

    with pytest.raises(InvalidAccessTokenError):
        codec.decode(forged)


def test_hs256_with_public_key_as_secret_is_rejected(codec: JwtAccessTokenCodec) -> None:
    """Класична атака «algorithm confusion»: підписати HS256 відкритим ключем."""
    public_pem = codec._public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    payload = jwt.decode(codec.issue(_user()), options={"verify_signature": False})
    payload["role"] = "admin"
    header = _b64({"alg": "HS256", "typ": "JWT"})
    body = _b64(payload)
    import hashlib
    import hmac

    signature = hmac.new(public_pem, f"{header}.{body}".encode(), hashlib.sha256).digest()
    forged = f"{header}.{body}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"

    with pytest.raises(InvalidAccessTokenError):
        codec.decode(forged)


# --- UUIDv7 ------------------------------------------------------------------------------


def test_uuid7_has_version_7_and_grows_with_time() -> None:
    first = uuid7()
    later = [uuid7() for _ in range(50)]

    assert first.version == 7
    assert first.variant == uuid.RFC_4122
    assert all(first.int >> 80 <= value.int >> 80 for value in later)


# --- Список скомпрометованих паролів -----------------------------------------------------


def test_bundled_compromised_list_is_loaded_by_default() -> None:
    from babelshelf.modules.identity.adapters.compromised import (
        BUILTIN,
        load_compromised_passwords,
    )

    passwords = load_compromised_passwords()

    assert len(passwords) > 1000
    assert BUILTIN <= passwords
    assert "startfinding" in passwords
    assert all(len(p) >= 12 for p in passwords)
    with pytest.raises(WeakPasswordError):
        check_password("StartFinding", passwords)
