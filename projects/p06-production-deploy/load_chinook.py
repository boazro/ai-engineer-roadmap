"""p05 part 2: load the Chinook sample DB into the docker-compose Postgres, then lock it down.

1. Runs Chinook_PostgreSql.sql (creates the `chinook` database with its tables and data).
2. Runs readonly_user.sql (the `api` views and the read-only `chinook_reader` user).

Both run with psql inside the postgres container, as the admin user. Safe to run again:
the Chinook script drops and recreates the database.

Get the SQL file once (~600 KB, git-ignored):
    mkdir -p data/local/chinook && curl -sSfL -o data/local/chinook/Chinook_PostgreSql.sql \
      https://raw.githubusercontent.com/lerocha/chinook-database/master/ChinookDatabase/DataSources/Chinook_PostgreSql.sql

Run:
    make up   # or: docker compose up -d postgres
    uv run --package p06-production-deploy python projects/p06-production-deploy/load_chinook.py
"""

import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")
CHINOOK_SQL = os.path.join(REPO, "data", "local", "chinook", "Chinook_PostgreSql.sql")
READONLY_SQL = os.path.join(HERE, "readonly_user.sql")


def psql(sql_file: str, database: str) -> None:
    """Pipe a SQL file into psql in the postgres container; stop on the first error."""
    with open(sql_file, "rb") as f:
        subprocess.run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "postgres",
                "psql",
                "-q",
                "-U",
                "aie",
                "-d",
                database,
                "-v",
                "ON_ERROR_STOP=1",
            ],
            stdin=f,
            cwd=REPO,
            check=True,
            stdout=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    print("Loading Chinook ...")
    psql(CHINOOK_SQL, "aie")
    print("Creating api views and the chinook_reader user ...")
    psql(READONLY_SQL, "chinook")
    print("Done. The agent connects as: postgresql://chinook_reader:reader@localhost:5432/chinook")
