"""p05 part 4: the AST layer. Check the model's SQL before it reaches the DB.

sqlglot parses the SQL into a tree (AST), and we check the tree, not the text. A regex that
looks for "DROP" misses `dRoP`, comments, or a DELETE hidden inside a WITH; the tree doesn't.

Rules:
1. Exactly one statement.            Stops: "SELECT 1; DROP TABLE album"
2. Only a read query (SELECT/UNION). Stops: DELETE, UPDATE, DROP, ... also nested in a WITH
3. Only allowed tables.              Stops: reading employee, public.*, pg_catalog.*
4. No dangerous functions.           Stops: pg_sleep, pg_read_file, dblink, set_config, ...
5. LIMIT at most MAX_LIMIT.          Stops: a query that returns a million rows

validate_sql() returns the safe SQL (with the LIMIT added) or raises GuardError.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

# The api views from readonly_user.sql. employee is not here.
ALLOWED_TABLES = {
    "artist", "album", "track", "genre", "media_type",
    "playlist", "playlist_track", "invoice", "invoice_line", "customer",
}  # fmt: skip
MAX_LIMIT = 100

# Nodes that write, change the schema, lock rows, or run other commands.
FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge,
    exp.Create, exp.Drop, exp.Alter, exp.TruncateTable,
    exp.Command,  # anything sqlglot can't parse into a known statement (GRANT, COPY, SET...)
    exp.Into,  # SELECT ... INTO new_table creates a table
    exp.Lock,  # SELECT ... FOR UPDATE locks rows
)  # fmt: skip
# Postgres functions that sleep, read files, reach other servers or change settings.
FORBIDDEN_FUNCTION_PREFIXES = ("pg_", "dblink", "lo_", "set_config", "current_setting", "query_to_")


class GuardError(ValueError):
    """The SQL broke a rule. The message says which, so the agent can fix its question."""


def function_name(node: exp.Func) -> str:
    # Unknown functions (pg_sleep) are Anonymous with the name in .name; known ones have a class.
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def validate_sql(sql: str) -> str:
    # 1. Parse. Bad SQL is rejected here, before the DB sees it.
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (ParseError, TokenError) as e:
        raise GuardError(f"could not parse the SQL: {e}") from e
    if len(statements) != 1:
        raise GuardError(f"exactly one statement allowed, got {len(statements)}")
    tree = statements[0]

    # 2. The top must be a read query, and no write may hide anywhere inside it.
    if not isinstance(tree, exp.Query):
        raise GuardError(f"only SELECT queries allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise GuardError(f"{node.key.upper()} is not allowed")

    # 3. Tables. Names defined by WITH (CTEs) are fine; they aren't real tables.
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name, schema = table.name.lower(), table.db.lower()
        if schema not in ("", "api") or table.catalog:
            raise GuardError(f"schema '{schema}' is not allowed")
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise GuardError(f"table '{name}' is not allowed")

    # 4. Functions.
    for func in tree.find_all(exp.Func):
        name = function_name(func)
        if name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
            raise GuardError(f"function '{name}' is not allowed")

    # 5. LIMIT: add one if missing, lower it if too big.
    limit = tree.args.get("limit")
    value = limit.expression if limit else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= MAX_LIMIT):
        tree = tree.limit(MAX_LIMIT)  # replaces any existing LIMIT

    # comments=False: nothing travels to the DB hidden in a /* comment */.
    return tree.sql(dialect="postgres", comments=False)
