import os
from contextlib import contextmanager
import psycopg2


@contextmanager
def cursor():
    c = psycopg2.connect(
        host=os.getenv("DB_HOST", "db"),
        dbname=os.getenv("DB_NAME", "edu"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.environ["DB_PASSWORD"],
    )
    try:
        with c.cursor() as cur:
            yield cur
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
