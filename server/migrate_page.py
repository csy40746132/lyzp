# -*- coding: utf-8 -*-
"""流云族谱 · 旧版数据迁移引导页（file:// 打开）

为什么要有这个页面：
  V2.x 把族谱存在浏览器的 IndexedDB 里，源是 file://；V3 把数据存进 SQLite，
  界面改由本地服务以 http://127.0.0.1 提供。跨源 fetch 会被浏览器的私有网络策略拦截，
  所以这里用「表单提交 + 隐藏 iframe」把数据 POST 给本地服务——表单提交不受 CORS 限制。

流程：
  1. 读出 file:// 源下的 IndexedDB（persons / media / books / doc:*）与 localStorage；
  2. 用表单 POST 到 http://127.0.0.1:端口/import；
  3. 服务写入 SQLite 后回一段脚本 postMessage 给本页；
  4. 本页跳转到新版界面（http）。
"""

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>流云族谱 · 迁移旧数据</title>
<style>
  body{margin:0;font:15px/1.85 "Microsoft YaHei",system-ui;background:#f6f4ef;color:#241f19}
  .wrap{max-width:760px;margin:7vh auto;background:#fff;border:1px solid #e2dbcd;border-radius:14px;
        padding:26px 32px;box-shadow:0 10px 30px rgba(60,45,20,.08)}
  h1{font-size:20px;margin:0 0 4px}
  .sub{color:#8b7f6b;font-size:13px;margin-bottom:16px}
  .box{background:#faf8f3;border:1px solid #ece5d6;border-radius:10px;padding:14px 16px;font-size:13.5px;white-space:pre-wrap;min-height:70px}
  .bar{height:8px;background:#eee7d8;border-radius:5px;overflow:hidden;margin:14px 0 6px}
  .bar i{display:block;height:100%;width:0;background:#2f75d0;transition:width .3s}
  .ok{color:#1f7a45}.err{color:#b3261e}
  .foot{margin-top:14px;font-size:12.5px;color:#9a8f7c}
  iframe{display:none}
  button{margin-top:14px;padding:8px 18px;border:1px solid #2f75d0;background:#2f75d0;color:#fff;
         border-radius:8px;font-size:14px;cursor:pointer}
  button[disabled]{opacity:.5;cursor:default}
</style>
</head>
<body>
<div class="wrap">
  <h1>流云族谱 · 正在迁移旧数据</h1>
  <div class="sub">把上一版浏览器里的族谱搬进新的 SQLite 数据库。只读取，不删除，原数据仍保留。</div>
  <div class="bar"><i id="bar"></i></div>
  <div class="box" id="log">正在读取旧版数据……</div>
  <button id="go" style="display:none">进入新版界面</button>
  <div class="foot" id="foot"></div>
  <iframe name="sink" id="sink"></iframe>
  <form id="f" method="post" target="sink" style="display:none">
    <input type="hidden" name="token" id="ftoken">
    <input type="hidden" name="kind" value="idb">
    <textarea name="payload" id="fpayload"></textarea>
  </form>
</div>
<script>
const Q = new URLSearchParams(location.search);
const PORT = Q.get('port') || '8971';
const TOKEN = Q.get('token') || '';
const NEXT = Q.get('next') || ('http://127.0.0.1:' + PORT + '/?t=' + TOKEN);
const logEl = document.getElementById('log'), barEl = document.getElementById('bar'), footEl = document.getElementById('foot');
let finished = false;
function log(s, cls) { logEl.innerHTML += '\n' + (cls ? '<span class="' + cls + '">' + s + '</span>' : s); }
function pct(p) { barEl.style.width = Math.max(0, Math.min(100, p)) + '%'; }
function finish(ok, msg) {
  finished = true;
  pct(100);
  log(msg, ok ? 'ok' : 'err');
  footEl.textContent = ok ? '3 秒后自动进入新版界面……' : '可以关闭本页：新版里用「导入 → 数据包 / 完整备份」也能把旧数据导进来。';
  const btn = document.getElementById('go');
  btn.style.display = ok ? 'inline-block' : 'none';
  btn.onclick = () => { location.href = NEXT; };
  if (ok) setTimeout(() => { location.href = NEXT; }, 3000);
}
function openLegacy() {
  return new Promise(res => {
    let req;
    try { req = indexedDB.open('liuyunpu_db'); } catch (e) { return res(null); }
    req.onupgradeneeded = () => { try { req.transaction.abort(); } catch (e) {} };
    req.onsuccess = () => res(req.result);
    req.onerror = () => res(null);
    req.onblocked = () => res(null);
    setTimeout(() => res(null), 5000);
  });
}
async function dumpIdb() {
  const db = await openLegacy();
  if (!db || !db.objectStoreNames || !db.objectStoreNames.length) return null;
  const names = Array.from(db.objectStoreNames);
  const out = { books: [], activeBook: '', docs: {}, persons: [], media: [] };
  const tx = db.transaction(names, 'readonly');
  const all = n => new Promise(res => {
    if (names.indexOf(n) < 0) return res([]);
    const r = tx.objectStore(n).getAll();
    r.onsuccess = () => res(r.result || []);
    r.onerror = () => res([]);
  });
  const kvRows = () => new Promise(res => {
    if (names.indexOf('kv') < 0) return res([]);
    const rows = [], r = tx.objectStore('kv').openCursor();
    r.onsuccess = e => { const c = e.target.result; if (c) { rows.push({ k: c.key, v: c.value }); c.continue(); } else res(rows); };
    r.onerror = () => res([]);
  });
  out.persons = await all('persons');
  out.media = await all('media');
  (await kvRows()).forEach(it => {
    if (it.k === 'books') out.books = it.v || [];
    else if (it.k === 'activeBook') out.activeBook = (it.v && it.v.id) || '';
    else if (it.k === 'doc') out.docs['bk_main'] = it.v;
    else if (typeof it.k === 'string' && it.k.indexOf('doc:') === 0) out.docs[it.k.slice(4)] = it.v;
  });
  db.close();
  if (!out.books.length && (out.persons.length || out.docs['bk_main'])) {
    const d = out.docs['bk_main'] || {};
    out.books = [{ id: 'bk_main', name: (d.meta && d.meta.title) || '我的族谱', updated: Date.now(), count: out.persons.length }];
    out.activeBook = 'bk_main';
    out.persons.forEach(p => { if (!p.bookId) p.bookId = 'bk_main'; });
    out.media.forEach(m => { if (!m.bookId) m.bookId = 'bk_main'; });
  }
  return out;
}
function dumpLocalStorage() {
  const ls = {};
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.indexOf('lyp') === 0) ls[k] = localStorage.getItem(k);
    }
  } catch (e) {}
  return ls;
}
function post(body) {
  return new Promise((res, rej) => {
    const onMsg = ev => {
      if (ev.source !== document.getElementById('sink').contentWindow) return;
      window.removeEventListener('message', onMsg);
      res(typeof ev.data === 'string' ? JSON.parse(ev.data) : ev.data);
    };
    window.addEventListener('message', onMsg);
    const f = document.getElementById('f');
    f.action = 'http://127.0.0.1:' + PORT + '/import';     // 必须显式指定，否则会提交回 file:// 自身
    document.getElementById('ftoken').value = TOKEN;
    document.getElementById('fpayload').value = JSON.stringify(body);
    f.submit();
    setTimeout(() => { window.removeEventListener('message', onMsg); rej(new Error('等待服务响应超时')); }, 180000);
  });
}
(async () => {
  try {
    const legacy = await dumpIdb();
    pct(25);
    if (!legacy || (!legacy.persons.length && !legacy.books.length)) {
      log('没有在本机找到旧版流云族谱数据。');
      finish(true, '新版将以空谱开始；需要时可在「导入」里选择以前的备份。');
      return;
    }
    log('读到旧数据：族谱 ' + legacy.books.length + ' 套、成员 ' + legacy.persons.length + ' 人、图片 ' + legacy.media.length + ' 张。');
    pct(45);
    const ls = dumpLocalStorage();
    const r = await post({ token: TOKEN, replace: true, legacy: legacy, local: ls });
    pct(90);
    if (!r || !r.ok) throw new Error((r && r.error) || '写入失败');
    finish(true, '迁移完成：' + (r.stat ? r.stat.persons : legacy.persons.length) + ' 位成员已写入 SQLite 数据库。');
  } catch (e) {
    finish(false, '迁移失败：' + (e && e.message ? e.message : e));
  }
})();
</script>
</body>
</html>
"""


def write_page(path: str):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(PAGE)
    return path
