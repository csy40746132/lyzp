# -*- coding: utf-8 -*-
"""
流云族谱 · 数据访问层（SQLite）

设计要点
--------
1. 单一数据文件 bak/liuyunpu.db，WAL 模式，写入原子。
2. 结构采用「关系表 + JSON 原文」双轨：
   - person / media / books / doc / kv 保存规范化字段，可直接用 SQL 统计、检索；
   - 同时保留 data 列存原始 JSON，保证前端任意扩展字段不丢失（无损往返）。
3. 前端原有的 persons / media / kv 三个 object store 语义在 SQL 中一一对应：
   persons -> person.book_id, media -> media.book_id,
   kv['books'] -> books 表, kv['activeBook'] -> meta.active_book,
   kv['doc:<id>'] -> doc 表。
4. 所有写操作都经 batch() 在同一事务内提交，与 IndexedDB 的事务语义一致。
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    k TEXT PRIMARY KEY,
    v TEXT
);

CREATE TABLE IF NOT EXISTS books (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL DEFAULT '',
    ord     INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL DEFAULT 0,
    cnt     INTEGER NOT NULL DEFAULT 0,
    data    TEXT
);

CREATE TABLE IF NOT EXISTS doc (
    book_id TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    updated INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS person (
    id         TEXT PRIMARY KEY,
    book_id    TEXT NOT NULL DEFAULT '',
    seq        INTEGER NOT NULL DEFAULT 0,
    name       TEXT,
    surname    TEXT,
    sex        TEXT,
    gen        INTEGER,
    gen_char   TEXT,
    father_id  TEXT,
    mother_id  TEXT,
    branch_id  TEXT,
    status     TEXT,
    rank       TEXT,
    birth      TEXT,
    death      TEXT,
    photo      TEXT,
    data       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS person_book   ON person(book_id);
CREATE INDEX IF NOT EXISTS person_name   ON person(name);
CREATE INDEX IF NOT EXISTS person_father ON person(father_id);
CREATE INDEX IF NOT EXISTS person_gen    ON person(book_id, gen);

CREATE TABLE IF NOT EXISTS media (
    id      TEXT PRIMARY KEY,
    book_id TEXT,
    name    TEXT,
    mime    TEXT,
    size    INTEGER,
    data    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS media_book ON media(book_id);

CREATE TABLE IF NOT EXISTS relations (
    a_id TEXT NOT NULL,
    b_id TEXT NOT NULL,
    kind TEXT NOT NULL,          -- spouse | child
    ord  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (a_id, b_id, kind)
);
CREATE INDEX IF NOT EXISTS rel_b ON relations(b_id);

CREATE TABLE IF NOT EXISTS kv (
    k TEXT PRIMARY KEY,
    v TEXT
);

CREATE TABLE IF NOT EXISTS op_log (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    ts   TEXT,
    kind TEXT,
    book TEXT,
    n    INTEGER,
    note TEXT
);
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def _loads(txt, default=None):
    if txt is None or txt == '':
        return default
    try:
        return json.loads(txt)
    except Exception:
        return default


class DB:
    """线程安全的 SQLite 封装（每个线程一条连接）。"""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._local = threading.local()
        self._lock = threading.RLock()
        with self._conn() as c:
            c.executescript(SCHEMA)
            c.execute('INSERT OR IGNORE INTO meta(k, v) VALUES(?, ?)', ('schema_version', str(SCHEMA_VERSION)))
            c.execute('INSERT OR IGNORE INTO meta(k, v) VALUES(?, ?)', ('created', str(_now_ms())))
            c.commit()

    # ------------------------------------------------------------------ 连接
    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, 'c', None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('PRAGMA synchronous=NORMAL')
            c.execute('PRAGMA foreign_keys=OFF')
            c.execute('PRAGMA temp_store=MEMORY')
            self._local.c = c
        return c

    def close(self):
        c = getattr(self._local, 'c', None)
        if c is not None:
            try:
                c.close()
            finally:
                self._local.c = None

    # ------------------------------------------------------------------ 元数据
    def meta_get(self, key: str, default=None):
        row = self._conn().execute('SELECT v FROM meta WHERE k=?', (key,)).fetchone()
        return row['v'] if row else default

    def meta_set(self, key: str, val):
        with self._lock:
            self._conn().execute(
                'INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
                (key, '{}' if val is None else (val if isinstance(val, str) else _dumps(val))))

    # ------------------------------------------------------------------ 读
    def books(self):
        rows = self._conn().execute('SELECT * FROM books ORDER BY ord, id').fetchall()
        if rows:
            return [{'id': r['id'], 'name': r['name'], 'updated': r['updated'], 'count': r['cnt']} for r in rows]
        # books 表为空时回退到 kv 里保存的历史书库结构
        legacy = self.kv_get('books')
        return legacy or []

    def active_book(self):
        v = self.meta_get('active_book')
        if v:
            return v
        legacy = self.kv_get('activeBook')
        if isinstance(legacy, dict):
            return legacy.get('id') or ''
        books = self.books()
        return books[0]['id'] if books else ''

    def doc_get(self, book_id: str):
        row = self._conn().execute('SELECT data FROM doc WHERE book_id=?', (book_id,)).fetchone()
        if row:
            return _loads(row['data'], {})
        return self.kv_get('doc:' + book_id) or self.kv_get('doc') or {}

    def persons(self, book_id: str):
        rows = self._conn().execute('SELECT data FROM person WHERE book_id=? ORDER BY seq, id', (book_id,)).fetchall()
        return [_loads(r['data'], {}) for r in rows]

    def media(self, book_id: str):
        rows = self._conn().execute('SELECT data FROM media WHERE book_id=? ORDER BY id', (book_id,)).fetchall()
        return [_loads(r['data'], {}) for r in rows]

    def kv_get(self, key: str):
        row = self._conn().execute('SELECT v FROM kv WHERE k=?', (key,)).fetchone()
        return _loads(row['v']) if row else None

    def kv_put(self, key: str, val):
        with self._lock:
            self._conn().execute(
                'INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (key, _dumps(val)))

    # ------------------------------------------------------------------ 写
    @staticmethod
    def _person_cols(p: dict, book_id: str, seq: int):
        return (
            str(p.get('id') or ''),
            book_id,
            seq,
            p.get('name') or '',
            p.get('surname') or '',
            p.get('sex') or '',
            int(p.get('gen') or 0),
            p.get('genChar') or '',
            p.get('fatherId') or '',
            p.get('motherId') or '',
            p.get('branchId') or '',
            p.get('status') or '',
            p.get('rank') or '',
            p.get('birth') or '',
            p.get('death') or '',
            p.get('photo') or '',
            _dumps(p),
        )

    def put_person(self, p: dict, book_id: str = '', seq: int = 0):
        pid = str(p.get('id') or '')
        if not pid:
            return
        cols = self._person_cols(p, book_id or p.get('bookId') or '', seq or int(p.get('seq') or 0))
        self._conn().execute(
            'INSERT INTO person(id, book_id, seq, name, surname, sex, gen, gen_char, father_id, mother_id,'
            ' branch_id, status, rank, birth, death, photo, data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)'
            ' ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id, seq=excluded.seq, name=excluded.name,'
            ' surname=excluded.surname, sex=excluded.sex, gen=excluded.gen, gen_char=excluded.gen_char,'
            ' father_id=excluded.father_id, mother_id=excluded.mother_id, branch_id=excluded.branch_id,'
            ' status=excluded.status, rank=excluded.rank, birth=excluded.birth, death=excluded.death,'
            ' photo=excluded.photo, data=excluded.data', cols)
        self._sync_relations(pid, p)

    def _sync_relations(self, pid: str, p: dict):
        c = self._conn()
        c.execute('DELETE FROM relations WHERE a_id=?', (pid,))
        for i, sid in enumerate(p.get('spouseIds') or []):
            if sid:
                c.execute('INSERT OR IGNORE INTO relations(a_id, b_id, kind, ord) VALUES(?,?,?,?)',
                          (pid, str(sid), 'spouse', i))
        for i, cid in enumerate(p.get('childIds') or []):
            if cid:
                c.execute('INSERT OR IGNORE INTO relations(a_id, b_id, kind, ord) VALUES(?,?,?,?)',
                          (pid, str(cid), 'child', i))

    def put_media(self, m: dict, book_id: str = ''):
        mid = str(m.get('id') or '')
        if not mid:
            return
        self._conn().execute(
            'INSERT INTO media(id, book_id, name, mime, size, data) VALUES(?,?,?,?,?,?)'
            ' ON CONFLICT(id) DO UPDATE SET book_id=excluded.book_id, name=excluded.name,'
            ' mime=excluded.mime, size=excluded.size, data=excluded.data',
            (mid, book_id or m.get('bookId') or '', m.get('name') or '', m.get('mime') or m.get('type') or '',
             int(m.get('size') or 0), _dumps(m)))

    def put_books(self, books):
        with self._lock:
            c = self._conn()
            if isinstance(books, dict):
                books = [books]
            keep = []
            for i, b in enumerate(books or []):
                if not isinstance(b, dict) or not b.get('id'):
                    continue
                bid = str(b['id'])
                keep.append(bid)
                c.execute(
                    'INSERT INTO books(id, name, ord, updated, cnt, data) VALUES(?,?,?,?,?,?)'
                    ' ON CONFLICT(id) DO UPDATE SET name=excluded.name, ord=excluded.ord,'
                    ' updated=excluded.updated, cnt=excluded.cnt, data=excluded.data',
                    (bid, b.get('name') or '', i, int(b.get('updated') or 0), int(b.get('count') or 0), _dumps(b)))
            if keep:
                q = 'DELETE FROM books WHERE id NOT IN (%s)' % ','.join('?' * len(keep))
                c.execute(q, keep)

    def put_doc(self, book_id: str, doc: dict):
        self._conn().execute(
            'INSERT INTO doc(book_id, data, updated) VALUES(?,?,?)'
            ' ON CONFLICT(book_id) DO UPDATE SET data=excluded.data, updated=excluded.updated',
            (book_id, _dumps(doc or {}), _now_ms()))

    def del_person(self, pid: str):
        with self._lock:
            self._conn().execute('DELETE FROM person WHERE id=?', (pid,))
            self._conn().execute('DELETE FROM relations WHERE a_id=? OR b_id=?', (pid, pid))

    def del_media(self, mid: str):
        with self._lock:
            self._conn().execute('DELETE FROM media WHERE id=?', (mid,))

    def del_book(self, book_id: str):
        with self._lock:
            c = self._conn()
            c.execute('DELETE FROM person WHERE book_id=?', (book_id,))
            c.execute('DELETE FROM media WHERE book_id=?', (book_id,))
            c.execute('DELETE FROM doc WHERE book_id=?', (book_id,))
            c.execute('DELETE FROM books WHERE id=?', (book_id,))

    # ------------------------------------------------------------------ 批量事务
    def batch(self, ops):
        """执行一批读写操作，返回读结果列表（顺序对应读操作）。"""
        results = []
        c = self._conn()
        with self._lock:
            c.execute('BEGIN IMMEDIATE')
            try:
                for op in ops or []:
                    t = (op.get('t') or '').lower()
                    store = op.get('store') or ''
                    if t == 'put':
                        self._op_put(store, op.get('key'), op.get('val'))
                    elif t in ('del', 'delete'):
                        self._op_del(store, op.get('key'))
                    elif t == 'get':
                        results.append(self._op_get(store, op.get('key')))
                    elif t == 'getall':
                        results.append(self._op_all(store))
                    elif t == 'getallby':
                        results.append(self._op_all_by(store, op.get('book')))
                    else:
                        results.append(None)
                c.execute('COMMIT')
            except Exception:
                c.execute('ROLLBACK')
                raise
        return results

    def _op_put(self, store: str, key, val):
        if store == 'persons':
            if val:
                self.put_person(val, val.get('bookId') or '')
        elif store == 'media':
            if val:
                self.put_media(val, val.get('bookId') or '')
        elif store == 'kv':
            k = key if key is not None else (val or {}).get('id')
            self._kv_route(str(k), val)
        else:
            raise ValueError('未知存储区：%s' % store)

    def _kv_route(self, key: str, val):
        c = self._conn()
        if key == 'books':
            self.put_books(val)
            return
        if key == 'activeBook':
            bid = (val or {}).get('id') if isinstance(val, dict) else str(val or '')
            if not bid:          # 空写保护：界面上尚未载入时不要清掉「当前谱」
                return
            c.execute('INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
                      ('active_book', bid or ''))
            return
        if key.startswith('doc:') and ':' in key:
            # doc:<bookid> 存在两段式键（bookDocKey 为 'doc:' + id）
            self.put_doc(key[4:], val)
            return
        self.kv_put(key, val)

    def _op_del(self, store: str, key):
        if store == 'persons':
            self.del_person(str(key))
        elif store == 'media':
            self.del_media(str(key))
        elif store == 'kv':
            k = str(key)
            if k.startswith('doc:'):
                self._conn().execute('DELETE FROM doc WHERE book_id=?', (k[4:],))
            self._conn().execute('DELETE FROM kv WHERE k=?', (k,))
        else:
            raise ValueError('未知存储区：%s' % store)

    def _op_get(self, store: str, key):
        if store == 'persons':
            row = self._conn().execute('SELECT data FROM person WHERE id=?', (str(key),)).fetchone()
            return _loads(row['data']) if row else None
        if store == 'media':
            row = self._conn().execute('SELECT data FROM media WHERE id=?', (str(key),)).fetchone()
            return _loads(row['data']) if row else None
        if store == 'kv':
            k = str(key)
            if k == 'books':
                return self.books()
            if k == 'activeBook':
                return {'id': self.active_book()}
            if k.startswith('doc:'):
                return self.doc_get(k[4:])
            return self.kv_get(k)
        raise ValueError('未知存储区：%s' % store)

    def _op_all(self, store: str):
        if store == 'persons':
            rows = self._conn().execute('SELECT data FROM person ORDER BY seq, id').fetchall()
            return [_loads(r['data'], {}) for r in rows]
        if store == 'media':
            rows = self._conn().execute('SELECT data FROM media ORDER BY id').fetchall()
            return [_loads(r['data'], {}) for r in rows]
        if store == 'kv':
            return [{'k': r['k'], 'v': _loads(r['v'])} for r in
                    self._conn().execute('SELECT k, v FROM kv').fetchall()]
        raise ValueError('未知存储区：%s' % store)

    def _op_all_by(self, store: str, book_id):
        return self.persons(book_id) if store == 'persons' else self.media(book_id)

    # ------------------------------------------------------------------ 迁移 / 备份
    def import_bundle(self, data: dict, replace: bool = True):
        """从旧版 IndexedDB 或 JSON 备份整体导入。

        data 结构：{books:[], activeBook:{id}|str, docs:{bookId:doc}, persons:[], media:[]}
        """
        books = data.get('books') or []
        docs = data.get('docs') or {}
        persons = data.get('persons') or []
        medias = data.get('media') or []
        active = data.get('activeBook')
        if isinstance(active, dict):
            active = active.get('id')
        stat = {'books': len(books), 'persons': len(persons), 'media': len(medias)}
        c = self._conn()
        with self._lock:
            c.execute('BEGIN IMMEDIATE')
            try:
                if replace:
                    c.execute('DELETE FROM person')
                    c.execute('DELETE FROM media')
                    c.execute('DELETE FROM relations')
                    c.execute('DELETE FROM kv')
                if books:
                    self.put_books(books)
                for i, p in enumerate(persons):
                    if not isinstance(p, dict) or not p.get('id'):
                        continue
                    bid = p.get('bookId') or (books[0]['id'] if books else 'bk_main')
                    p['bookId'] = bid
                    self.put_person(p, bid, i + 1)
                for m in medias:
                    if not isinstance(m, dict) or not m.get('id'):
                        continue
                    self.put_media(m, m.get('bookId') or (books[0]['id'] if books else 'bk_main'))
                if docs:
                    for bid, d in docs.items():
                        self.put_doc(str(bid), d)
                if books:
                    self.put_books(books)   # 人数以实际导入为准再刷一遍
                if active:
                    c.execute('INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
                              ('active_book', str(active)))
                c.execute('COMMIT')
            except Exception:
                c.execute('ROLLBACK')
                raise
        self.log('import', '', stat['persons'], 'books=%d media=%d' % (stat['books'], stat['media']))
        return stat

    def export_bundle(self, book_id: str = None) -> dict:
        books = self.books()
        ids = [book_id] if book_id else [b['id'] for b in books]
        out = {'version': SCHEMA_VERSION, 'exported': _now_ms(), 'books': books,
               'activeBook': book_id or self.active_book(), 'docs': {}, 'persons': [], 'media': []}
        for bid in ids:
            out['docs'][bid] = self.doc_get(bid)
            out['persons'].extend(self.persons(bid))
            out['media'].extend(self.media(bid))
        return out

    def backup(self, bak_dir: str) -> str:
        os.makedirs(bak_dir, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        dst = os.path.join(bak_dir, 'liuyunpu_%s.db' % stamp)
        with self._lock:
            try:
                self._conn().execute('PRAGMA wal_checkpoint(TRUNCATE)')
            except Exception:
                pass
            shutil.copyfile(self.path, dst)
        return dst

    # ------------------------------------------------------------------ 统计（SQL 能力）
    def stats(self) -> dict:
        c = self._conn()
        one = lambda sql, args=(): (c.execute(sql, args).fetchone()[0] or 0)
        return {
            'books': one('SELECT COUNT(*) FROM books'),
            'persons': one('SELECT COUNT(*) FROM person'),
            'media': one('SELECT COUNT(*) FROM media'),
            'male': one("SELECT COUNT(*) FROM person WHERE sex='M'"),
            'female': one("SELECT COUNT(*) FROM person WHERE sex='F'"),
            'relations': one('SELECT COUNT(*) FROM relations'),
            'doc_bytes': one('SELECT COALESCE(SUM(LENGTH(data)),0) FROM doc'),
        }

    def gen_report(self, book_id: str = '') -> list:
        sql = ('SELECT gen, COUNT(*) n, SUM(CASE WHEN sex=\'M\' THEN 1 ELSE 0 END) m,'
               ' SUM(CASE WHEN sex=\'F\' THEN 1 ELSE 0 END) f FROM person')
        args = []
        if book_id:
            sql += ' WHERE book_id=?'
            args.append(book_id)
        sql += ' GROUP BY gen ORDER BY gen'
        return [{'gen': r['gen'], 'total': r['n'], 'male': r['m'] or 0, 'female': r['f'] or 0}
                for r in self._conn().execute(sql, args).fetchall()]

    def search_persons(self, kw: str = '', book_id: str = '', limit: int = 200) -> list:
        sql = 'SELECT id, name, sex, gen, branch_id, status FROM person WHERE 1=1'
        args = []
        if book_id:
            sql += ' AND book_id=?'
            args.append(book_id)
        if kw:
            sql += ' AND (name LIKE ? OR surname LIKE ?)'
            args += ['%' + kw + '%', '%' + kw + '%']
        sql += ' ORDER BY gen, seq LIMIT ?'
        args.append(int(limit))
        return [dict(r) for r in self._conn().execute(sql, args).fetchall()]

    def log(self, kind: str, book: str = '', n: int = 0, note: str = ''):
        try:
            self._conn().execute('INSERT INTO op_log(ts, kind, book, n, note) VALUES(?,?,?,?,?)',
                                 (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), kind, book, int(n or 0), note))
        except Exception:
            pass
