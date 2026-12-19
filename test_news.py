import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
import app

RSS = """<rss><channel><item><title>Story</title>
<link>https://example.org/story</link>
<description><![CDATA[<b>Hello</b> world<script>alert()</script>]]></description>
<pubDate>Wed, 01 Jan 2025 12:00:00 GMT</pubDate></item></channel></rss>"""


class NewsTest(unittest.TestCase):
    def test_vercel_first_request(self):
        with TemporaryDirectory() as tmp, patch.object(app, 'DB', tmp+'/news.db'), patch.object(
                app, 'SERVERLESS', True), patch.object(app, 'FEEDS', {('BBC','World'):'test'}), patch.object(
                app, 'fetch', return_value=app.parse(RSS,'BBC','World')) as fetch:
            client = app.app.test_client()
            data = client.get('/api/news').get_json()
            self.assertEqual(data['stories'][0]['title'], 'Story')
            self.assertFalse(data['busy'])
            self.assertEqual(client.get('/api/locations').json['stories'][0]['title'], 'Story')
            fetch.assert_called_once()

    def test_summary(self):
        self.assertEqual(app.parse(RSS, 'BBC', 'World')[0]['summary'], 'Hello world')

    def test_invalid_url(self):
        with self.assertRaises(ValueError):
            app.parse(RSS.replace('https://','javascript:'), 'BBC','World')

    def test_outage(self):
        with TemporaryDirectory() as tmp, patch.object(app,'DB',tmp+'/test.db'), patch.object(
                app,'FEEDS',{('BBC','World'):'test'}), patch.object(app,'fetch') as fetch:
            fetch.side_effect = [app.parse(RSS,'BBC','World'), None]
            client = app.app.test_client()
            client.get('/api/news')
            with app.lock:
                pass
            with patch('app.time.time', return_value=2200000000):
                client.get('/api/news')
                with app.lock:
                    data = client.get('/api/news').json
                self.assertTrue(data['stories'][0]['cached'])
                self.assertEqual(data['failed'], ['BBC · World'])


class InsightsTest(unittest.TestCase):
    def test_points_and_tone(self):
        from insights import analyze
        text = ' '.join(f'Excellent news for the local community number {i}.' for i in range(5))
        tone, points = analyze('Great results', text)
        self.assertEqual(tone, 'Positive')
        self.assertEqual(len(points), 3)
        self.assertTrue(all(p in text for p in points))
        self.assertEqual(analyze('Terrible disaster', ''), ('Negative', []))
        self.assertEqual(analyze('Meeting at noon', '')[0], 'Neutral')

    def test_coverage(self):
        from insights import enrich
        rows = [dict(url=str(i), source=str(i), date=date, title=title, summary='', topic=str(i))
                for i, (date, title) in enumerate([(100000,'Delhi airport cancels flights'),
                    (99990,'Delhi airport delays flights'), (1,'Ancient pottery discovered')])]
        digest = enrich(rows, 100001)
        self.assertEqual(rows[0]['related'], ['1'])
        self.assertEqual(digest, ['0'])

    def test_event_boundaries(self):
        from insights import enrich
        rows = [dict(url=str(i), source=str(i), date=200000, title='Delhi airport cancels flights in fog', summary='', topic='India') for i in range(8)]
        rows[4]['title'] = 'Fog forces Delhi airport flight cancellations'
        rows[5]['title'] = 'Delhi airport opens new terminal'
        rows[6]['date'] = 1
        rows[7]['source'] = '0'
        rows.append(rows[0].copy())
        enrich(rows, 200000)
        for i in (0,1,2,3,4,7):
            self.assertEqual(set(rows[i]['related']),set('012347')-{str(i)})
        self.assertEqual(rows[-1]['related'], rows[0]['related'])
        self.assertFalse(rows[5]['related'])
        self.assertFalse(rows[6]['related'])
        self.assertIn('forces', rows[4]['focus'])

