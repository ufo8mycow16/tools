#!/usr/bin/env python3
"""Third Moon Audiobook Studio - desktop app window (Vision / Linux).

Starts the studio's engine with Chatterbox's Python, then shows it in its own window
(Qt WebEngine) instead of a browser tab. Closing the window shuts the studio down,
unless audio is still being made - then it asks whether to keep going in the background.
The phone can still connect over Wi-Fi while the studio is running.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PyQt6.QtCore import QUrl, QTimer, Qt
from PyQt6.QtGui import QIcon, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineDownloadRequest

APP_DIR = Path(__file__).resolve().parent
PORT = 8765
URL = f'http://localhost:{PORT}/'
CHATTERBOX_PY = Path.home() / 'ChatterboxTurbo' / 'venv' / 'bin' / 'python'


def server_up():
    try:
        urllib.request.urlopen(URL, timeout=1).read(1)
        return True
    except Exception:
        return False


def busy_jobs():
    try:
        with urllib.request.urlopen(URL + 'api/jobs', timeout=2) as r:
            jobs = json.loads(r.read()).get('jobs', [])
        return [j for j in jobs if j.get('status') in ('running', 'queued')]
    except Exception:
        return []


class Page(QWebEnginePage):
    """Links to other sites open in the normal browser; the studio itself stays in the window."""
    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if url.host() not in ('localhost', '127.0.0.1') and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        # target=_blank links: open outside if external, else in this window
        page = Page(self.profile(), self)
        page.urlChanged.connect(lambda u: (self.setUrl(u) if u.host() in ('localhost', '127.0.0.1') else QDesktopServices.openUrl(u), page.deleteLater()))
        return page


class Window(QMainWindow):
    def __init__(self, server_proc):
        super().__init__()
        self.server_proc = server_proc
        self.setWindowTitle('Third Moon Audiobook Studio')
        self.setWindowIcon(QIcon(str(APP_DIR / 'web' / 'icon.svg')))
        self.resize(1400, 900)
        self.view = QWebEngineView(self)
        self.view.setPage(Page(self.view.page().profile(), self.view))
        self.view.page().profile().downloadRequested.connect(self.download)
        self.setCentralWidget(self.view)
        self.view.setUrl(QUrl(URL))
        # F5 / Ctrl+R reload, like a browser
        for key in ('F5', 'Ctrl+R'):
            QShortcut(QKeySequence(key), self, activated=self.view.reload)

    def download(self, item: QWebEngineDownloadRequest):
        target = Path.home() / 'Downloads'
        target.mkdir(exist_ok=True)
        item.setDownloadDirectory(str(target))
        item.accept()
        item.isFinishedChanged.connect(lambda: self.statusBar().showMessage(
            f'Saved to Downloads: {item.downloadFileName()}', 8000) if item.isFinished() else None)

    def closeEvent(self, e):
        if self.server_proc is not None:
            if busy_jobs():
                ans = QMessageBox.question(
                    self, 'Still making audio',
                    'The studio is still working on a book.\n\nKeep making the audio in the background?\n'
                    '(Choose No to stop everything now.)',
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
                if ans == QMessageBox.StandardButton.Cancel:
                    e.ignore()
                    return
                if ans == QMessageBox.StandardButton.Yes:
                    e.accept()
                    return
            try:
                self.server_proc.send_signal(signal.SIGINT)
                self.server_proc.wait(timeout=8)
            except Exception:
                self.server_proc.kill()
        e.accept()


def main():
    # Software drawing: the studio is a plain 2D page, and it keeps the graphics card free for Chatterbox.
    os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-gpu --autoplay-policy=no-user-gesture-required')
    app = QApplication(sys.argv)
    app.setApplicationName('Third Moon Audiobook Studio')
    app.setDesktopFileName('third-moon-audiobook-studio')

    proc = None
    if not server_up():
        (APP_DIR / 'data').mkdir(exist_ok=True)
        env = dict(os.environ, PYTHONUTF8='1', AUDIOBOOK_NO_BROWSER='1')
        py = str(CHATTERBOX_PY) if CHATTERBOX_PY.exists() else sys.executable
        log = open(APP_DIR / 'data' / 'server.log', 'a')
        proc = subprocess.Popen([py, '-m', 'app'], cwd=str(APP_DIR), env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        for _ in range(80):
            if server_up():
                break
            time.sleep(0.25)

    w = Window(proc)
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
