import tempfile
import unittest

from zisu_player import engine as engine_module
from zisu_player.browser import BrowserError, clean_title
from zisu_player.engine import Engine
from zisu_player.links import parse, watch_url
from zisu_player.store import Store

A, B, C = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"


class FakeBrowser:
    def __init__(self):
        self.opened, self.is_open, self.shown, self.stuck = [], False, "영상", False

    def open(self, folder, url):
        if self.is_open:
            raise BrowserError("이미 열림")
        self.opened.append((str(folder), url))
        self.is_open = True

    def alive(self):
        return self.is_open

    def title(self):
        return self.shown if self.is_open else ""

    def close(self):
        if not self.stuck:
            self.is_open = False

    def force_close(self):
        self.is_open = False


class LinkTests(unittest.TestCase):
    def test_every_common_link_form(self):
        text = (f"https://www.youtube.com/watch?v={A}&list=PL123 메모 youtu.be/{B}?si=x\n"
                f"https://youtube.com/shorts/{C} https://m.youtube.com/watch?v={A}")
        self.assertEqual(parse(text), ([A, B, C], 0))

    def test_links_glued_together(self):
        self.assertEqual(parse(f"https://youtu.be/{A}https://youtu.be/{B}")[0], [A, B])

    def test_non_videos_and_lookalikes(self):
        self.assertEqual(parse("https://www.youtube.com/@channel https://youtube.com/playlist?list=PL1"), ([], 2))
        self.assertEqual(parse(f"https://youtube.com.evil.test/watch?v={A}")[0], [])
        self.assertEqual(parse("안녕하세요"), ([], 0))

    def test_watch_url_drops_playlist_and_resumes(self):
        self.assertEqual(watch_url(A), f"https://www.youtube.com/watch?v={A}")
        self.assertTrue(watch_url(A, 90.7).endswith("&t=90s"))

    def test_window_title(self):
        self.assertEqual(clean_title("(3) Lofi - mix - YouTube - Chrome"), "Lofi - mix")
        self.assertEqual(clean_title("Lofi - YouTube - Google Chrome"), "Lofi")
        self.assertEqual(clean_title("YouTube - Chrome"), "")
        self.assertEqual(clean_title("youtube.com/watch?v=x - Chrome"), "")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(self.temp.name)
        self.one = self.store.add_account("하나")
        self.two = self.store.add_account("둘")
        self.browser, self.messages = FakeBrowser(), []
        self.engine = Engine(self.store, self.browser, self.messages.append)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def run_for(self, seconds):
        for _ in range(int(seconds)):
            self.engine.tick(1)

    def status(self, account=None):
        return {v["video_id"]: v["status"] for v in self.store.videos(account or self.one)}

    def test_plays_each_link_for_its_time_then_stops(self):
        self.store.add_videos(self.one, [A], 1)
        self.store.add_videos(self.one, [B], 2)
        self.engine.start(self.one)
        self.run_for(58)
        self.assertEqual(len(self.browser.opened), 1)
        self.run_for(6)
        self.assertEqual(len(self.browser.opened), 2)
        self.run_for(130)
        self.assertFalse(self.engine.running)
        self.assertFalse(self.browser.is_open)
        self.assertEqual(self.status(), {A: "done", B: "done"})
        self.assertAlmostEqual(self.store.seconds_today(self.one), 180, delta=2)

    def test_accounts_do_not_mix(self):
        self.store.add_videos(self.one, [A], 1)
        self.store.add_videos(self.two, [A], 1)
        self.engine.start(self.two)
        self.run_for(70)
        self.assertEqual(self.status(self.one), {A: "waiting"})
        self.assertEqual(self.status(self.two), {A: "done"})
        self.assertEqual(self.store.seconds_today(self.one), 0)
        self.assertNotEqual(self.store.browser_dir(self.one), self.store.browser_dir(self.two))

    def test_same_video_is_never_queued_twice(self):
        self.store.add_videos(self.one, [A], 1)
        self.engine.start(self.one)
        self.run_for(70)
        self.assertEqual(self.store.add_videos(self.one, [A], 1), [])
        self.assertEqual(len(self.browser.opened), 1)

    def test_stop_and_resume_continues(self):
        self.store.add_videos(self.one, [A], 1)
        self.engine.start(self.one)
        self.run_for(31)
        self.engine.stop()
        self.run_for(2)
        self.assertFalse(self.engine.running)
        self.engine.start(self.one)
        self.assertTrue(self.browser.opened[-1][1].endswith("&t=30s"))
        self.run_for(33)
        self.assertEqual(self.status(), {A: "done"})

    def test_user_closing_window_keeps_video(self):
        self.store.add_videos(self.one, [A], 1)
        self.engine.start(self.one)
        self.run_for(20)
        self.browser.is_open = False
        self.run_for(1)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.status(), {A: "waiting"})

    def test_ended_video_moves_to_next_link(self):
        self.store.add_videos(self.one, [A, B], 10)
        self.engine.start(self.one)
        self.run_for(60)
        self.browser.shown = "유튜브가 고른 다른 영상"
        self.run_for(engine_module.CHANGE_GRACE + 3)
        self.assertEqual(self.status()[A], "done")
        self.assertIn(B, self.browser.opened[-1][1])

    def test_keep_watching_cancels_the_move(self):
        self.store.add_videos(self.one, [A], 10)
        self.engine.start(self.one)
        self.run_for(60)
        self.browser.shown = "채널 화면"
        self.run_for(5)
        self.engine.keep_watching()
        self.run_for(60)
        self.assertEqual(self.engine.state, Engine.PLAYING)

    def test_one_bad_video_is_skipped_but_outage_stops(self):
        self.store.add_videos(self.one, [A, B, C], 1)
        self.browser.shown = ""
        self.engine.start(self.one)
        self.run_for(100)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.status(), {A: "failed", B: "waiting", C: "waiting"})
        self.assertEqual(self.store.seconds_today(self.one), 0)

    def test_daily_limit(self):
        self.store.update_account(self.one, "하나", "", 1)
        self.store.add_videos(self.one, [A, B], 10)
        self.engine.start(self.one)
        self.run_for(80)
        self.assertFalse(self.engine.running)
        self.assertAlmostEqual(self.store.seconds_today(self.one), 60, delta=2)
        self.engine.start(self.one)
        self.assertFalse(self.engine.running)
        self.assertEqual(len(self.browser.opened), 1)

    def test_stuck_window_is_forced_closed(self):
        self.store.add_videos(self.one, [A], 1)
        self.browser.stuck = True
        self.engine.start(self.one)
        self.run_for(80)
        self.assertFalse(self.engine.running)

    def test_data_survives_restart(self):
        self.store.add_videos(self.one, [A], 15)
        self.store.add_home_check(self.one, 4)
        self.store.close()
        self.store = Store(self.temp.name)
        self.assertEqual(self.store.videos(self.one)[0]["minutes"], 15)
        self.assertEqual(self.store.home_checks(self.one)[0]["matched"], 4)

    def test_removing_account_leaves_others(self):
        self.store.add_videos(self.one, [A], 1)
        self.store.add_videos(self.two, [B], 1)
        for account in (self.one, self.two):
            self.store.browser_dir(account).mkdir(parents=True)
        self.store.remove_account(self.one)
        self.assertFalse(self.store.browser_dir(self.one).exists())
        self.assertTrue(self.store.browser_dir(self.two).exists())
        self.assertEqual(self.status(self.two), {B: "waiting"})


if __name__ == "__main__":
    unittest.main()
