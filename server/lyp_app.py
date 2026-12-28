# -*- coding: utf-8 -*-
"""
流云族谱 · 启动器（Python 桌面外壳）

启动流程
--------
1. 定位安装目录（exe 所在目录），数据统一落在 <安装目录>\\bak\\liuyunpu.db；
   安装目录不可写时自动退到 %LOCALAPPDATA%\\流云族谱\\。
2. 已有实例在跑：直接唤起界面，不再启动第二个服务。
3. 未运行：起本地服务（127.0.0.1 随机端口 + 随机令牌），用 Edge/Chrome 应用窗口打开。

用法
----
  流云族谱.exe                正常启动（无控制台）
  流云族谱.exe --no-browser   只起服务（调试）
  流云族谱.exe --port 8899    指定端口
  流云族谱.exe --db D:\\x.db  指定数据库（测试用）
  流云族谱.exe --headless     起服务并阻塞（供自动化脚本）
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))


def app_root() -> str:
    """程序根目录：打包后为 exe 所在目录，源码运行为工程根目录。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(HERE)          # server/ 的上一级（工程根）


def guess_version(root: str) -> str:
    for name in ('version.txt', os.path.join('_installer', 'version.txt')):
        p = os.path.join(root, name)
        try:
            if os.path.isfile(p):
                with open(p, 'r', encoding='utf-8') as f:
                    v = f.read().strip()
                if v:
                    return v
        except Exception:
            pass
    return '3.00'


def data_dir(root: str) -> str:
    """程序目录\\bak；不可写则退到用户目录。"""
    cand = os.path.join(root, 'bak')
    try:
        os.makedirs(cand, exist_ok=True)
        probe = os.path.join(cand, '.w')
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('1')
        os.remove(probe)
        return cand
    except Exception:
        base = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), '流云族谱')
        os.makedirs(base, exist_ok=True)
        return base


def alive(port: int, token: str) -> bool:
    try:
        req = urllib.request.Request('http://127.0.0.1:%d/api/health' % port,
                                     headers={'X-Lyp-Token': token})
        with urllib.request.urlopen(req, timeout=1.2) as r:
            return r.status == 200
    except Exception:
        return False


def find_browser():
    """按优先级找 Chromium 内核浏览器，用 --app 无地址栏窗口打开。"""
    cands = [
        os.path.join(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)'),
                     r'Microsoft\Edge\Application\msedge.exe'),
        os.path.join(os.environ.get('PROGRAMFILES', r'C:\Program Files'),
                     r'Microsoft\Edge\Application\msedge.exe'),
        os.path.join(os.environ.get('PROGRAMFILES', r'C:\Program Files'),
                     r'Google\Chrome\Application\chrome.exe'),
        os.path.join(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)'),
                     r'Google\Chrome\Application\chrome.exe'),
        os.path.join(os.environ.get('LOCALAPPDATA', ''), r'Google\Chrome\Application\chrome.exe'),
    ]
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return ''


def _launch(browser_exe: str, args, root: str, prof: str):
    try:
        if prof:
            args = args + ['--user-data-dir=' + prof]
        subprocess.Popen([browser_exe] + args, close_fds=True, cwd=root)
        return True
    except Exception:
        return False


def _profile(root: str) -> str:
    prof = os.path.join(root, 'bak', 'UserData')
    try:
        os.makedirs(os.path.join(prof, 'Default'), exist_ok=True)
    except Exception:
        return ''
    return prof


def open_ui(url: str, root: str):
    """新版界面：由本地服务以 http 提供，Edge/Chrome 应用窗口打开。"""
    exe = find_browser()
    prof = _profile(root)
    args = ['--app=' + url, '--no-first-run', '--no-default-browser-check', '--disable-sync',
            '--disable-background-networking', '--disable-component-update', '--disable-breakpad',
            '--allow-file-access-from-files', '--window-size=1500,960']
    if exe and _launch(exe, args, root, prof):
        return True
    try:
        webbrowser.open(url)
        return True
    except Exception:
        return False


