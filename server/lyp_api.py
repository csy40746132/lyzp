# -*- coding: utf-8 -*-
"""
流云族谱 · 本地 HTTP 服务（标准库 http.server，无第三方依赖）

职责
----
1. 静态托管 流云族谱.html（前端界面完全不动，只是把持久化改到 /api/*）。
2. 提供数据接口：/api/batch（读写批事务）、/api/state、/api/stats、/api/export/json 等。
3. 只监听 127.0.0.1，随机端口 + 随机令牌，外部机器无法访问。

安全：所有 /api 请求须带 X-Lyp-Token，令牌由启动器注入 HTML（window.__LYP_TOKEN__）。
"""

from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .lyp_db import DB

STATIC_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.htm': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.gif': 'image/gif',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon',
    '.woff2': 'font/woff2',
}


def build_rare_font(family: str, glyphs) -> tuple:
    """把前端矢量化好的自制字轮廓打包成 TTF，返回 (字节, 收录字数)。

    glyphs: [{'code': 0xE000, 'contours': [[x0,y0,x1,y1,...], ...]}]，
    坐标已是 1000 upem、y 向上的字体单位。
    """
    try:
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
    except Exception as e:  # 打包漏带 fontTools 时给出可读提示
        raise RuntimeError('字体模块（fontTools）不可用：%s' % e)
    order = ['.notdef']
    cmap = {}
    glyf = {}
    pen = TTGlyphPen(None)
    glyf['.notdef'] = pen.glyph()
    for g in glyphs:
        try:
            code = int(g.get('code') or 0)
        except Exception:
            continue
        contours = g.get('contours') or []
        if not (0xE000 <= code <= 0xF8FF) or not contours:
            continue
        name = 'uni%04X' % code
        if name in glyf:
            continue
        pen = TTGlyphPen(None)
        drew = False
        for c in contours:
            if not isinstance(c, list) or len(c) < 6:
                continue
            pen.moveTo((int(c[0]), int(c[1])))
            for i in range(2, len(c) - 1, 2):
                pen.lineTo((int(c[i]), int(c[i + 1])))
            pen.closePath()
            drew = True
        if not drew:
            continue
        glyf[name] = pen.glyph()
        order.append(name)
        cmap[code] = name
    if not cmap:
        raise RuntimeError('没有可用的字形轮廓')
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf)
    fb.setupHorizontalMetrics({n: (1000, 0) for n in order})
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupNameTable({
        'familyName': family,
        'styleName': 'Regular',
        'uniqueFontIdentifier': family + ' Regular 1.0',
        'fullName': family,
        'psName': 'LiuYunPuRare',
        'version': 'Version 1.0',
        'copyright': '流云族谱自制字（私用区字形备份）',
    })
    fb.setupOS2(sTypoAscender=880, sTypoDescender=-120, usWinAscent=880, usWinDescent=120)
    fb.setupPost()
    import io as _io
    buf = _io.BytesIO()
    fb.save(buf)
    return buf.getvalue(), len(cmap)


class State:
    db: DB = None
    token: str = ''
    web_root: str = ''
    index_name: str = '流云族谱.html'
    started: float = 0.0
    version: str = '3.00'
    allow_origin: str = ''


