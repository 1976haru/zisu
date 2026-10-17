import os, tempfile, unittest, csv
from pathlib import Path
from unittest.mock import patch
from mcrs import store
from mcrs.genres import GENRES,assess,search_terms
from mcrs.gui import extract_video_id
from mcrs.youtube_api import lookup_videos


class GenreTests(unittest.TestCase):
    def test_all_genres_have_unique_localized_terms(self):
        self.assertGreaterEqual(len(GENRES),6)
        for genre in GENRES:
            for market in ('JP','KR'):
                terms=search_terms(genre,market)
                self.assertGreaterEqual(len(terms),10)
                self.assertEqual(len(terms),len(set(terms)))

    def test_hard_block_wrong_genre(self):
        v=assess('CHILL_RAP','カフェのジャズピアノ チルラップ')
        self.assertEqual('제외',v.decision)
        self.assertEqual('제외',assess('OLD_POP','EDM Oldies 70s Playlist').decision)

    def test_no_keyword_promotion(self):
        v=assess('CHILL_RAP','Morning Flowers','No genre is shown')
        self.assertEqual('검토',v.decision)

    def test_morning_requires_both_signals(self):
        self.assertEqual('적합',assess('MORNING_CHILL_RAP','朝に聴きたい チルラップ').decision)
        self.assertEqual('검토',assess('MORNING_CHILL_RAP','チルラップ 夜の散歩').decision)
        self.assertEqual('검토',assess('MORNING_CHILL_RAP','朝に聴く ピアノ').decision)

    def test_korean_chill_detected(self):
        self.assertEqual('적합',assess('CHILL_RAP','퇴근길 감성랩 플레이리스트').decision)

    def test_url_restrictions(self):
        self.assertEqual('aBcDeF12345',extract_video_id('https://youtube.com/watch?v=aBcDeF12345&list=123'))
        self.assertEqual('aBcDeF12345',extract_video_id('https://youtu.be/aBcDeF12345'))
        self.assertEqual('',extract_video_id('https://evil.com/watch?v=aBcDeF12345'))
        self.assertEqual('',extract_video_id('https://youtube.com/watch?v=BAD'))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'test.db'
        self.jp=store.create_profile('일본 채널','JP','MORNING_CHILL_RAP',self.path)
        self.kr=store.create_profile('한국 채널','KR','CHILL_RAP',self.path)

    def tearDown(self):
        self.temp.cleanup()

    def video(self):
        return {'video_id':'aBcDeF12345','video_title':'朝カフェ チルラップ 1時間',
            'description':'女性ボーカル メロウ', 'channel_title':'Example Channel',
            'country':'', 'keyword':'朝ラップ'}

    def test_profile_names_and_market(self):
        self.assertEqual(2,len(store.list_profiles(self.path)))
        self.assertEqual('KR',store.get_profile(self.kr,self.path)['market'])
        with self.assertRaises(ValueError):store.create_profile('hi','XX','CHILL_RAP',self.path)
        with self.assertRaises(Exception):store.create_profile('한국 채널','KR','CHILL_RAP',self.path)

    def test_profile_isolation_even_same_video(self):
        self.assertEqual(1,store.save_candidates(self.jp,[self.video()],self.path)['적합'])
        self.assertEqual(1,store.save_candidates(self.kr,[self.video()],self.path)['적합'])
        store.update_candidate(self.jp,'aBcDeF12345','완료','일본 메모','',self.path)
        self.assertEqual('일본 메모',store.get_candidate(self.jp,'aBcDeF12345',self.path)['notes'])
        self.assertEqual('',store.get_candidate(self.kr,'aBcDeF12345',self.path)['notes'])
        self.assertEqual(1,len(store.list_candidates(self.jp,path=self.path)))
        self.assertEqual(1,len(store.list_candidates(self.kr,path=self.path)))

    def test_conflicting_genre_not_saved(self):
        row=self.video() | {'video_id':'AbCdEf12345','video_title':'朝ジャズピアノ チルラップ'}
        counts=store.save_candidates(self.jp,[row],self.path)
        self.assertEqual(1,counts['제외'])
        self.assertEqual([],store.list_candidates(self.jp,path=self.path))

    def test_review_requires_explicit_reason(self):
        row=self.video()| {'video_title':'Cafe Playlist'}
        self.assertEqual(1,store.save_candidates(self.jp,[row],self.path)['검토'])
        with self.assertRaises(ValueError):store.approve_review(self.jp,'aBcDeF12345','OK',self.path)
        store.approve_review(self.jp,'aBcDeF12345','실제로 청취했을 때 멜로우 랩과 아침 분위기가 분명합니다.',self.path)
        self.assertEqual('수동 승인',store.get_candidate(self.jp,'aBcDeF12345',self.path)['genre_decision'])
        store.save_candidates(self.jp,[row],self.path)
        self.assertEqual('수동 승인',store.get_candidate(self.jp,'aBcDeF12345',self.path)['genre_decision'])

    def test_changing_genre_blocked_after_data(self):
        store.save_candidates(self.jp,[self.video()],self.path)
        with self.assertRaises(ValueError):store.update_profile(self.jp,name='New Name',market='KR',genre='CHILL_RAP',path=self.path)

    def test_profile_metrics_isolated(self):
        store.upsert_metric(self.jp,'2026-10-17',1000,700,10000,4.8,8.0,10,self.path)
        store.upsert_metric(self.kr,'2026-10-17',500,200,9000,3.2,5.0,5,self.path)
        self.assertEqual(700,store.list_metrics(self.jp,self.path)[0]['target_views'])
        self.assertEqual(200,store.list_metrics(self.kr,self.path)[0]['target_views'])
        with self.assertRaises(ValueError):store.upsert_metric(self.jp,'2026-10-17',100,120,100,5,7,10,self.path)

    def test_csv_exports_current_profile_only(self):
        store.save_candidates(self.jp,[self.video()],self.path)
        store.save_candidates(self.kr,[self.video()],self.path)
        target=Path(self.temp.name)/'export.csv'
        self.assertEqual(1,store.export_csv(self.jp,'candidates',target,self.path))
        with target.open(encoding='utf-8-sig',newline='') as h:
            rows=list(csv.DictReader(h))
        self.assertEqual([self.jp],[r['profile_id'] for r in rows])

    def test_backup(self):
        p=Path(self.temp.name)/'backup.db'
        store.backup(p,self.path)
        self.assertEqual(2,len(store.list_profiles(p)))

    def test_schedule_validation(self):
        with self.assertRaises(ValueError):store.update_schedule(self.jp,'25:81',self.path)
        store.update_schedule(self.jp,'07:00,20:30',self.path)
        self.assertEqual('07:00,20:30',store.get_profile(self.jp,self.path)['schedule'])


class APITests(unittest.TestCase):
    def test_read_only_params(self):
        from unittest.mock import patch
        observed=[]
        def mock_get(endpoint,key,**params):
            observed.append((endpoint,params))
            if endpoint=='search':
                return {'items':[{'id':{'videoId':'aBcDeF12345'},'snippet':{
                    'title':'朝チルラップ', 'channelId':'UCtest','channelTitle':'Example'}}]}
            if endpoint=='videos':return {'items':[{'id':'aBcDeF12345','statistics':{'viewCount':'42'}}]}
            return {'items':[{'id':'UCtest','snippet':{'country':'JP'}}]}
        with patch('mcrs.youtube_api._get',side_effect=mock_get):
            results=lookup_videos('dummy','朝チルラップ','JP')
        self.assertEqual('JP',observed[0][1]['regionCode'])
        self.assertEqual('ja',observed[0][1]['relevanceLanguage'])
        self.assertEqual(['search','videos','channels'],[a for a,_ in observed])
        self.assertEqual(42,results[0]['views'])
        self.assertEqual('JP',results[0]['country'])

if __name__=='__main__':unittest.main()
