import sqlite3

import sqlite_vec

from secondbrain import __version__


def test_version():
    assert __version__


def test_sqlite_tiene_fts5_y_vectores():
    db = sqlite3.connect(":memory:")
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    db.execute("create virtual table f using fts5(t)")
    db.execute("create virtual table v using vec0(embedding float[4])")
