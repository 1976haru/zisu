"""채널 계정마다 따로 분리된 크롬 창을 열고 닫는다.

유튜브 페이지를 조작하지 않는다. 주소로 창을 열고, 창 제목을 읽고, 창을 닫을 뿐이다.
로그인은 사용자가 진짜 크롬 창에서 직접 한다.
"""
import ctypes
import os
import re
import subprocess
from ctypes import wintypes
from pathlib import Path

WM_CLOSE = 0x0010


class BrowserError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 안내문."""


def find_browser():
    roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for tail in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
        for root in filter(None, roots):
            path = Path(root) / tail
            if path.exists():
                return path
    return None


def clean_title(raw):
    """창 제목에서 영상 제목만 꺼낸다. 영상 제목이 아직 없으면 빈 글자."""
    title = re.sub(r" - (Google Chrome|Chrome|Microsoft.? ?Edge)$", "", raw).strip()
    if not title.endswith(" - YouTube"):
        return ""
    return re.sub(r"^\(\d+\+?\)\s*", "", title[: -len(" - YouTube")]).strip()


def _windows(pid):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(wintypes.HWND(hwnd)):
            text = ctypes.create_unicode_buffer(1024)
            user32.GetWindowTextW(wintypes.HWND(hwnd), text, 1024)
            if text.value:
                found.append((hwnd, text.value))
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return found


class Browser:
    """한 번에 창 하나만 관리한다."""

    def __init__(self, executable=None):
        self.executable = executable or find_browser()
        self.process = None

    @staticmethod
    def in_use(folder):
        lock = Path(folder) / "lockfile"
        if not lock.exists():
            return False
        try:
            with open(lock, "r+b"):
                return False
        except OSError:
            return True

    def open(self, folder, url):
        if self.executable is None:
            raise BrowserError("크롬을 찾지 못했어요. 크롬을 설치한 뒤 다시 눌러 주세요.")
        if self.alive() or self.in_use(folder):
            raise BrowserError("이 채널의 유튜브 창이 이미 열려 있어요. 그 창을 닫고 다시 눌러 주세요.")
        Path(folder).mkdir(parents=True, exist_ok=True)
        try:
            self.process = subprocess.Popen([
                str(self.executable), f"--user-data-dir={folder}", "--no-first-run",
                "--no-default-browser-check", "--disable-background-mode",
                "--autoplay-policy=no-user-gesture-required", "--window-size=1100,760",
                "--new-window", url,
            ])
        except OSError as error:
            raise BrowserError("크롬 창을 열지 못했어요. 크롬이 잘 열리는지 확인해 주세요.") from error

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def title(self):
        if not self.alive():
            return ""
        titles = [clean_title(text) for _, text in _windows(self.process.pid)]
        return next((t for t in titles if t), "")

    def close(self):
        """X 단추를 누른 것처럼 닫아 로그인과 시청 기록이 정상 저장되게 한다."""
        if self.alive():
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            for hwnd, _ in _windows(self.process.pid):
                user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)

    def force_close(self):
        if self.alive():
            self.process.terminate()


def keep_awake(on):
    """재생 중에는 PC가 절전으로 들어가지 않게 한다."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000003 if on else 0))