class Handler(BaseHTTPRequestHandler):
    server_version = 'LiuYunPu/3.0'
    protocol_version = 'HTTP/1.1'

    # ------------------------------------------------------------ 基础设施
    def log_message(self, fmt, *args):  # 安静模式，避免控制台刷屏
        pass

    def _send(self, code: int, body: bytes, ctype: str = 'application/json; charset=utf-8', extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        # 迁移页以 file:// 打开（源为 null），需要跨源写本地库；服务只监听 127.0.0.1 且校验令牌
        self.send_header('Access-Control-Allow-Origin', '*')
        # Chrome/Edge 的私有网络访问（PNA）限制：file:// 访问 127.0.0.1 需要显式放行
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'))

    def _err(self, msg: str, code: int = 400):
        self._json({'ok': False, 'error': str(msg)}, code)

    def _body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except Exception:
            n = 0
        raw = self.rfile.read(n) if n > 0 else b''
        if not raw:
            return {}
        try:
            return json.loads(raw.decode('utf-8'))
        except Exception:
            return {}

    def _authed(self) -> bool:
        tok = self.headers.get('X-Lyp-Token') or ''
        if tok == State.token:
            return True
        # 同一台机器上通过 /?t=<token> 打开时，允许带查询串访问静态页
        return False

    # ------------------------------------------------------------ 路由
    def do_HEAD(self):
        self.do_GET()

    def do_OPTIONS(self):
        self._send(204, b'', 'text/plain', {
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Private-Network': 'true',
            'Access-Control-Allow-Headers': 'Content-Type,X-Lyp-Token',
            'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
            'Access-Control-Max-Age': '600',
        })

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if path.startswith('/api/'):
            if not self._authed():
                return self._err('unauthorized', 403)
            try:
                return self._api_get(path, qs)
            except Exception as e:
                return self._err(e, 500)
        return self._static(path, qs)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path == '/import':                    # 旧数据迁移桥（file:// 表单提交，无 CORS）
            try:
                return self._import_bridge()
            except Exception as e:
                return self._send(500, ('<meta charset="utf-8">迁移失败：%s' % e).encode('utf-8'),
                                  'text/html; charset=utf-8')
        if not path.startswith('/api/'):
            return self._err('not found', 404)
        if not self._authed():
            return self._err('unauthorized', 403)
        try:
            return self._api_post(path)
        except Exception as e:
            return self._err(e, 500)

    def _import_bridge(self):
        """接收迁移页的表单提交：token + payload(JSON)。

        返回一段只在迁移页 iframe 里执行的小脚本，用 postMessage 通知结果。
        """
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except Exception:
            n = 0
        raw = self.rfile.read(n).decode('utf-8', 'ignore') if n > 0 else ''
        form = urllib.parse.parse_qs(raw, keep_blank_values=True)
        token = (form.get('token') or [''])[0]
        if token != State.token:
            body = '<script>parent.postMessage(JSON.stringify({ok:false,error:"令牌无效"}),"*")</script>'
            return self._send(403, body.encode('utf-8'), 'text/html; charset=utf-8')
        try:
            payload = json.loads((form.get('payload') or ['{}'])[0])
        except Exception as e:
            body = '<script>parent.postMessage(JSON.stringify({ok:false,error:%s}),"*")</script>' % json.dumps(str(e))
            return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')
        legacy = payload.get('legacy') or {}
        db = State.db
        stat = db.import_bundle(legacy, replace=bool(payload.get('replace', True)))
        local = payload.get('local') or {}
        if local:
            db.kv_put('ui:localStorage', local)
        db.log('migrate', '', stat.get('persons', 0),
               'books=%d media=%d' % (stat.get('books', 0), stat.get('media', 0)))
        body = ('<meta charset="utf-8"><script>parent.postMessage(JSON.stringify({ok:true,stat:%s}),"*")</script>'
                % json.dumps(stat, ensure_ascii=False))
        return self._send(200, body.encode('utf-8'), 'text/html; charset=utf-8')

    # ------------------------------------------------------------ 静态
    def _static(self, path: str, qs):
        root = State.web_root
        rel = path.lstrip('/')
        if rel in ('', 'index.html'):
            rel = State.index_name
        target = os.path.abspath(os.path.join(root, rel))
        if not target.startswith(os.path.abspath(root)):
            return self._send(403, b'forbidden', 'text/plain; charset=utf-8')
        if not os.path.isfile(target):
            # 单文件应用：其它路径统一回落到主界面
            target = os.path.join(root, State.index_name)
            if not os.path.isfile(target):
                return self._send(404, '缺少界面文件：%s' % State.index_name, 'text/plain; charset=utf-8')
            rel = State.index_name
        ext = os.path.splitext(target)[1].lower()
        ctype = STATIC_TYPES.get(ext) or mimetypes.guess_type(target)[0] or 'application/octet-stream'
        with open(target, 'rb') as f:
            data = f.read()
        if ext in ('.html', '.htm'):
            # 注入令牌，前端据此判断走 SQL 模式
            txt = data.decode('utf-8', 'ignore')
            inject = ('<script>window.__LYP_SQL__=true;window.__LYP_TOKEN__=%s;'
                      'window.__LYP_VER__=%s;</script>') % (json.dumps(State.token), json.dumps(State.version))
            if '<head>' in txt:
                txt = txt.replace('<head>', '<head>\n' + inject, 1)
            else:
                txt = inject + txt
            data = txt.encode('utf-8')
            ctype = 'text/html; charset=utf-8'
        self._send(200, data, ctype)

    # ------------------------------------------------------------ API: GET
    def _api_get(self, path: str, qs):
        db = State.db
        if path == '/api/health':
            return self._json({'ok': True, 'version': State.version, 'db': db.path,
                               'uptime': int(time.time() - State.started), 'stats': db.stats()})
        if path == '/api/stats':
            return self._json({'ok': True, 'stats': db.stats(), 'gens': db.gen_report(self._book(qs))})
        if path == '/api/books':
            return self._json({'ok': True, 'books': db.books(), 'active': db.active_book()})
        if path == '/api/state':
            bid = self._book(qs) or db.active_book()
            books = db.books()
            empty = not books or not db.persons(bid)
            return self._json({'ok': True, 'empty': empty, 'books': books, 'active': bid,
                               'doc': db.doc_get(bid) if bid else {},
                               'persons': db.persons(bid) if bid else [],
                               'media': db.media(bid) if bid else []})
        if path == '/api/search':
            kw = (qs.get('q') or [''])[0]
            return self._json({'ok': True, 'rows': db.search_persons(kw, self._book(qs))})
        if path == '/api/export/json':
            bundle = db.export_bundle(self._book(qs) or None)
            body = json.dumps(bundle, ensure_ascii=False, indent=1).encode('utf-8')
            name = '流云族谱数据_%s.json' % time.strftime('%Y%m%d_%H%M%S')
            return self._send(200, body, 'application/json; charset=utf-8',
                              {'Content-Disposition': "attachment; filename*=UTF-8''%s" %
                               urllib.parse.quote(name)})
        if path == '/api/backup':
            bak = os.path.join(os.path.dirname(db.path), '备份')
            return self._json({'ok': True, 'file': db.backup(bak)})
        if path == '/api/log':
            return self._json({'ok': True})
        return self._err('unknown api: ' + path, 404)

    @staticmethod
    def _book(qs):
        return (qs.get('book') or [''])[0]

    def _rare_font(self, body):
        """把前端矢量化好的自制字打包成 TTF（私用区码位）。"""
        db = State.db
        glyphs = body.get('glyphs') or []
        family = str(body.get('family') or '流云族谱生僻字').strip()[:40]
        if not glyphs:
            return self._err('没有要打包的字形')
        try:
            data, count = build_rare_font(family, glyphs)
        except RuntimeError as e:
            return self._err(str(e), 500)
        out_dir = os.path.join(os.path.dirname(db.path), '字体')
        path = ''
        try:
            os.makedirs(out_dir, exist_ok=True)
            path = os.path.join(out_dir, family + '.ttf')
            with open(path, 'wb') as f:
                f.write(data)
        except Exception:
            path = ''
        import base64 as _b64
        return self._json({
            'ok': True, 'glyphs': count, 'bytes': len(data),
            'file': path, 'b64': _b64.b64encode(data).decode('ascii'),
        })

    # ------------------------------------------------------------ API: POST
    def _api_post(self, path: str):
        db = State.db
        body = self._body()
        if path == '/api/batch':
            ops = body.get('ops') or []
            t0 = time.time()
            results = db.batch(ops)
            if len(ops) > 8:
                db.log('batch', body.get('book') or '', len(ops),
                       'result=%d cost=%.0fms' % (len(results), (time.time() - t0) * 1000))
            return self._json({'ok': True, 'results': results})
        if path == '/api/import':
            stat = db.import_bundle(body, replace=bool(body.get('replace', True)))
            return self._json({'ok': True, 'stat': stat})
        if path == '/api/log':
            try:
                log_path = os.path.join(os.path.dirname(db.path), 'app.log')
                if os.path.isfile(log_path) and os.path.getsize(log_path) > 2 * 1024 * 1024:
                    open(log_path, 'w', encoding='utf-8').close()
                with open(log_path, 'a', encoding='utf-8') as f:
                    f.write(time.strftime('%Y-%m-%d %H:%M:%S ') +
                            json.dumps(body, ensure_ascii=False) + '\n')
            except Exception:
                pass
            return self._json({'ok': True})
        if path == '/api/mark_migrated':
            db.meta_set('idb_migrated', str(int(time.time())))
            try:                                   # 迁移诊断日志，出问题时可直接查看
                import os as _os
                log_path = _os.path.join(_os.path.dirname(db.path), 'migrate.log')
                with open(log_path, 'a', encoding='utf-8') as f:
                    f.write(time.strftime('%Y-%m-%d %H:%M:%S ') +
                            json.dumps(body, ensure_ascii=False) + '\n')
            except Exception:
                pass
            return self._json({'ok': True})
        if path == '/api/backup':
            bak = os.path.join(os.path.dirname(db.path), '备份')
            return self._json({'ok': True, 'file': db.backup(bak)})
        if path == '/api/rare/font':
            return self._rare_font(body)
        if path == '/api/shutdown':
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return self._json({'ok': True})
        return self._err('unknown api: ' + path, 404)


def serve(db: DB, token: str, web_root: str, index_name: str, version: str, port: int = 0):
    State.db = db
    State.token = token
    State.web_root = web_root
    State.index_name = index_name
    State.version = version
    State.started = time.time()
    httpd = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    httpd.daemon_threads = True
    return httpd
