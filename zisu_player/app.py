"""화면. 왼쪽에서 채널을 고르고, 오른쪽에서 링크를 넣고 재생한다."""
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import links
from .browser import Browser, BrowserError, keep_awake
from .engine import Engine
from .store import DEFAULT_DAILY_MINUTES, Store

STYLE = """
* { font-family: 'Malgun Gothic'; font-size: 14px; color: #1d2733; }
QMainWindow, QDialog, #page, #scroll, #rows { background: #f4f6f8; }
#side { background: #e6ebf0; }
#side QListWidget { background: transparent; border: none; outline: none; }
#side QListWidget::item { padding: 12px 10px; border-radius: 8px; margin: 2px 0; }
#side QListWidget::item:selected { background: #ffffff; color: #1d2733; font-weight: bold; }
#card { background: #ffffff; border: 1px solid #dbe1e7; border-radius: 10px; }
#login { background: #fff6df; border: 1px solid #ecd9a4; border-radius: 10px; }
#playing { background: #e4f3ec; border: 1px solid #a9d6c0; border-radius: 10px; }
#title { font-size: 22px; font-weight: bold; }
#heading { font-size: 16px; font-weight: bold; }
#muted { color: #55626f; font-size: 13px; }
#clock { font-size: 26px; font-weight: bold; }
QPlainTextEdit, QLineEdit, QSpinBox { background: #fff; border: 1px solid #b9c3cd; border-radius: 7px; padding: 7px; }
QPlainTextEdit:focus, QLineEdit:focus, QSpinBox:focus { border: 2px solid #14785a; }
QPushButton { background: #fff; border: 1px solid #b9c3cd; border-radius: 7px; padding: 8px 14px; }
QPushButton:hover { background: #eef2f5; }
QPushButton:focus { border: 2px solid #14785a; }
QPushButton:checked { background: #14785a; color: #fff; border-color: #14785a; }
QPushButton#main { background: #14785a; color: #fff; border-color: #14785a; font-weight: bold; }
QPushButton#main:hover { background: #0f6249; }
QPushButton:disabled, QPushButton#main:disabled { background: #dfe4e8; color: #66727d; border-color: #dfe4e8; }
QPushButton#start { background: #14785a; color: #fff; border: none; font-size: 18px; font-weight: bold; padding: 15px; }
QPushButton#start:hover { background: #0f6249; }
QPushButton#start:disabled { background: #dfe4e8; color: #66727d; }
QProgressBar { background: #cfe5da; border: none; border-radius: 5px; height: 10px; }
QProgressBar::chunk { background: #14785a; border-radius: 5px; }
"""


