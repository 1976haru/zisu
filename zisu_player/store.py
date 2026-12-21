"""채널 계정, 영상 목록, 시청 기록 저장. 예전 ZISU 데이터와는 다른 폴더를 쓴다."""
import datetime as dt
import os
import shutil
import sqlite3
from pathlib import Path

DEFAULT_DAILY_MINUTES = 120


def data_dir():
    custom = os.environ.get("ZISU_PLAYER_DATA")
    return Path(custom) if custom else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ZisuPlayer"


def today():
    return dt.date.today().isoformat()


class Store:
    def __init__(self, folder=None):
        self.folder = Path(folder or data_dir())
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.folder / "player.db")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts(
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, genre TEXT NOT NULL DEFAULT '',
                logged_in INTEGER NOT NULL DEFAULT 0, daily_minutes INTEGER NOT NULL DEFAULT 120);
            -- source: 지금은 'manual'(직접 붙여넣기)뿐. 2단계 자동 수집이 'auto'로 같은 목록에 넣는다.
            CREATE TABLE IF NOT EXISTS videos(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                video_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', minutes INTEGER NOT NULL,
                watched REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'waiting',
                source TEXT NOT NULL DEFAULT 'manual', UNIQUE(account_id, video_id));
            CREATE TABLE IF NOT EXISTS watch_log(
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                day TEXT NOT NULL, seconds REAL NOT NULL, PRIMARY KEY(account_id, day));
            CREATE TABLE IF NOT EXISTS home_checks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                day TEXT NOT NULL, matched INTEGER NOT NULL);
            """
        )
        self.db.commit()

    def close(self):
        self.db.close()

    def _run(self, sql, *args):
        with self.db:
            return self.db.execute(sql, args)

    # 채널 계정
    def accounts(self):
        return self.db.execute("SELECT * FROM accounts ORDER BY id").fetchall()

    def account(self, account_id):
        return self.db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()

    def add_account(self, name, genre=""):
        return self._run(
            "INSERT INTO accounts(name, genre, daily_minutes) VALUES(?,?,?)",
            name.strip(), genre.strip(), DEFAULT_DAILY_MINUTES,
        ).lastrowid

    def update_account(self, account_id, name, genre, daily_minutes):
        self._run("UPDATE accounts SET name=?, genre=?, daily_minutes=? WHERE id=?",
                  name.strip(), genre.strip(), daily_minutes, account_id)

    def set_logged_in(self, account_id, value=True):
        self._run("UPDATE accounts SET logged_in=? WHERE id=?", int(value), account_id)

    def browser_dir(self, account_id):
        return self.folder / "accounts" / str(int(account_id))

    def remove_account(self, account_id):
        """목록과 이 PC에 저장된 로그인 정보를 지운다. 유튜브 계정은 건드리지 않는다."""
        folder = self.browser_dir(account_id)
        if folder.exists():
            shutil.rmtree(folder)
        self._run("DELETE FROM accounts WHERE id=?", account_id)

    # 영상
    def videos(self, account_id):
        return self.db.execute(
            "SELECT * FROM videos WHERE account_id=? ORDER BY status!='waiting', id", (account_id,)).fetchall()

    def waiting(self, account_id):
        return [v for v in self.videos(account_id) if v["status"] == "waiting"]

    def add_videos(self, account_id, ids, minutes, source="manual"):
        """새로 들어간 영상 번호만 돌려준다. 이미 있거나 본 영상은 다시 넣지 않는다."""
        return [vid for vid in ids if self._run(
            "INSERT OR IGNORE INTO videos(account_id, video_id, minutes, source) VALUES(?,?,?,?)",
            account_id, vid, minutes, source).rowcount]

    def set_title(self, vid, title):
        self._run("UPDATE videos SET title=? WHERE video_id=?", title, vid)

    def set_status(self, row_id, status):
        self._run("UPDATE videos SET status=? WHERE id=?", status, row_id)

    def remove_video(self, row_id):
        self._run("DELETE FROM videos WHERE id=?", row_id)

    # 기록
    def add_watched(self, account_id, row_id, seconds):
        with self.db:
            self.db.execute("UPDATE videos SET watched=watched+? WHERE id=?", (seconds, row_id))
            self.db.execute(
                "INSERT INTO watch_log VALUES(?,?,?) ON CONFLICT(account_id, day) "
                "DO UPDATE SET seconds=seconds+excluded.seconds", (account_id, today(), seconds))

    def seconds_today(self, account_id):
        row = self.db.execute(
            "SELECT seconds FROM watch_log WHERE account_id=? AND day=?", (account_id, today())).fetchone()
        return row["seconds"] if row else 0.0

    def add_home_check(self, account_id, matched):
        self._run("INSERT INTO home_checks(account_id, day, matched) VALUES(?,?,?)", account_id, today(), matched)

    def home_checks(self, account_id):
        return self.db.execute(
            "SELECT day, matched FROM home_checks WHERE account_id=? ORDER BY id", (account_id,)).fetchall()
