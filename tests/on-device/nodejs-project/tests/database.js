// The SQLite database that is built into Node.js.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const scratch = require('../lib/scratch.js');

module.exports = {
  'A table in memory'() {
    const db = new DatabaseSync(':memory:');
    db.exec('CREATE TABLE people (id INTEGER PRIMARY KEY, name TEXT NOT NULL, photo BLOB, score REAL)');
    const insert = db.prepare('INSERT INTO people (name, photo, score) VALUES (?, ?, ?)');
    assert.equal(insert.run('Zoë 😀', Uint8Array.of(1, 2, 3), 1.5).lastInsertRowid, 1);
    insert.run('Ali', null, -2);
    assert.deepEqual({ ...db.prepare('SELECT * FROM people WHERE id = :id').get({ id: 1 }) },
                     { id: 1, name: 'Zoë 😀', photo: Uint8Array.of(1, 2, 3), score: 1.5 });
    assert.deepEqual(db.prepare('SELECT name FROM people ORDER BY score').all().map((row) => row.name),
                     ['Ali', 'Zoë 😀']);
    assert.throws(() => insert.run(null, null, null), { code: 'ERR_SQLITE_ERROR', message: /NOT NULL/ });
    db.close();
  },

  'A database file keeps its data'() {
    const dir = scratch();
    const file = path.join(dir, 'data.db');
    let db = new DatabaseSync(file);
    db.exec('PRAGMA journal_mode = WAL; CREATE TABLE t (n); INSERT INTO t VALUES (1), (2)');
    db.exec('BEGIN; DELETE FROM t; ROLLBACK');
    db.close();
    db = new DatabaseSync(file, { readOnly: true });
    assert.equal(db.prepare('SELECT sum(n) AS total FROM t').get().total, 3);
    assert.throws(() => db.exec('DELETE FROM t'), /readonly/);
    db.close();
    fs.rmSync(dir, { recursive: true });
  },

  'JSON, full-text search and functions of your own'() {
    const db = new DatabaseSync(':memory:');
    assert.equal(db.prepare(`SELECT '{"a":[5,6]}' ->> '$.a[1]' AS v`).get().v, 6);
    db.exec(`CREATE VIRTUAL TABLE notes USING fts5(body);
             INSERT INTO notes VALUES ('buy milk'), ('call home')`);
    assert.equal(db.prepare('SELECT body FROM notes WHERE notes MATCH ?').get('milk').body, 'buy milk');
    db.function('double', (n) => n * 2);
    assert.equal(db.prepare('SELECT double(21) AS v').get().v, 42);
    db.close();
  },

  async 'A copy of a database that is in use'() {
    const { backup } = require('node:sqlite');
    const dir = scratch();
    const db = new DatabaseSync(':memory:');
    db.exec('CREATE TABLE t (n); INSERT INTO t VALUES (1), (2), (3)');
    await backup(db, path.join(dir, 'copy.db'));
    db.close();
    const copy = new DatabaseSync(path.join(dir, 'copy.db'));
    assert.deepEqual([...copy.prepare('SELECT n FROM t ORDER BY n DESC').iterate()].map(({ n }) => n), [3, 2, 1]);
    copy.close();
    fs.rmSync(dir, { recursive: true });
  },
};
