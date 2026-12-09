"""Криптографічні адаптери: хеш паролів Argon2id і access-токени JWT ES256."""

import base64
import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from babelshelf.modules.identity.application.ports import AccessClaims
from babelshelf.modules.identity.domain.errors import InvalidAccessTokenError
from babelshelf.modules.identity.domain.model import Role, User

logger = logging.getLogger("babelshelf.identity")


class Argon2PasswordHasher:
    """Argon2id з параметрами SRS-NFR-SEC-02: m = 19 МіБ, t = 2, p = 1, сіль 16 байтів.

    Результат зберігається у форматі PHC, наприклад
    ``$argon2id$v=19$m=19456,t=2,p=1$<сіль>$<хеш>``: параметри записані в самому
    рядку, тому після їх зміни старі хеші розпізнаються і перераховуються при вході.
    """

    def __init__(self) -> None:
        self._hasher = Argon2Hasher(time_cost=2, memory_cost=19 * 1024, parallelism=1, salt_len=16)
        self._dummy_hash = self._hasher.hash("dummy password for timing equalization")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)

    def verify_dummy(self, password: str) -> None:
        self.verify(self._dummy_hash, password)


ISSUER = "babelshelf"
AUDIENCE = "babelshelf-api"
ALGORITHM = "ES256"


def _key_id(public_key: ec.EllipticCurvePublicKey) -> str:
    """Ідентифікатор ключа ``kid``: відбиток відкритого ключа.

    Коли ключ підпису змінять, токени зі старим ``kid`` можна буде перевіряти
    старим відкритим ключем, доки не мине їхній строк дії.
    """
    der = public_key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()[:12]).decode().rstrip("=")


def load_or_generate_signing_key(
    key_file: Path | None, allow_ephemeral: bool
) -> ec.EllipticCurvePrivateKey:
    """Ключ підпису з файлу (Docker secret) або тимчасовий — лише для розробки й тестів."""
    if key_file is not None:
        key = serialization.load_pem_private_key(key_file.read_bytes(), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
            raise ValueError("JWT signing key must be an EC P-256 private key")
        return key
    if not allow_ephemeral:
        raise RuntimeError("BABELSHELF_JWT_PRIVATE_KEY_FILE is required in production")
    logger.warning("JWT signing key is ephemeral: access tokens become invalid on restart")
    return ec.generate_private_key(ec.SECP256R1())


class JwtAccessTokenCodec:
    """Access-токен JWT (SRS-NFR-SEC-03, підрозділ 2.4.2).

    Підпис ES256 (ECDSA P-256 + SHA-256): підписує лише сервер закритим ключем.
    Під час перевірки дозволено тільки ES256 — це блокує підробку через
    ``alg: none`` і підміну алгоритму на HS256.
    """

    ttl_s = 15 * 60
    leeway_s = 30

    def __init__(self, private_key: ec.EllipticCurvePrivateKey) -> None:
        self._private_key = private_key
        self._public_key = private_key.public_key()
        self._kid = _key_id(self._public_key)

    def issue(self, user: User) -> str:
        now = datetime.now(UTC)
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(user.id),
            "role": user.role.value,
            "iat": now,
            "exp": now + timedelta(seconds=self.ttl_s),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(
            claims, self._private_key, algorithm=ALGORITHM, headers={"kid": self._kid}
        )

    def decode(self, token: str) -> AccessClaims:
        try:
            claims = jwt.decode(
                token,
                self._public_key,
                algorithms=[ALGORITHM],
                audience=AUDIENCE,
                issuer=ISSUER,
                leeway=self.leeway_s,
                options={"require": ["iss", "aud", "sub", "role", "iat", "exp", "jti"]},
            )
            return AccessClaims(user_id=uuid.UUID(claims["sub"]), role=Role(claims["role"]))
        except (jwt.InvalidTokenError, ValueError, KeyError):
            raise InvalidAccessTokenError from None
