"""Prepare a disposable WAL catalog in a fresh private directory."""
from pathlib import Path
import sqlite3
import subprocess
import sys

db = Path(sys.argv[1]) / 'books.db'
db.touch(mode=0o600, exist_ok=False)
with sqlite3.connect(db) as connection:
    if connection.execute('PRAGMA journal_mode=WAL').fetchone() != ('wal',):
        sys.exit('Cannot enable WAL')
connection.close()

status = ['kin', 'migrate', 'status', 'catalog', f'--allow-sqlite-live-read=catalog={db}']
subprocess.run(status, check=True)
subprocess.run(['kin', 'migrate', 'apply', 'catalog', f'--allow-sqlite-migrate=catalog={db}'], check=True)
subprocess.run(status, check=True)

with sqlite3.connect(db) as connection:
    connection.execute('PRAGMA foreign_keys=ON')
    connection.executemany('INSERT INTO books (position, title, featured) VALUES (?, ?, ?)', [
        (1, 'Pride & Prejudice', 1),
        (2, 'The Secret Garden', 0),
    ])
    connection.execute('INSERT INTO book_ratings (book_position, stars) VALUES (1, 5)')
    connection.execute('INSERT INTO book_credits (book_position, byline) VALUES (1, ?)', ('Jane Austen',))
    connection.executemany('INSERT INTO reading_lists (code, name) VALUES (?, ?)', [
        ('01', 'Weekend'),
        ('1', 'Weekend'),
        ('A', 'Classics'),
        ('a', 'Weekend'),
    ])
    connection.executemany('INSERT INTO list_entries (list_code, book_position) VALUES (?, ?)', [
        ('01', 2),
        ('01', 1),
    ])
    connection.executemany('INSERT INTO tags (code, label) VALUES (?, ?)', [
        ('classic', 'Classics'),
        ('garden', 'Gardens'),
        ('romance', 'Romance'),
    ])
    connection.executemany('INSERT INTO book_tags (book_position, tag_code, priority) VALUES (?, ?, ?)', [
        (1, 'romance', 2), (2, 'garden', 1), (1, 'classic', 1), (2, 'classic', 0),
    ])
