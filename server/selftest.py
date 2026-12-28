# -*- coding: utf-8 -*-
"""
流云族谱 · 数据层/服务自检（不依赖浏览器）

    python server/selftest.py

覆盖：建库、批事务（put/get/getall/getallby/del）、书库、doc、导入导出、
      统计 SQL、静态页令牌注入、接口鉴权。
"""

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from server import lyp_api                      # noqa: E402
from server.lyp_db import DB                    # noqa: E402

OK = []
BAD = []


def check(name, cond, extra=''):
    (OK if cond else BAD).append(name)
    print(('  [OK] ' if cond else '  [FAIL] ') + name + (('  ' + str(extra)) if extra else ''))


def make_person(pid, name, father='', gen=1, sex='M'):
    return {'id': pid, 'name': name, 'surname': '陈', 'sex': sex, 'gen': gen, 'genChar': '',
            'fatherId': father, 'motherId': '', 'branchId': 'b1', 'status': '已确认',
            'birth': '1950', 'death': '', 'photo': '', 'spouseIds': [], 'childIds': [],
            'seq': 1, 'extra': {}}


def db_tests(path):
    print('\n== 1. 数据层 ==')
    db = DB(path)
    check('建库成功', os.path.isfile(path), path)

    db.put_books([{'id': 'bk1', 'name': '陈氏族谱', 'updated': 1, 'count': 0},
                  {'id': 'bk2', 'name': '李氏宗谱', 'updated': 2, 'count': 0}])
    check('书库两本', len(db.books()) == 2)

    db.put_doc('bk1', {'meta': {'title': '陈氏族谱'}, 'settings': {'tree': {'rootId': 'p1'}}})
    check('doc 读写', db.doc_get('bk1')['meta']['title'] == '陈氏族谱')

    # 与前端 flushSave 完全一致的一批操作
    p1 = make_person('p1', '陈流云', gen=1)
    p2 = make_person('p2', '陈大郎', 'p1', gen=2)
    res = db.batch([
        {'t': 'put', 'store': 'persons', 'val': dict(p1, bookId='bk1')},
        {'t': 'put', 'store': 'persons', 'val': dict(p2, bookId='bk1')},
        {'t': 'put', 'store': 'kv', 'key': 'doc:bk1', 'val': {'meta': {'title': '陈氏族谱'}}},
        {'t': 'put', 'store': 'kv', 'key': 'books',
         'val': [{'id': 'bk1', 'name': '陈氏族谱', 'updated': 3, 'count': 2}]},
        {'t': 'put', 'store': 'kv', 'key': 'activeBook', 'val': {'id': 'bk1'}},
        {'t': 'getallby', 'store': 'persons', 'book': 'bk1'},
        {'t': 'get', 'store': 'kv', 'key': 'books'},
    ])
    check('批事务返回两个读结果', len(res) == 2, len(res))
    check('按谱取人 = 2', len(res[0]) == 2)
    check('kv books 读回', isinstance(res[1], list) and res[1][0]['id'] == 'bk1')

    check('规范化列可查', db.search_persons('大郎', 'bk1')[0]['gen'] == 2)
    check('世代统计 SQL', db.gen_report('bk1')[1]['total'] == 1)
    check('人数统计', db.stats()['persons'] == 2)

    # 删除（含游标删除路径）
    db.batch([{'t': 'del', 'store': 'persons', 'key': 'p2'}])
    check('删除成员', db.stats()['persons'] == 1)

    # 备份与导出
    bak = db.backup(os.path.join(os.path.dirname(path), '备份'))
    check('备份文件生成', os.path.isfile(bak))
    bundle = db.export_bundle()
    check('导出包含成员', len(bundle['persons']) == 1)

    # 重新导入（模拟换机/迁移）
    db2 = DB(path + '.2.db')
    stat = db2.import_bundle(bundle)
    check('导入统计', stat['persons'] == 1, stat)
    check('导入后书库与导出一致', [b['id'] for b in db2.books()] == [b['id'] for b in bundle['books']])
    check('旧书库已按最新列表清理', len(bundle['books']) == 1, [b['id'] for b in bundle['books']])
    return db


def api_tests(db, web_root):
    print('\n== 2. 服务接口 ==')
    token = 'test-token-123'
    httpd = lyp_api.serve(db, token, web_root, '流云族谱.html', '3.00', 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d' % port

    def get(path, tok=True):
        req = urllib.request.Request(base + path, headers={'X-Lyp-Token': token} if tok else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def post(path, obj, tok=True):
        data = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        h = {'Content-Type': 'application/json'}
        if tok:
            h['X-Lyp-Token'] = token
        req = urllib.request.Request(base + path, data=data, headers=h, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode('utf-8') or '{}')

    st, body = get('/api/health')
    check('健康检查 200', st == 200 and json.loads(body)['ok'])
    st, _ = get('/api/stats', tok=False)
    check('无令牌被拒 403', st == 403, st)

    st, body = get('/api/state?book=bk1')
    state = json.loads(body)
    check('state 返回成员', len(state['persons']) == 1 and state['doc']['meta']['title'] == '陈氏族谱')

    st, j = post('/api/batch', {'ops': [
        {'t': 'put', 'store': 'persons', 'val': dict(make_person('p9', '陈九', 'p1', 3), bookId='bk1')},
        {'t': 'getallby', 'store': 'persons', 'book': 'bk1'}]})
    check('HTTP 批事务', st == 200 and j['ok'] and len(j['results'][0]) == 2, j.get('error', ''))

    st, body = get('/api/export/json?book=bk1')
    check('导出接口', st == 200 and len(json.loads(body)['persons']) == 2)

    st, body = get('/')
    html = body.decode('utf-8', 'ignore')
    check('静态页注入令牌', 'window.__LYP_SQL__=true' in html and token in html)
    check('静态页体积正常', len(html) > 1_000_000, len(html))

    st, body = get('/api/search?q=' + urllib.parse.quote('九') + '&book=bk1')
    check('接口检索', len(json.loads(body)['rows']) == 1)
    httpd.shutdown()
    return port


def main():
    tmp = tempfile.mkdtemp(prefix='lyp_test_')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    start = time.time()
    db = db_tests(os.path.join(tmp, 'liuyunpu.db'))
    api_tests(db, root)
    print('\n用时 %.1fs ｜ 通过 %d ｜ 失败 %d ｜ 临时库 %s' % (time.time() - start, len(OK), len(BAD), tmp))
    if BAD:
        print('失败项：' + ', '.join(BAD))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
