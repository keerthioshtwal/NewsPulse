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
                         ('again',0), ('overnight',259200), ('yesterday',86400), ('expired',3000000)])]
        rows.append(dict(rows[0], topic='India'))
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'DB',tmp+'/db'):
            client = app.app.test_client()
            self.assertEqual(client.get('/').status_code,200)
            self.assertEqual(client.get('/coverage').status_code,200)
            with closing(sqlite3.connect(app.DB)) as db, db:
                app.archive(db,rows,now)
                app.archive(db,rows[:1],now)
                db_rows = list(db.execute('SELECT id,published,body FROM timeline ORDER BY published,id'))
            events = app.coverage_data(tuple(db_rows))
            self.assertEqual([r['url'] for r in events[0]], [rows[i]['url'] for i in [1,2,0]])
            html = client.get('/coverage?topic=India').get_data(as_text=True)
            for label in ('First reported','Update 1','Latest','overnight'):
                self.assertIn(label,html)
            self.assertNotIn('expired',html)
            self.assertNotIn('Compare publishers',client.get('/').get_data(as_text=True))

    @patch.object(app, 'FEEDS', {})
    def test_revisions(self):
        now = int(time.time())
        row = dict(url='https://example.org/a',topic='World',source='BBC',
                   title='Original headline',summary='Short',report='Long '*100+'ending',date=now-200)
        with tempfile.TemporaryDirectory() as tmp, patch.object(app,'DB',tmp+'/db'):
            client = app.app.test_client()
            with closing(sqlite3.connect(app.DB)) as db, db:
                app.archive(db,[row],now-100)
            self.assertIn('Awaiting updates',client.get('/coverage').get_data(as_text=True))
            with closing(sqlite3.connect(app.DB)) as db, db:
                edited = dict(row,title='Completely different headline',report='New information')
                app.archive(db,[edited,edited],now-50)
            html = client.get('/coverage?q=Original').get_data(as_text=True)
            self.assertLess(html.index('ending'),html.index('New information'))
            self.assertEqual(html.count('New information'),1)
            self.assertIn('Edit detected',html)
