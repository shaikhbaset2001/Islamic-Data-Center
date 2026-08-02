"""Database connection helper.

Reads the same PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD env vars as
database/pipeline/verify_pipeline.py, with the same local-dev defaults, so
the dashboard "just works" against the same database the pipeline was run
against.
"""

import os

import psycopg2
import psycopg2.extras


def get_connection():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE", "islamic_data_center"),
        user=os.environ.get("PGUSER", "idc_admin"),
        password=os.environ.get("PGPASSWORD", "idc_dev_local"),
        cursor_factory=psycopg2.extras.RealDictCursor,
    )