def open_migrate(page_path: str, port: int, token: str, next_url: str, root: str):
    """首次升级：用 file:// 打开迁移引导页（同源才能读到旧 IndexedDB）。"""
    page_url = 'file:///' + urllib.parse.quote(page_path.replace('\\', '/'))
    q = '?port=%d&token=%s&next=%s' % (port, token, urllib.parse.quote(next_url, safe=''))
    exe = find_browser()
    prof = _profile(root)
    args = ['--app=' + page_url + q, '--no-first-run', '--no-default-browser-check',
            '--disable-sync', '--allow-file-access-from-files', '--window-size=1000,760']
    if exe and _launch(exe, args, root, prof):
        return True
    try:
        webbrowser.open(page_url + q)
        return True
    except Exception:
        return False


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = app_root()
    ver = guess_version(root)
    port = 8971                      # 固定端口：保证 localStorage 的设置与旧版一致可复用
    db_path = ''
    no_browser = '--no-browser' in argv
    headless = '--headless' in argv
    for i, a in enumerate(argv):
        if a == '--port' and i + 1 < len(argv):
            port = int(argv[i + 1])
        if a == '--db' and i + 1 < len(argv):
            db_path = argv[i + 1]

    ddir = data_dir(root)
    db_path = db_path or os.path.join(ddir, 'liuyunpu.db')

    # 单实例：已有服务活着就直接唤起界面
    lock = os.path.join(ddir, 'server.json')
    if os.path.isfile(lock):
        try:
            with open(lock, 'r', encoding='utf-8') as f:
                info = json.load(f)
            if info.get('port') and info.get('token') and alive(int(info['port']), info['token']):
                if not headless:
                    open_ui('http://127.0.0.1:%d/?t=%s' % (int(info['port']), info['token']), root)
                    return 0
        except Exception:
            pass

    from server.lyp_db import DB
    from server import lyp_api

    db = DB(db_path)
    web_root = root
    index_name = '流云族谱.html'
    if not os.path.isfile(os.path.join(root, index_name)):
        alt = os.path.join(root, 'web', index_name)
        if os.path.isfile(alt):
            web_root = os.path.join(root, 'web')
        else:
            print('找不到界面文件：' + index_name)
            return 2

    token = secrets.token_hex(16)
    try:
        httpd = lyp_api.serve(db, token, web_root, index_name, ver, port)
    except OSError:
        httpd = lyp_api.serve(db, token, web_root, index_name, ver, 0)   # 端口被占用时退回随机端口
    real_port = httpd.server_address[1]
    url = 'http://127.0.0.1:%d/?t=%s' % (real_port, token)
    try:
        with open(lock, 'w', encoding='utf-8') as f:
            json.dump({'pid': os.getpid(), 'port': real_port, 'token': token,
                       'db': db_path, 'ver': ver}, f, ensure_ascii=False)
    except Exception:
        pass

    t = threading.Thread(target=httpd.serve_forever, name='lyp-http', daemon=True)
    t.start()

    if not headless:
        if not no_browser:
            empty = db.stats()['persons'] == 0 and not db.books()
            if empty:
                # 首次升级：先把浏览器里的旧谱迁进来（同一个浏览器配置，源仍是 file://）
                from server import migrate_page
                page = migrate_page.write_page(os.path.join(root, '迁移工具.html'))
                if not open_migrate(page, real_port, token, url, root):
                    open_ui(url, root)
                else:
                    def _fallback():
                        time.sleep(45)
                        if db.stats()['persons'] == 0:
                            open_ui(url, root)
                    threading.Thread(target=_fallback, daemon=True).start()
            else:
                open_ui(url, root)
    else:
        print('LISTEN %d TOKEN %s DB %s' % (real_port, token, db_path))
        sys.stdout.flush()

    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            httpd.shutdown()
        except Exception:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
