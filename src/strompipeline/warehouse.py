"""Everything that talks to PostgreSQL."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import structlog
from psycopg import sql

from strompipeline.config import Settings
from strompipeline.sources import Parsed, Target
from strompipeline.window import Window

log = structlog.get_logger()

MIGRATION_LOCK = 7_340_112


@dataclass(frozen=True)
class LoadResult:
    inserted: int
    updated: int


class Warehouse:
    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    @classmethod
    @contextmanager
    def connect(cls, settings: Settings) -> Iterator["Warehouse"]:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            dbname=settings.db_name,
            user=settings.db_user,
            password=settings.db_password.get_secret_value(),
            sslmode=settings.db_sslmode,
            connect_timeout=15,
            application_name="strompipeline",
            autocommit=True,
        ) as connection:
            yield cls(connection)

    @property
    def connection(self) -> psycopg.Connection:
        return self._connection

    def migrate(self, sql_dir: Path) -> list[str]:
        """Apply all SQL files that have not been applied yet, in the order of their names."""
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute("select pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
            cursor.execute(
                "create table if not exists public.schema_migrations ("
                "name text primary key, applied_at timestamptz not null default now())"
            )
            cursor.execute("select name from public.schema_migrations")
            done = {name for (name,) in cursor.fetchall()}
            pending = [path for path in sorted(sql_dir.glob("*.sql")) if path.name not in done]
            for path in pending:
                cursor.execute(path.read_bytes())
                cursor.execute(
                    "insert into public.schema_migrations (name) values (%s)", (path.name,)
                )
        return [path.name for path in pending]

    def start_run(self, command: str, window: Window | None) -> UUID:
        run_id = uuid4()
        self._connection.execute(
            "insert into ops.pipeline_runs (run_id, command, window_start, window_end, status) "
            "values (%s, %s, %s, %s, 'running')",
            (run_id, command, window and window.start, window and window.end),
        )
        return run_id

    def finish_run(self, run_id: UUID, error: str | None = None) -> None:
        self._connection.execute(
            "update ops.pipeline_runs "
            "set status = %s, finished_at = clock_timestamp(), error = %s where run_id = %s",
            ("failed" if error else "success", error, run_id),
        )

    def load(
        self, run_id: UUID, source: str, landing_uri: str, target: Target, parsed: Parsed
    ) -> LoadResult:
        """Upsert the rows and record the counts, both in one transaction.

        Rows whose values did not change stay untouched. Their load time therefore keeps telling
        when the value really changed, which the incremental dbt model relies on.
        """
        table = sql.Identifier(*target.table.split("."))
        columns = [sql.Identifier(name) for name in (*target.keys, *target.values)]
        values = [sql.Identifier(name) for name in target.values]
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute(
                sql.SQL(
                    "create temporary table incoming on commit drop as "
                    "select {columns} from {table} with no data"
                ).format(columns=sql.SQL(", ").join(columns), table=table)
            )
            with cursor.copy(
                sql.SQL("copy incoming ({columns}) from stdin").format(
                    columns=sql.SQL(", ").join(columns)
                )
            ) as copy:
                for row in parsed.rows:
                    copy.write_row(row)
            cursor.execute(
                sql.SQL(
                    "with changed as ("
                    " insert into {table} as current ({columns}, run_id)"
                    " select {columns}, {run_id} from incoming"
                    " on conflict ({keys}) do update"
                    " set ({values}, run_id, loaded_at)"
                    "   = row({excluded}, excluded.run_id, clock_timestamp())"
                    " where ({stored}) is distinct from ({excluded})"
                    " returning (xmax = 0) as is_new)"
                    " select count(*) filter (where is_new), count(*) filter (where not is_new)"
                    " from changed"
                ).format(
                    table=table,
                    columns=sql.SQL(", ").join(columns),
                    keys=sql.SQL(", ").join(sql.Identifier(name) for name in target.keys),
                    values=sql.SQL(", ").join(values),
                    excluded=sql.SQL(", ").join(sql.SQL("excluded.{}").format(v) for v in values),
                    stored=sql.SQL(", ").join(sql.SQL("current.{}").format(v) for v in values),
                    run_id=sql.Literal(run_id),
                )
            )
            inserted, updated = cursor.fetchone() or (0, 0)
            cursor.execute(
                "insert into ops.load_audit (run_id, source, landing_uri, rows_received,"
                " rows_missing, rows_inserted, rows_updated)"
                " values (%s, %s, %s, %s, %s, %s, %s)",
                (run_id, source, landing_uri, len(parsed.rows), parsed.missing, inserted, updated),
            )
        return LoadResult(inserted, updated)
