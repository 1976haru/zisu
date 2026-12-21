"""재생 순서와 시간을 관리한다. 화면과 분리되어 있어 크롬 없이도 시험할 수 있다."""
from .browser import BrowserError
from .links import watch_url

LOAD_TIMEOUT = 45      # 이 시간 안에 영상 제목이 안 나오면 재생할 수 없는 영상으로 본다
SETTLE = 8             # 제목이 이만큼 그대로면 지금 영상의 제목으로 기억한다
CHANGE_GRACE = 20      # 다른 영상으로 바뀐 뒤 이만큼 기다렸다가 다음 링크로 간다
CLOSE_TIMEOUT = 12
SAVE_EVERY = 5


class Engine:
    IDLE, LOADING, PLAYING, CLOSING = "idle", "loading", "playing", "closing"

    def __init__(self, store, browser, notify=lambda text: None):
        self.store, self.browser, self.notify = store, browser, notify
        self.state, self.account_id, self.video = self.IDLE, None, None
        self._reset()

    def _reset(self):
        self.timer = self.unsaved = self.settled = self.changed = 0.0
        self.baseline = self.last_title = ""
        self.watched = 0.0

    @property
    def running(self):
        return self.state != self.IDLE

    @property
    def goal(self):
        return self.video["minutes"] * 60 if self.video else 0

    def start(self, account_id):
        if self.running:
            return
        self.account_id, self.failures = account_id, 0
        self._next()

    def _limit_left(self):
        limit = self.store.account(self.account_id)["daily_minutes"] * 60
        return limit - self.store.seconds_today(self.account_id) - self.unsaved

    def _next(self):
        self._reset()
        waiting = self.store.waiting(self.account_id)
        if not waiting:
            return self._finish("목록에 있는 영상을 모두 봤어요. ‘홈 추천 점검’으로 달라졌는지 확인해 보세요.")
        if self._limit_left() <= 0:
            return self._finish("오늘 정한 시청 시간을 모두 채웠어요. 나머지는 내일 이어서 볼 수 있어요.")
        self.video = waiting[0]
        self.watched = self.video["watched"]
        try:
            self.browser.open(self.store.browser_dir(self.account_id),
                              watch_url(self.video["video_id"], self.watched))
        except BrowserError as error:
            return self._finish(str(error))
        self.state = self.LOADING

    def _finish(self, message=""):
        self.state, self.video = self.IDLE, None
        if message:
            self.notify(message)

    def _save(self):
        if self.unsaved and self.video:
            self.store.add_watched(self.account_id, self.video["id"], self.unsaved)
        self.unsaved = 0.0

    def _close_then(self, action, message=""):
        self._save()
        self._after, self._message = action, message
        self.state, self.timer = self.CLOSING, 0.0
        self.browser.close()

    def stop(self, message="멈췄어요. 다시 시작하면 보던 곳부터 이어집니다."):
        if self.running:
            self._close_then("stop", message)

    def skip(self):
        if self.state in (self.LOADING, self.PLAYING):
            self._complete("done")

    def _complete(self, status, message=""):
        self.store.set_status(self.video["id"], status)
        self._close_then("next", message)

    def keep_watching(self):
        """바뀐 화면을 계속 보겠다고 사용자가 고른 경우."""
        self.baseline, self.changed = self.last_title, 0.0

    def tick(self, seconds):
        if self.state == self.IDLE:
            return
        self.timer += seconds
        if self.state == self.CLOSING:
            if not self.browser.alive():
                if self._after == "next":
                    if self._message:
                        self.notify(self._message)
                    self._next()
                else:
                    self._finish(self._message)
            elif self.timer > CLOSE_TIMEOUT:
                self.browser.force_close()
            return
        if not self.browser.alive():
            self._save()
            return self._finish("유튜브 창이 닫혀서 멈췄어요. 다시 시작하면 보던 곳부터 이어집니다.")

        title = self.browser.title()
        if self.state == self.LOADING:
            if title:
                self.state, self.failures = self.PLAYING, 0
            elif self.timer > LOAD_TIMEOUT:
                self.failures += 1
                if self.failures >= 2:
                    # 연달아 실패하면 영상보다 인터넷 문제일 가능성이 크므로 영상은 남겨 둔다.
                    return self.stop("영상이 열리지 않아요. 인터넷 연결을 확인한 뒤 다시 시작해 주세요.")
                return self._complete("failed", "열리지 않는 영상이 있어 다음으로 넘어갔어요.")
            return

        self.unsaved += seconds
        self.watched += seconds
        if self.unsaved >= SAVE_EVERY:
            self._save()
        if self.watched >= self.goal:
            return self._complete("done")
        if self._limit_left() <= 0:
            return self.stop("오늘 정한 시청 시간을 모두 채웠어요. 나머지는 내일 이어서 볼 수 있어요.")
        self._follow_title(title, seconds)

    def _follow_title(self, title, seconds):
        self.settled = self.settled + seconds if title == self.last_title else 0.0
        self.last_title = title
        if not self.baseline:
            if title and self.settled >= SETTLE:
                self.baseline = title
        elif title and title != self.baseline:
            self.changed += seconds
            if self.changed >= CHANGE_GRACE:
                self._complete("done", "영상이 끝나서 다음 링크로 넘어갔어요.")
        else:
            self.changed = 0.0
