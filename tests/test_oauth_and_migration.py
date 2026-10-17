import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.parse import urlparse, parse_qs

from mcrs import oauth, store
from mcrs.youtube_api import lookup_videos

class OAuthAndMigrationTests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.prev=os.environ.get('ZISU_DATA_DIR')
        os.environ['ZISU_DATA_DIR']=self.dir.name
        self.db=Path(self.dir.name)/'zisu_v2.db'
        self.id=store.create_profile('모닝칠랩 일본 조사','JP','MORNING_CHILL_RAP')

    def tearDown(self):
        if self.prev is None:os.environ.pop('ZISU_DATA_DIR',None)
        else:os.environ['ZISU_DATA_DIR']=self.prev
        self.dir.cleanup()

    def test_v2_migration_adds_columns_without_losing_data(self):
        with sqlite3.connect(self.db) as db:
            db.execute('ALTER TABLE profiles DROP COLUMN connected_email')
            db.execute('ALTER TABLE profiles DROP COLUMN connected_at')
            db.execute('ALTER TABLE profiles DROP COLUMN youtube_channel_id')
            db.execute('ALTER TABLE profiles DROP COLUMN youtube_channel_title')
        store.initialize()
        profile=store.get_profile(self.id)
        self.assertEqual('모닝칠랩 일본 조사',profile['name'])
        self.assertEqual('',profile['connected_email'])

    def test_separate_profile_tokens_and_disconnection(self):
        second=store.create_profile('한국 칠랩 조사','KR','CHILL_RAP')
        self.assertNotEqual(oauth.token_path(self.id),oauth.token_path(second))
        serialized=json.dumps({'token':'fake-test-token','client_id':'test','scopes':oauth.SCOPES})
        oauth.save_connection(self.id,{'channel_id':'UCtest1','channel_title':'Mio Morning', 'email':'research@example.test'},serialized)
        self.assertTrue(oauth.is_connected(self.id))
        self.assertFalse(oauth.is_connected(second))
        self.assertEqual('research@example.test',store.get_profile(self.id)['connected_email'])
        oauth.disconnect(self.id)
        self.assertFalse(oauth.is_connected(self.id))
        self.assertEqual('',store.get_profile(self.id)['youtube_channel_title'])
        self.assertEqual('모닝칠랩 일본 조사',store.get_profile(self.id)['name'])

    def test_research_account_without_youtube_channel_can_connect(self):
        serialized=json.dumps({'token':'dummy','client_id':'test','scopes':oauth.SCOPES})
        oauth.save_connection(self.id,{'channel_id':'','channel_title':'조사 전용 계정 (YouTube 채널 없음)', 'email':'new@example.test'},serialized)
        self.assertEqual('',store.get_profile(self.id)['youtube_channel_id'])
        self.assertTrue(oauth.is_connected(self.id))

    def test_block_missing_readonly_scope(self):
        bad=json.dumps({'token':'fake-test-token','client_id':'test','scopes':['email']})
        with self.assertRaises(oauth.OAuthError):
            oauth.save_connection(self.id,{'channel_id':'UCtest1','channel_title':'A'},bad)
        self.assertFalse(oauth.is_connected(self.id))

    def test_google_connection_returns_email_and_no_channel(self):
        class Flow:
            @staticmethod
            def from_client_secrets_file(*args, **kwargs):
                return type('Obj', (), {'run_local_server': lambda self, **opts: type('Cred', (), {'token':'token','to_json':lambda self:'{}'})()})()
        config=Path(self.dir.name)/'client.json'
        config.write_text(json.dumps({'installed':{'client_id':'test'}}),encoding='utf8')
        with patch.object(oauth,'_packages',return_value=(Flow,None,None)), patch.object(oauth,'_get_email',return_value='new@example.test'), patch.object(oauth,'_get_my_channels',return_value=[]):
            channels,payload=oauth.begin_connect(config)
        self.assertEqual('new@example.test',channels[0]['email'])
        self.assertEqual('',channels[0]['channel_id'])
        self.assertEqual('{}',payload)

    def test_oauth_api_requests_do_not_contain_api_key(self):
        calls=[]
        class Resp:
            def __init__(self,body):self.body=body
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,*args):return json.dumps(self.body).encode()
        def fake_urlopen(req,timeout=20):
            calls.append(req)
            path=urlparse(req.full_url).path
            if path.endswith('/search'):
                return Resp({'items':[{'id':{'videoId':'aBcDeF12345'},'snippet':{'title':'朝 チルラップ','channelId':'UCtest1'}}]})
            if path.endswith('/videos'):
                return Resp({'items':[{'id':'aBcDeF12345','statistics':{'viewCount':'12'}}]})
            return Resp({'items':[{'id':'UCtest1','snippet':{'country':'JP'}}]})
        with patch('mcrs.youtube_api.urlopen',side_effect=fake_urlopen):
            rows=lookup_videos('', '朝 チルラップ','JP',access_token='fake-test-token')
        self.assertEqual('JP',rows[0]['country'])
        self.assertEqual(3,len(calls))
        for req in calls:
            self.assertEqual('Bearer fake-test-token',req.get_header('Authorization'))
            self.assertNotIn('key',parse_qs(urlparse(req.full_url).query))

if __name__=='__main__':unittest.main()
