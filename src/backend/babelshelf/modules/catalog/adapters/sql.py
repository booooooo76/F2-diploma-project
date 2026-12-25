"""Власний каталог у PostgreSQL (схема ``catalog``).

Кожне видання, яке хоч раз повернув пошук, отримує наш ідентифікатор (UUIDv7):
на нього посилатимуться записи бібліотеки, сесії читання й кандидати сканера.
"""

import uuid
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from babelshelf.modules.catalog.domain.genres import BY_CODE
from babelshelf.modules.catalog.domain.model import Edition, EditionCandidate, EditionSource
from babelshelf.shared.database import ModuleDatabase
from babelshelf.shared.ids import uuid7

metadata = sa.MetaData(schema="catalog")

editions = sa.Table(
    "editions",
    metadata,
    sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("isbn13", sa.CHAR(13)),
    sa.Column("title", sa.String(500)),
    sa.Column("authors", pg.ARRAY(sa.Text)),
    sa.Column("language", sa.CHAR(2)),
    sa.Column("page_count", sa.Integer),
    sa.Column("cover_url", sa.Text),
    sa.Column(
        "source",
        pg.ENUM(
            EditionSource,
            name="edition_source",
            schema="catalog",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    ),
    sa.Column("source_id", sa.String(64)),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
)

genres = sa.Table(
    "genres",
    metadata,
    sa.Column("id", sa.SmallInteger, primary_key=True),
    sa.Column("code", sa.String(32)),
)

edition_genres = sa.Table(
    "edition_genres",
    metadata,
    sa.Column("edition_id", pg.UUID(as_uuid=True), primary_key=True),
    sa.Column("genre_id", sa.SmallInteger, primary_key=True),
)

_UPSERT_LOCK = 0x62616265  # довільний сталий номер advisory-блокування запису в каталог


class SqlEditionRepository:
    def __init__(self, database: ModuleDatabase) -> None:
        self._database = database

    async def upsert(self, candidates: Sequence[EditionCandidate]) -> list[Edition]:
        """Повертає збережені видання, а не кандидатів: читач додає до бібліотеки саме те,
        що бачить у результатах пошуку."""
        ids: dict[uuid.UUID, None] = {}  # порядок джерела без повторів
        async with self._database.transaction() as conn:
            # Паралельні пошуки зберігають ті самі видання в різному порядку і без черги
            # взаємно блокували б один одного. Блокування діє до кінця транзакції.
            await conn.execute(sa.select(sa.func.pg_advisory_xact_lock(_UPSERT_LOCK)))
            for candidate in candidates:
                edition_id = await _upsert_one(conn, candidate)
                if edition_id in ids:
                    continue  # той самий ISBN у двох результатах джерела — показуємо раз
                ids[edition_id] = None
                await _link_genres(conn, edition_id, candidate.genres)
            return await _select_many(conn, list(ids))

    async def get(self, edition_id: uuid.UUID) -> Edition | None:
        found = await self.get_many([edition_id])
        return found[0] if found else None

    async def get_many(self, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
        if not edition_ids:
            return []
        async with self._database.transaction() as conn:
            return await _select_many(conn, edition_ids)


async def _select_many(conn: Any, edition_ids: Sequence[uuid.UUID]) -> list[Edition]:
    genre_codes = (
        sa.select(sa.func.coalesce(sa.func.array_agg(genres.c.code), sa.literal([])))
        .select_from(edition_genres.join(genres, genres.c.id == edition_genres.c.genre_id))
        .where(edition_genres.c.edition_id == editions.c.id)
        .scalar_subquery()
    )
    rows = await conn.execute(
        sa.select(editions, genre_codes.label("genres")).where(editions.c.id.in_(edition_ids))
    )
    by_id = {row.id: _row_to_edition(row) for row in rows}
    return [by_id[i] for i in edition_ids if i in by_id]


async def _upsert_one(conn: Any, candidate: EditionCandidate) -> uuid.UUID:
    """Вставити видання або знайти вже наявне.

    ``ON CONFLICT DO NOTHING`` без вказання обмеження спрацьовує на будь-яке
    з двох унікальних: (source, source_id) — той самий запис джерела, або isbn13 —
    та сама книга з іншого джерела. Тоді беремо ідентифікатор наявного рядка.
    """
    inserted = (
        await conn.execute(
            pg.insert(editions)
            .values(
                id=uuid7(),
                isbn13=candidate.isbn13,
                title=candidate.title,
                authors=list(candidate.authors),
                language=candidate.language,
                page_count=candidate.page_count,
                cover_url=candidate.cover_url,
                source=candidate.source,
                source_id=candidate.source_id,
            )
            .on_conflict_do_nothing()
            .returning(editions.c.id)
        )
    ).scalar_one_or_none()
    if inserted is not None:
        return uuid.UUID(str(inserted))

    same_record = sa.and_(
        editions.c.source == candidate.source, editions.c.source_id == candidate.source_id
    )
    condition = (
        sa.or_(same_record, editions.c.isbn13 == candidate.isbn13)
        if candidate.isbn13
        else same_record
    )
    existing = (
        await conn.execute(
            sa.select(editions.c.id, editions.c.source)
            .where(condition)
            .order_by(same_record.desc())  # той самий запис джерела важливіший за збіг ISBN
            .limit(1)
        )
    ).one()
    if (
        candidate.source is EditionSource.GOOGLE_BOOKS
        and existing.source == EditionSource.OPEN_LIBRARY
    ):
        # Open Library описує твір загалом, часто англійською; Google Books — саме це видання.
        await conn.execute(
            sa.update(editions)
            .where(editions.c.id == existing.id)
            .values(
                title=candidate.title,
                authors=list(candidate.authors),
                language=candidate.language,
                page_count=candidate.page_count,
                cover_url=candidate.cover_url,
                source=candidate.source,
                source_id=candidate.source_id,
                updated_at=sa.func.now(),
            )
        )
    return uuid.UUID(str(existing.id))


async def _link_genres(conn: Any, edition_id: uuid.UUID, codes: Sequence[str]) -> None:
    if not codes:
        return
    # Жанри задає перше джерело: інше могло б додати власні й перевищити ліміт у 3 жанри.
    linked = sa.select(edition_genres.c.genre_id).where(edition_genres.c.edition_id == edition_id)
    if (await conn.execute(linked.limit(1))).first() is not None:
        return
    await conn.execute(
        pg.insert(edition_genres)
        .values([{"edition_id": edition_id, "genre_id": BY_CODE[code].id} for code in codes])
        .on_conflict_do_nothing()
    )


def _row_to_edition(row: Any) -> Edition:
    return Edition(
        id=row.id,
        title=row.title,
        authors=tuple(row.authors or ()),
        isbn13=row.isbn13,
        language=row.language.strip() if row.language else None,
        page_count=row.page_count,
        cover_url=row.cover_url,
        genres=tuple(row.genres or ()),
    )
