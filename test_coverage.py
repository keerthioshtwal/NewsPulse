import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch
from contextlib import closing
import app


class CoverageTest(unittest.TestCase):
    @patch.object(app, 'FEEDS', {})
    def test_history(self):
        now = int(time.time())
        rows = [dict(url='https://example.org/'+str(i), topic='World', source='BBC',
                     title='Delhi airport cancels flights '+word, summary='Excellent news',
                     date=now-age) for i,(word,age) in enumerate([
                         ('again',0), ('overnight',259200), ('yesterday',86400), ('expired',700000)])]
        rows.append(dict(rows[0], topic='India'))
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'DB',tmp+'/db'):
            client = app.app.test_client()
            self.assertEqual(client.get('/').status_code,200)
            self.assertEqual(client.get('/coverage').status_code,200)
            with closing(sqlite3.connect(app.DB)) as db, db:
                app.archive(db,rows,now)
                app.archive(db,rows[:1],now)
                bodies = tuple(b for b, in db.execute('SELECT body FROM reports'))
            events, publishers = app.coverage_data(bodies)
            self.assertEqual([r['url'] for r in events[0]], [rows[i]['url'] for i in [1,2,0]])
            stats = publishers[0][1]
            self.assertEqual(stats['total'],3)
            self.assertEqual(stats['topics'],{'World':3,'India':1})
            self.assertEqual(len(stats['days']),3)
            self.assertEqual(stats['tones']['Neutral'],3)
            html = client.get('/coverage').get_data(as_text=True)
            for label in ('First reported','Update 1','Latest coverage','New headline terms'):
                self.assertIn(label,html)
            self.assertNotIn('overnight',client.get('/coverage?topic=India').get_data(as_text=True))
