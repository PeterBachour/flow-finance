"""Shared additive migrations, without application bootstrap or fixtures."""
from . import db


def initialize():
    from .v2_migrations import ensure_v2_schema
    from .v36_migrations import ensure_v36_schema
    from .financial_routes import _ensure_recurring_intelligence_schema
    from .imports import ensure_import_schema
    from .transfer_intelligence import ensure_transfer_schema


    db.init_db()
    with db.connection() as conn:
        ensure_v2_schema(conn)
        ensure_v36_schema(conn)
        ensure_import_schema(conn)
        ensure_transfer_schema(conn)
        _ensure_recurring_intelligence_schema(conn)
