import logging
import re
from urllib.parse import unquote, urlparse

import pandas as pd
import pymysql

from .base import BaseConnector

logger = logging.getLogger(__name__)

# Word-boundary matched so a tab/newline before a keyword (whitespace SQL
# treats identically to a space) can't slip past a literal " KEYWORD "
# substring check, and so a column named e.g. "updated_at" is never a false
# positive. This is defense in depth, not the primary control — connect()
# also puts the session itself into read-only mode, which the database
# enforces regardless of what this regex does or doesn't catch.
_BLOCKED_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|EXEC|EXECUTE|CALL)\b"
)


class MySQLConnector(BaseConnector):
    def __init__(self):
        self.connection = None
        self.cursor = None

    def _mask_credentials(self, connection_string: str) -> str:
        """Mask credentials in connection string for logging."""
        # Mask password in connection string
        # The password may contain '@' or ':' (it is URL-encoded by well-behaved tools, but not all),
        # so mask everything between "user:" and the LAST '@' before the path.
        masked = re.sub(r"(password=)[^&\s]+", r"\1****", connection_string, flags=re.IGNORECASE)
        return re.sub(r"(://[^:/@\s]*:)[^/\s]*(@)", r"\1****\2", masked)

    def connect(self, connection_string: str) -> None:
        """
        Accepts connection strings like:
        mysql://user:password@host:3306/dbname
        """
        # Log connection without credentials
        logger.info(f"Connecting to MySQL: {self._mask_credentials(connection_string)}")

        parsed = urlparse(connection_string)
        # urlparse does not percent-decode the userinfo component, so a
        # password containing '@', ':' or '/' — encoded by any tool that
        # builds this URL correctly — would otherwise reach pymysql still
        # percent-escaped and fail to authenticate.
        self.connection = pymysql.connect(
            host=parsed.hostname,
            user=unquote(parsed.username) if parsed.username else parsed.username,
            password=unquote(parsed.password) if parsed.password else parsed.password,
            database=parsed.path[1:],
            port=parsed.port or 3306,
        )
        self.cursor = self.connection.cursor()
        # Primary safety control: the database itself rejects any write for
        # the life of this connection, regardless of what the query-text
        # keyword check below does or doesn't catch.
        self.cursor.execute("SET SESSION TRANSACTION READ ONLY")

    def get_schema(self) -> dict:
        query = """
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = DATABASE()
        ORDER BY table_name, ordinal_position
        """
        self.cursor.execute(query)
        rows = self.cursor.fetchall()

        schema: dict[str, list[dict[str, str]]] = {}
        for table, column, dtype in rows:
            if table not in schema:
                schema[table] = []
            schema[table].append({"name": column, "type": dtype})

        return schema

    def execute_query(self, sql: str) -> pd.DataFrame:
        # Also check for semicolons (potential for multiple statements)
        if ";" in sql:
            raise ValueError("Multiple statements are not permitted")

        match = _BLOCKED_KEYWORDS.search(sql.upper())
        if match:
            raise ValueError(
                f"Keyword '{match.group()}' is not permitted. Only SELECT queries are allowed."
            )

        return pd.read_sql_query(sql, self.connection)

    def test_connection(self) -> bool:
        try:
            self.cursor.execute("SELECT 1")
            return True
        except Exception:
            return False

    def disconnect(self) -> None:
        if self.cursor:
            self.cursor.close()
        if self.connection:
            self.connection.close()
