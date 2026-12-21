"""붙여넣은 글에서 유튜브 영상 번호만 골라낸다."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

_URL = re.compile(r"(?:https?://)?(?:[\w-]+\.)*(?:youtube\.com|youtu\.be)/[^\s<>\"']*", re.I)
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


def video_id(url):
    if "://" not in url:
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    path = [p for p in parts.path.split("/") if p]
    found = ""
    if host in ("youtu.be", "www.youtu.be"):
        found = path[0] if path else ""
    elif host in _HOSTS:
        if path[:1] == ["watch"]:
            found = urllib.parse.parse_qs(parts.query).get("v", [""])[0]
        elif len(path) > 1 and path[0] in ("shorts", "live", "embed"):
            found = path[1]
    found = found.rstrip(".,;)")
    return found if _ID.match(found) else None


def parse(text):
    """(영상 번호 목록, 영상이 아닌 유튜브 링크 수). 순서를 지키고 중복은 뺀다."""
    ids, rejected = [], 0
    # 줄바꿈 없이 이어 붙인 링크도 나눠서 읽는다.
    for url in _URL.findall(re.sub(r"(?=https?://)", " ", text)):
        vid = video_id(url)
        if vid is None:
            rejected += 1
        elif vid not in ids:
            ids.append(vid)
    return ids, rejected


def watch_url(vid, start=0):
    # 재생목록 정보는 일부러 붙이지 않는다. 고른 영상만 재생하기 위해서다.
    url = f"https://www.youtube.com/watch?v={vid}"
    return f"{url}&t={int(start)}s" if start >= 5 else url


def fetch_title(vid, timeout=8):
    """유튜브 공식 oEmbed로 제목을 읽는다. 실패하면 None."""
    query = urllib.parse.urlencode({"url": watch_url(vid), "format": "json"})
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?{query}", timeout=timeout) as reply:
            return json.load(reply).get("title") or None
    except (OSError, ValueError, urllib.error.URLError):
        return None
