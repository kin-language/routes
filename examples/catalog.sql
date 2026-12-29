PRAGMA journal_mode=WAL;
CREATE TABLE books (position INTEGER UNIQUE, title TEXT NOT NULL, featured INTEGER NOT NULL);
CREATE TABLE feature_history (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
INSERT INTO books VALUES (1, 'Pride & Prejudice', 1), (2, 'The Secret Garden', 0);
