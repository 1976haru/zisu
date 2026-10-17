"""Per-profile SQLite store. No credentials, cookies, playback history or bots."""
from __future__ import annotations
import os, sqlite3, csv, uuid
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager, closing
from .genres import GENRES

MARKETS = ("JP", "KR")


def data_dir():
    override = os.environ.get("ZISU_DATA_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "ZisuResearchStudio"


def db_path():
    return data_dir() / "zisu_v2.db"


@contextmanager
def connect(path=None):
    p = Path(path or db_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path=None):
    with connect(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS profiles (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            market TEXT NOT NULL CHECK(market IN ('JP','KR')),
            genre TEXT NOT NULL,
            schedule TEXT NOT NULL DEFAULT '07:00,20:00',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS candidates (
            profile_id TEXT NOT NULL,
            video_id TEXT NOT NULL,
            video_title TEXT NOT NULL,
            channel_title TEXT NOT NULL DEFAULT '',
            channel_id TEXT NOT NULL DEFAULT '',
            video_url TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            published_at TEXT NOT NULL DEFAULT '',
            views INTEGER NOT NULL DEFAULT 0,
            country TEXT NOT NULL DEFAULT '',
            keyword TEXT NOT NULL DEFAULT '',
            genre_decision TEXT NOT NULL,
            genre_score INTEGER NOT NULL,
            genre_reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT '미검토',
            notes TEXT NOT NULL DEFAULT '',
            draft TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(profile_id, video_id),
            FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS metrics (
            profile_id TEXT NOT NULL,
            day TEXT NOT NULL,
            all_views INTEGER NOT NULL,
            target_views INTEGER NOT NULL,
            impressions INTEGER NOT NULL,
            ctr REAL NOT NULL,
            avg_minutes REAL NOT NULL,
            subscribers INTEGER NOT NULL,
            PRIMARY KEY (profile_id, day),
            FOREIGN KEY(profile_id) REFERENCES profiles(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_candidates_status ON candidates(profile_id,genre_decision,status);
        """)
        # Add new optional fields to existing V2.1 database without deleting records.
        columns = {r[1] for r in db.execute("PRAGMA table_info(profiles)")}
        for name in ("youtube_channel_id", "youtube_channel_title", "connected_at", "connected_email"):
            if name not in columns:
                db.execute(f"ALTER TABLE profiles ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")


def create_profile(name: str, market: str, genre: str, path=None):
    initialize(path)
    name = (name or "").strip()
    if not 2 <= len(name) <= 70:
        raise ValueError("채널 이름은 2~70자로 입력하세요.")
    if market not in MARKETS or genre not in GENRES:
        raise ValueError("국가와 장르를 확인하세요.")
    ident = uuid.uuid4().hex
    with connect(path) as db:
        db.execute("INSERT INTO profiles(id,name,market,genre) VALUES(?,?,?,?)", (ident,name,market,genre))
    return ident


def list_profiles(path=None):
    initialize(path)
    with connect(path) as db:
        return [dict(x) for x in db.execute("SELECT * FROM profiles ORDER BY created_at,id")]


def get_profile(profile_id,path=None):
    with connect(path) as db:
        x = db.execute("SELECT * FROM profiles WHERE id=?",(profile_id,)).fetchone()
        return dict(x) if x else None


def update_profile(profile_id, *, name, market, genre, path=None):
    if market not in MARKETS or genre not in GENRES:
        raise ValueError("국가와 장르를 확인하세요.")
    if not 2 <= len(name.strip()) <= 70:
        raise ValueError("채널 이름은 2~70자여야 합니다.")
    with connect(path) as db:
        old = db.execute("SELECT market,genre FROM profiles WHERE id=?", (profile_id,)).fetchone()
        if not old:
            raise ValueError("존재하지 않는 채널입니다.")
        count = db.execute("SELECT COUNT(*) FROM candidates WHERE profile_id=?",(profile_id,)).fetchone()[0]
        if count and (old["market"] != market or old["genre"] != genre):
            raise ValueError("이미 후보가 저장된 채널의 국가·장르는 변경할 수 없습니다. 새 프로필을 추가해 주세요.")
        db.execute("UPDATE profiles SET name=?,market=?,genre=? WHERE id=?",(name.strip(),market,genre,profile_id))


def update_schedule(profile_id, schedule, path=None):
    import re
    parts = [s.strip() for s in schedule.split(",") if s.strip()]
    if not parts or len(parts)>6 or any(not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",p) for p in parts):
        raise ValueError("예약 시각은 07:00,20:00 형식으로 최대 6개 입력하세요.")
    with connect(path) as db:
        db.execute("UPDATE profiles SET schedule=? WHERE id=?",(",".join(dict.fromkeys(parts)), profile_id))


def save_candidates(profile_id, rows, path=None):
    from .genres import assess
    profile = get_profile(profile_id, path)
    if not profile:
        raise ValueError("채널 선택이 올바르지 않습니다.")
    values = []
    stats = {"적합":0,"검토":0,"제외":0}
    for row in rows:
        vid = str(row.get("video_id", ""))
        if len(vid) != 11 or not all(ch.isalnum() or ch in "-_" for ch in vid):
            continue
        verdict = assess(profile["genre"],str(row.get("video_title", "")),str(row.get("description", "")))
        stats[verdict.decision] += 1
        if verdict.decision == "제외":
            continue
        values.append((profile_id,vid,str(row.get("video_title", "")),str(row.get("channel_title", "")),
            str(row.get("channel_id", "")),f"https://www.youtube.com/watch?v={vid}",str(row.get("description", "")),
            str(row.get("published_at", "")),int(row.get("views",0) or 0),str(row.get("country", "")),
            str(row.get("keyword", "")),verdict.decision,verdict.score,verdict.reason))
    with connect(path) as db:
        db.executemany("""INSERT INTO candidates(profile_id,video_id,video_title,channel_title,channel_id,
          video_url,description,published_at,views,country,keyword,genre_decision,genre_score,genre_reason)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(profile_id,video_id) DO UPDATE SET
          video_title=excluded.video_title,channel_title=excluded.channel_title,
          channel_id=excluded.channel_id,views=excluded.views,description=excluded.description,
          country=excluded.country,keyword=excluded.keyword,published_at=excluded.published_at,
          genre_reason=CASE WHEN candidates.genre_decision='수동 승인' THEN candidates.genre_reason ELSE excluded.genre_reason END,
          genre_score=CASE WHEN candidates.genre_decision='수동 승인' THEN candidates.genre_score ELSE excluded.genre_score END,
          genre_decision=CASE WHEN candidates.genre_decision='수동 승인' THEN candidates.genre_decision ELSE excluded.genre_decision END,
          updated_at=CURRENT_TIMESTAMP""", values)
    return stats


def list_candidates(profile_id, query="", decision="전체", path=None):
    if not profile_id:
        return []
    sql = "SELECT * FROM candidates WHERE profile_id=?"
    vals = [profile_id]
    if decision != "전체":
        sql += " AND genre_decision=?"
        vals.append(decision)
    if query.strip():
        sql += " AND (video_title LIKE ? OR channel_title LIKE ? OR keyword LIKE ?)"
        vals.extend(["%"+query.strip()+"%"]*3)
    sql += " ORDER BY genre_score DESC,updated_at DESC,video_id DESC"
    with connect(path) as db:
        return [dict(x) for x in db.execute(sql,vals)]


def get_candidate(profile_id,video_id,path=None):
    with connect(path) as db:
        item=db.execute("SELECT * FROM candidates WHERE profile_id=? AND video_id=?",(profile_id,video_id)).fetchone()
        return dict(item) if item else None


def update_candidate(profile_id,video_id,status,notes,draft,path=None):
    if status not in ("미검토","검토 중","보관","완료"):
        raise ValueError("잘못된 후보 상태입니다.")
    with connect(path) as db:
        result=db.execute("UPDATE candidates SET status=?,notes=?,draft=?,updated_at=CURRENT_TIMESTAMP WHERE profile_id=? AND video_id=?",(status,notes,draft,profile_id,video_id))
        return result.rowcount == 1


def approve_review(profile_id, video_id, reason, path=None):
    if len((reason or "").strip()) < 20:
        raise ValueError("장르 예외 승인 사유를 20자 이상 적어주세요.")
    with connect(path) as db:
        row=db.execute("SELECT genre_decision FROM candidates WHERE profile_id=? AND video_id=?",(profile_id,video_id)).fetchone()
        if not row or row[0]!="검토":
            raise ValueError("검토 대상 영상만 수동 승인할 수 있습니다.")
        db.execute("UPDATE candidates SET genre_decision='수동 승인', genre_reason=?,updated_at=CURRENT_TIMESTAMP WHERE profile_id=? AND video_id=?",("운영자 확인: "+reason.strip(),profile_id,video_id))


def upsert_metric(profile_id, day, all_views,target_views,impressions,ctr,avg_minutes,subscribers,path=None):
    if not get_profile(profile_id,path): raise ValueError("먼저 채널을 선택하세요.")
    if datetime.strptime(day,"%Y-%m-%d").strftime("%Y-%m-%d") != day:
        raise ValueError("날짜 형식을 확인하세요.")
    if any(x<0 for x in (all_views,target_views,impressions,ctr,avg_minutes,subscribers)) or target_views>all_views or ctr>100:
        raise ValueError("조회수·CTR·평균 시청시간 값을 확인하세요.")
    with connect(path) as db:
        db.execute("""INSERT INTO metrics VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(profile_id,day) DO UPDATE SET
            all_views=excluded.all_views,target_views=excluded.target_views,impressions=excluded.impressions,
            ctr=excluded.ctr,avg_minutes=excluded.avg_minutes,subscribers=excluded.subscribers""",
            (profile_id,day,all_views,target_views,impressions,ctr,avg_minutes,subscribers))


def list_metrics(profile_id,path=None):
    if not profile_id: return []
    with connect(path) as db:
        return [dict(x) for x in db.execute("SELECT * FROM metrics WHERE profile_id=? ORDER BY day DESC",(profile_id,))]


def export_csv(profile_id, kind, target,path=None):
    if kind not in ("candidates","metrics"):
        raise ValueError("잘못된 내보내기 항목입니다.")
    with connect(path) as db:
        cursor=db.execute(f"SELECT * FROM {kind} WHERE profile_id=?",(profile_id,))
        heads=[c[0] for c in cursor.description]
        rows=cursor.fetchall()
    with open(target,"w",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f)
        writer.writerow(heads)
        writer.writerows([tuple(r) for r in rows])
    return len(rows)


def backup(target,path=None):
    initialize(path)
    with connect(path) as source, closing(sqlite3.connect(target)) as destination:
        source.backup(destination)


def bind_youtube_channel(profile_id, channel_id, channel_title, email="", path=None):
    if channel_id and not (channel_id.startswith("UC") and len(channel_id) > 4):
        raise ValueError("잘못된 YouTube 채널 ID입니다.")
    if not channel_title.strip():
        raise ValueError("YouTube 채널명이 비어 있습니다.")
    with connect(path) as db:
        cur=db.execute("UPDATE profiles SET youtube_channel_id=?, youtube_channel_title=?, connected_email=?, connected_at=CURRENT_TIMESTAMP WHERE id=?",
            (channel_id,channel_title,email,profile_id))
        if cur.rowcount!=1:
            raise ValueError("연결할 프로필이 없습니다.")


def unbind_youtube_channel(profile_id,path=None):
    with connect(path) as db:
        db.execute("UPDATE profiles SET youtube_channel_id='', youtube_channel_title='', connected_email='', connected_at='' WHERE id=?",(profile_id,))
