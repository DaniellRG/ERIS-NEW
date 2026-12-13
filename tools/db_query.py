"""
tools/db_query.py — Herramienta de consulta de base de datos para ERIS.

Modelo: OpenJarvis tools/db_query.py. Ejecuta consultas SQL contra
SQLite y PostgreSQL con modo read-only por defecto, bloqueando
palabras clave de escritura (DROP, DELETE, INSERT, UPDATE, ALTER,
CREATE, TRUNCATE).

Uso típico (desde el sistema de herramientas de Eris):
    {
        "name": "db_query",
        "arguments": {
            "query": "SELECT * FROM usuarios WHERE activo = 1",
            "db_path": "data/mi_base.db",
            "read_only": true,
            "max_rows": 100
        }
    }
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Helpers de validación SQL
# ---------------------------------------------------------------------------

# Prefijos permitidos cuando read_only=True (coincidencia case-insensitive)
_READ_ONLY_PREFIXES = ("SELECT", "EXPLAIN", "PRAGMA", "DESCRIBE", "SHOW")

# Palabras clave de escritura bloqueadas cuando read_only=True
_WRITE_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|CREATE|TRUNCATE)\b",
    re.IGNORECASE,
)


def _is_read_only_query(query: str) -> bool:
    """Devuelve True si *query* es segura para modo read-only."""
    stripped = query.strip().rstrip(";").strip()
    if not stripped:
        return False

    upper = stripped.upper()

    for prefix in _READ_ONLY_PREFIXES:
        if upper.startswith(prefix):
            return True

    # WITH ... SELECT (CTE que termina en SELECT)
    if upper.startswith("WITH"):
        if _WRITE_KEYWORDS.search(stripped):
            return False
        if re.search(r"\bSELECT\b", upper):
            return True
        return False

    return False


def _format_table(columns: List[str], rows: List[Tuple[Any, ...]]) -> str:
    """Formatea los resultados de la consulta como tabla delimitada por pipes."""
    if not columns:
        return "(no columns)"

    str_rows = [[str(v) for v in row] for row in rows]

    widths = [len(c) for c in columns]
    for row in str_rows:
        for i, val in enumerate(row):
            if i < len(widths):
                widths[i] = max(widths[i], len(val))

    header = " | ".join(c.ljust(widths[i]) for i, c in enumerate(columns))
    separator = "-+-".join("-" * w for w in widths)

    lines = [header, separator]
    for row in str_rows:
        line = " | ".join(
            (row[i] if i < len(row) else "").ljust(widths[i])
            for i in range(len(columns))
        )
        lines.append(line)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Herramienta
# ---------------------------------------------------------------------------


def db_query(**params: Any) -> dict[str, Any]:
    """
    Ejecuta una consulta SQL contra SQLite o PostgreSQL.

    Parámetros:
        query: consulta SQL a ejecutar
        db_path: ruta a archivo SQLite (por defecto en-memoria)
        db_url: URL de conexión PostgreSQL
        read_only: restringir a consultas de solo lectura (default: true)
        max_rows: máximo de filas a devolver (default: 100)

    Devuelve un dict con claves: tool_name, content, success, metadata.
    """
    query: str = params.get("query", "")
    db_path: Optional[str] = params.get("db_path")
    db_url: Optional[str] = params.get("db_url")
    read_only: bool = params.get("read_only", True)
    max_rows: int = params.get("max_rows", 100)

    if not query:
        return {
            "tool_name": "db_query",
            "content": "No se proporcionó consulta.",
            "success": False,
        }

    # Aplicar restricción de solo lectura
    if read_only and not _is_read_only_query(query):
        return {
            "tool_name": "db_query",
            "content": (
                "Consulta bloqueada: solo SELECT, EXPLAIN, PRAGMA, "
                "DESCRIBE, SHOW y WITH...SELECT están permitidos "
                "en modo read-only."
            ),
            "success": False,
        }

    if db_url:
        return _execute_postgresql(query, db_url, read_only, max_rows)
    return _execute_sqlite(query, db_path, read_only, max_rows)


# ---------------------------------------------------------------------------
# Backend SQLite
# ---------------------------------------------------------------------------

def _execute_sqlite(
    query: str,
    db_path: Optional[str],
    read_only: bool,
    max_rows: int,
) -> dict[str, Any]:
    if db_path:
        # Validar que no sea un archivo sensible
        try:
            from core.security.taint import check_taint, TaintSet
            from core.security.signing import verify_b64
        except Exception:
            pass

        p = Path(db_path)
        # Bloquear rutas sensibles comunes
        sensitive_names = (".env", "api_keys.json", "id_rsa", "id_ed25519", "secret")
        if p.name.lower() in sensitive_names or any(
            s in str(p).lower() for s in sensitive_names
        ):
            return {
                "tool_name": "db_query",
                "content": f"Acceso denegado: {db_path} es un archivo sensible.",
                "success": False,
            }

        if read_only:
            uri_path = p.resolve().as_uri() + "?mode=ro"
            conn_str: str = uri_path
            use_uri = True
        else:
            conn_str = db_path
            use_uri = False
    else:
        conn_str = ":memory:"
        use_uri = False

    try:
        conn = sqlite3.connect(conn_str, uri=use_uri)
    except sqlite3.OperationalError as exc:
        return {
            "tool_name": "db_query",
            "content": f"Error de conexión a la base de datos: {exc}",
            "success": False,
        }

    try:
        cursor = conn.cursor()
        cursor.execute(query)

        column_names: List[str] = []
        if cursor.description:
            column_names = [desc[0] for desc in cursor.description]

        rows = cursor.fetchmany(max_rows)
        row_count = len(rows)

        if not read_only:
            conn.commit()

        if column_names:
            content = _format_table(column_names, rows)
        else:
            content = f"Consulta ejecutada correctamente. Filas afectadas: {cursor.rowcount}"

        return {
            "tool_name": "db_query",
            "content": content,
            "success": True,
            "metadata": {
                "row_count": row_count,
                "column_names": column_names,
                "db_type": "sqlite",
            },
        }
    except sqlite3.OperationalError as exc:
        return {
            "tool_name": "db_query",
            "content": f"Error SQL: {exc}",
            "success": False,
        }
    except sqlite3.Error as exc:
        return {
            "tool_name": "db_query",
            "content": f"Error de base de datos: {exc}",
            "success": False,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Backend PostgreSQL
# ---------------------------------------------------------------------------

def _execute_postgresql(
    query: str,
    db_url: str,
    read_only: bool,
    max_rows: int,
) -> dict[str, Any]:
    try:
        import psycopg2  # noqa: F401
    except ImportError:
        return {
            "tool_name": "db_query",
            "content": (
                "El soporte para PostgreSQL requiere el paquete psycopg2. "
                "Instalar con: pip install psycopg2-binary"
            ),
            "success": False,
        }

    try:
        import psycopg2

        conn = psycopg2.connect(db_url)
        if read_only:
            conn.set_session(readonly=True, autocommit=True)
    except Exception as exc:
        return {
            "tool_name": "db_query",
            "content": f"Error de conexión a PostgreSQL: {exc}",
            "success": False,
        }

    try:
        cursor = conn.cursor()
        cursor.execute(query)

        column_names: List[str] = []
        if cursor.description:
            column_names = [desc[0] for desc in cursor.description]

        rows = cursor.fetchmany(max_rows) if cursor.description else []
        row_count = len(rows)

        if column_names:
            content = _format_table(column_names, rows)
        else:
            content = f"Consulta ejecutada correctamente. Filas afectadas: {cursor.rowcount}"

        return {
            "tool_name": "db_query",
            "content": content,
            "success": True,
            "metadata": {
                "row_count": row_count,
                "column_names": column_names,
                "db_type": "postgresql",
            },
        }
    except Exception as exc:
        return {
            "tool_name": "db_query",
            "content": f"Error de PostgreSQL: {exc}",
            "success": False,
        }
    finally:
        conn.close()


__all__ = ["db_query"]