def label(text="", name="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text, action, name=""):
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.clicked.connect(lambda: action())
    return widget


def row(*items):
    layout = QHBoxLayout()
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def card(name="card"):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(9)
    return frame, layout


def clock(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


class AccountDialog(QDialog):
    def __init__(self, parent, account=None):
        super().__init__(parent)
        self.setWindowTitle("채널 정보" if account else "채널 추가")
        self.setMinimumWidth(430)
        self.name = QLineEdit(account["name"] if account else "")
        self.name.setPlaceholderText("예: 아침 칠랩 채널")
        self.genre = QLineEdit(account["genre"] if account else "")
        self.genre.setPlaceholderText("예: Morning Chill Rap (비워도 돼요)")
        self.limit = QSpinBox()
        self.limit.setRange(10, 240)
        self.limit.setSingleStep(10)
        self.limit.setSuffix("분")
        self.limit.setValue(account["daily_minutes"] if account else DEFAULT_DAILY_MINUTES)
        form = QFormLayout()
        form.setSpacing(12)
        form.addRow("채널 이름", self.name)
        form.addRow("만들려는 장르", self.genre)
        form.addRow("하루 최대 시청", self.limit)
        buttons = QDialogButtonBox()
        buttons.addButton("취소", QDialogButtonBox.RejectRole)
        save = buttons.addButton("저장" if account else "추가", QDialogButtonBox.AcceptRole)
        save.setObjectName("main")
        save.setEnabled(bool(self.name.text().strip()))
        self.name.textChanged.connect(lambda text: save.setEnabled(bool(text.strip())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.addLayout(form)
        layout.addSpacing(8)
        layout.addWidget(buttons)


class HomeCheckDialog(QDialog):
    def __init__(self, parent, account, history):
        super().__init__(parent)
        self.setWindowTitle("홈 추천 점검")
        self.setMinimumWidth(460)
        genre = account["genre"] or "내 장르"
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 10)
        value = label("0개", "clock")
        self.slider.valueChanged.connect(lambda n: value.setText(f"{n}개"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("방금 연 유튜브 홈에서 처음 보이는 영상 10개를 세어 보세요.", "heading", True))
        layout.addWidget(label(f"그중 ‘{genre}’ 영상은 몇 개인가요?", wrap=True))
        layout.addWidget(value)
        layout.addWidget(self.slider)
        if history:
            past = "\n".join(f"{h['day']}   10개 중 {h['matched']}개" for h in history[-7:])
            layout.addWidget(label("지난 기록", "heading"))
            layout.addWidget(label(past, "muted"))
        buttons = QDialogButtonBox()
        buttons.addButton("취소", QDialogButtonBox.RejectRole)
        buttons.addButton("기록하기", QDialogButtonBox.AcceptRole).setObjectName("main")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class Window(QWidget):
    title_ready = Signal(str, str)

    def __init__(self, store=None, browser=None, fetch_title=links.fetch_title):
        super().__init__()
        self.store = store or Store()
        self.browser = browser or Browser()
        self.fetch_title = fetch_title
        self.engine = Engine(self.store, self.browser, self.say)
        self.current = None
        self.setWindowTitle("지수최적화 플레이어")
        self.setObjectName("page")
        self.setStyleSheet(STYLE)
        self.resize(1060, 800)
        self.setMinimumSize(940, 680)
        self._build()
        self.title_ready.connect(self._title_arrived)
        self.reload_accounts()
        for vid in {v["video_id"] for a in self.store.accounts()
                    for v in self.store.waiting(a["id"]) if not v["title"]}:
            self._look_up(vid)
        self.last_tick = time.monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

    # 화면 만들기
    def _build(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(230)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(14, 20, 14, 16)
        side_layout.addWidget(label("내 채널", "heading"))
        self.account_list = QListWidget()
        self.account_list.currentItemChanged.connect(self._account_changed)
        side_layout.addWidget(self.account_list)
        side_layout.addWidget(button("+ 채널 추가", self.add_account))
        outer.addWidget(side)

        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)

        welcome = QWidget()
        layout = QVBoxLayout(welcome)
        layout.setContentsMargins(60, 40, 60, 40)
        layout.setSpacing(16)
        layout.addStretch()
        layout.addWidget(label("먼저 키울 채널을 하나 추가해 주세요", "title"))
        layout.addWidget(label("1. 채널을 추가하고 유튜브에 로그인합니다.\n"
                               "2. 비슷한 장르의 영상 링크를 붙여넣습니다.\n"
                               "3. 재생 시작을 누르면 정한 시간만큼 차례로 재생됩니다."))
        layout.addLayout(row(button("채널 추가하기", self.add_account, "main"), None))
        layout.addStretch()
        self.pages.addWidget(welcome)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 18)
        layout.setSpacing(12)
        self.pages.addWidget(page)

        self.name_label = label(name="title")
        self.info_label = label(name="muted")
        self.name_label.setMinimumWidth(60)
        header = QHBoxLayout()
        header.addWidget(self.name_label, 1)
        self.open_button = button("유튜브 열기", self.open_youtube)
        self.check_button = button("홈 추천 점검", self.check_home)
        self.edit_button = button("채널 정보", self.edit_account)
        self.remove_button = button("삭제", self.remove_account)
        for widget in (self.open_button, self.check_button, self.edit_button, self.remove_button):
            header.addWidget(widget)
        layout.addLayout(header)
        layout.addWidget(self.info_label)

        self.login_card, box = card("login")
        box.addWidget(label("처음 한 번만 로그인하면 됩니다", "heading"))
        box.addWidget(label("열리는 크롬 창에서 이 채널의 구글 계정으로 로그인하세요. 한 계정에 채널이 여러 개라면 "
                            "유튜브 오른쪽 위 프로필에서 ‘계정 전환’으로 채널까지 골라 주세요. "
                            "비밀번호는 이 프로그램에 저장되지 않습니다.", wrap=True))
        self.login_open = button("로그인 창 열기", self.open_login, "main")
        self.login_done = button("로그인 마쳤어요", self.finish_login)
        box.addLayout(row(self.login_open, self.login_done, None))
        layout.addWidget(self.login_card)

        self.add_card, box = card()
        box.addWidget(label("비슷한 장르 영상 링크 넣기", "heading"))
        self.paste_box = QPlainTextEdit()
        self.paste_box.setPlaceholderText("유튜브 링크를 여기에 붙여넣으세요 (Ctrl+V). 여러 개를 한꺼번에 넣어도 됩니다.")
        self.paste_box.setFixedHeight(72)
        self.paste_box.setTabChangesFocus(True)
        box.addWidget(self.paste_box)
        controls = QHBoxLayout()
        controls.addWidget(label("영상마다"))
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 60)
        self.minutes.setSuffix("분")
        self.minute_group = QButtonGroup(self)
        self.minute_group.setExclusive(False)
        for value in (10, 15, 20, 30):
            choice = QPushButton(f"{value}분")
            choice.setCheckable(True)
            choice.clicked.connect(lambda _=False, v=value: self._pick_minutes(v))
            self.minute_group.addButton(choice, value)
            controls.addWidget(choice)
        controls.addWidget(label("직접 입력"))
        controls.addWidget(self.minutes)
        controls.addStretch()
        controls.addWidget(button("목록에 넣기", self.add_links, "main"))
        self.minutes.valueChanged.connect(self._pick_minutes)
        self.minutes.setValue(15)
        box.addLayout(controls)
        layout.addWidget(self.add_card)

        self.message = label(wrap=True)
        self.message.hide()
        layout.addWidget(self.message)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        layout.addWidget(self.scroll, 1)

        self.play_card, box = card("playing")
        self.play_title = label(name="heading")
        self.play_title.setMinimumWidth(60)
        self.play_note = label(name="muted", wrap=True)
        self.play_clock = label(name="clock")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.skip_button = button("다음 영상", self.engine.skip)
        self.keep_button = button("이 화면 계속 보기", self.engine.keep_watching)
        self.stop_button = button("멈추기", self.engine.stop)
        box.addWidget(self.play_title)
        box.addLayout(row(self.play_clock, None, self.keep_button, self.skip_button, self.stop_button))
        box.addWidget(self.progress)
        box.addWidget(self.play_note)
        layout.addWidget(self.play_card)

        self.start_button = button("", self.start, "start")
        layout.addWidget(self.start_button)
        layout.addWidget(label("내 채널의 영상은 넣지 마세요. 조회수를 늘리려고 자동 재생하면 유튜브 제재를 받을 수 있어요. "
                               "구독과 댓글은 마음에 든 영상에서 직접 해 주세요.", "muted", True))

    # 채널
    def reload_accounts(self, select=None):
        select = select or self.current
        self.account_list.blockSignals(True)
        self.account_list.clear()
        for account in self.store.accounts():
            item = QListWidgetItem(account["name"])
            item.setData(Qt.UserRole, account["id"])
            self.account_list.addItem(item)
            if account["id"] == select:
                self.account_list.setCurrentItem(item)
        if self.account_list.count() and self.account_list.currentRow() < 0:
            self.account_list.setCurrentRow(0)
        self.account_list.blockSignals(False)
        self._account_changed()

    def _account_changed(self, *_):
        item = self.account_list.currentItem()
        chosen = item.data(Qt.UserRole) if item else None
        if chosen != self.current:
            self.say("")
        self.current = chosen
        self.refresh()

    def add_account(self):
        dialog = AccountDialog(self)
        if dialog.exec():
            account_id = self.store.add_account(dialog.name.text(), dialog.genre.text())
            self.store.update_account(account_id, dialog.name.text(), dialog.genre.text(), dialog.limit.value())
            self.reload_accounts(account_id)

    def edit_account(self):
        dialog = AccountDialog(self, self.store.account(self.current))
        if dialog.exec():
            self.store.update_account(self.current, dialog.name.text(), dialog.genre.text(), dialog.limit.value())
            self.reload_accounts()

    def remove_account(self):
        account = self.store.account(self.current)
        box = QMessageBox(self)
        box.setWindowTitle("채널 삭제")
        box.setText(f"‘{account['name']}’을 이 프로그램에서 삭제할까요?")
        box.setInformativeText("영상 목록, 시청 기록, 이 PC에 저장된 로그인 정보가 지워지고 되돌릴 수 없어요. "
                               "유튜브 채널은 그대로 남아 있습니다.")
        yes = box.addButton("삭제", QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton("취소", QMessageBox.RejectRole))
        box.exec()
        if box.clickedButton() is not yes:
            return
        if self.browser.in_use(self.store.browser_dir(self.current)):
            return self.say("이 채널의 유튜브 창을 닫은 뒤 다시 삭제해 주세요.")
        try:
            self.store.remove_account(self.current)
        except OSError:
            return self.say("파일을 아직 크롬이 쓰고 있어요. 잠시 뒤 다시 삭제해 주세요.")
        self.current = None
        self.reload_accounts()

    def _open(self, url):
        try:
            self.browser.open(self.store.browser_dir(self.current), url)
            return True
        except BrowserError as error:
            self.say(str(error))
            return False

    def open_youtube(self):
        self._open("https://www.youtube.com/")

    def open_login(self):
        if self._open("https://www.youtube.com/"):
            self.say("열린 창 오른쪽 위 ‘로그인’을 눌러 주세요. 끝나면 ‘로그인 마쳤어요’를 누르세요.")

    def finish_login(self):
        self.store.set_logged_in(self.current)
        self.browser.close()
        self.say("준비됐어요. 이제 비슷한 장르의 영상 링크를 넣어 주세요.")
        self.refresh()

    def check_home(self):
        if not self._open("https://www.youtube.com/"):
            return
        dialog = HomeCheckDialog(self, self.store.account(self.current), self.store.home_checks(self.current))
        if dialog.exec():
            self.store.add_home_check(self.current, dialog.slider.value())
            self.browser.close()
            self.say("홈 추천 점검을 기록했어요.")
        self.refresh()

    # 영상
    def _pick_minutes(self, value):
        self.minutes.setValue(value)
        for choice in self.minute_group.buttons():
            choice.setChecked(self.minute_group.id(choice) == value)

    def add_links(self):
        ids, rejected = links.parse(self.paste_box.toPlainText())
        if not ids:
            return self.say("영상 링크가 보이지 않아요. 유튜브 영상의 ‘공유’에서 링크를 복사해 붙여넣어 주세요."
                            + (" 채널이나 재생목록 링크는 넣을 수 없어요." if rejected else ""))
        added = self.store.add_videos(self.current, ids, self.minutes.value())
        self.paste_box.clear()
        parts = [f"영상 {len(added)}개를 넣었어요."] if added else []
        if len(ids) > len(added):
            parts.append(f"{len(ids) - len(added)}개는 이미 목록에 있어요.")
        if rejected:
            parts.append(f"영상이 아닌 링크 {rejected}개는 뺐어요.")
        self.say(" ".join(parts))
        for vid in added:
            self._look_up(vid)
        self.refresh()

    def _look_up(self, vid):
        def work():
            title = self.fetch_title(vid)
            if title:
                try:
                    self.title_ready.emit(vid, title)
                except RuntimeError:
                    pass  # 제목을 읽는 사이 프로그램이 닫힘
        threading.Thread(target=work, daemon=True).start()

    def _title_arrived(self, vid, title):
        self.store.set_title(vid, title)
        self.refresh()

    def remove_video(self, row_id):
        self.store.remove_video(row_id)
        self.refresh()

    def start(self):
        self.say("")
        self.engine.start(self.current)
        self.refresh()

    # 갱신
    def say(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _tick(self):
        now = time.monotonic()
        # PC가 잠들었다 깨어난 시간은 시청 시간으로 세지 않는다.
        elapsed, self.last_tick = min(now - self.last_tick, 3), now
        before = (self.engine.state, self.engine.video and self.engine.video["id"])
        self.engine.tick(elapsed)
        after = (self.engine.state, self.engine.video and self.engine.video["id"])
        if before != after:
            self.refresh()
        elif self.engine.running:
            self._refresh_playing()

    def refresh(self):
        keep_awake(self.engine.running)
        if self.current is None:
            self.pages.setCurrentIndex(0)
            return
        self.pages.setCurrentIndex(1)
        account = self.store.account(self.current)
        running = self.engine.running
        self.name_label.setText(account["name"])
        info = [account["genre"]] if account["genre"] else []
        info.append(f"오늘 {int(self.store.seconds_today(self.current) // 60)}분 / 최대 {account['daily_minutes']}분")
        checks = self.store.home_checks(self.current)
        if checks:
            info.append("홈 추천 일치 " + " → ".join(str(c["matched"]) for c in checks[-4:]) + " (10개 중)")
        self.info_label.setText("   |   ".join(info))
        for widget in (self.open_button, self.check_button, self.edit_button, self.remove_button,
                       self.login_open, self.login_done):
            widget.setEnabled(not running)
        self.login_card.setVisible(not account["logged_in"])

        waiting = self.store.waiting(self.current)
        total = sum(max(0, v["minutes"] * 60 - v["watched"]) for v in waiting)
        self.start_button.setVisible(not running)
        if not account["logged_in"]:
            self.start_button.setText("먼저 위에서 로그인해 주세요")
        elif not waiting:
            self.start_button.setText("영상 링크를 넣으면 시작할 수 있어요")
        else:
            self.start_button.setText(f"재생 시작  (영상 {len(waiting)}개, 약 {max(1, round(total / 60))}분)")
        self.start_button.setEnabled(bool(account["logged_in"] and waiting))
        self._refresh_list()
        self._refresh_playing()

    def _refresh_list(self):
        position = self.scroll.verticalScrollBar().value()
        holder = QWidget()
        holder.setObjectName("rows")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(6)
        videos = self.store.videos(self.current)
        if not videos:
            layout.addWidget(label("아직 넣은 영상이 없어요. 시간을 채우려면 길이가 긴 영상이 좋아요.", "muted"))
        playing = self.engine.video["id"] if self.engine.video else None
        for video in videos:
            frame, box = card()
            box.setContentsMargins(14, 7, 8, 7)
            name = label(video["title"] or f"youtu.be/{video['video_id']}")
            name.setMinimumWidth(60)
            name.setToolTip(name.text())
            if video["id"] == playing:
                state = "재생 중"
            elif video["status"] == "done":
                state = "다 봤어요"
            elif video["status"] == "failed":
                state = "열리지 않음"
            elif video["watched"] >= 1:
                state = f"{video['minutes']}분 중 {clock(video['watched'])} 봄"
            else:
                state = f"{video['minutes']}분"
            remove = button("빼기", lambda i=video["id"]: self.remove_video(i))
            remove.setEnabled(video["id"] != playing)
            line = QHBoxLayout()
            line.addWidget(name, 1)
            line.addWidget(label(state, "muted"))
            line.addWidget(remove)
            box.addLayout(line)
            layout.addWidget(frame)
        layout.addStretch()
        self.scroll.setWidget(holder)
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(position))

    def _refresh_playing(self):
        engine = self.engine
        self.play_card.setVisible(engine.running)
        if not engine.running:
            return
        # 재생 중인 영상의 제목은 창에서 읽은 것을 우선 쓴다.
        title = engine.baseline or self.store.db.execute(
            "SELECT title FROM videos WHERE id=?", (engine.video["id"],)).fetchone()["title"] or "영상"
        self.play_title.setText(f"{self.store.account(engine.account_id)['name']}: {title}")
        self.play_clock.setText(f"남은 시간 {clock(engine.goal - engine.watched)}")
        self.progress.setMaximum(max(1, engine.goal))
        self.progress.setValue(int(min(engine.watched, engine.goal)))
        busy = engine.state == engine.CLOSING
        self.skip_button.setEnabled(not busy)
        self.stop_button.setEnabled(not busy)
        self.keep_button.setVisible(engine.changed > 0)
        if busy:
            note = "창을 정리하고 있어요."
        elif engine.state == engine.LOADING:
            note = "영상을 여는 중이에요."
        elif engine.changed > 0:
            note = "다른 화면으로 바뀌었어요. 곧 다음 링크로 넘어갑니다."
        else:
            note = "유튜브 창은 닫지 말고 두세요. 다른 창으로 가려도 괜찮아요."
        self.play_note.setText(note)

    def closeEvent(self, event):
        if self.engine.running:
            self.engine.stop("")
        self.timer.stop()
        keep_awake(False)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Malgun Gothic", 10))
    window = Window()
    window.show()
    return app.exec()
