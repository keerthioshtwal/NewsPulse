import unittest
from locations import mentions, regional_news
from app import parse
from test_news import RSS


class LocationsTest(unittest.TestCase):
    def test_aliases_and_boundaries(self):
        self.assertEqual(mentions('Bangalore and Bengaluru'), {('India','Karnataka','Bengaluru')})
        self.assertEqual(mentions('New Delhi'), {('India','Delhi','New Delhi')})
        self.assertFalse(mentions('Reading the news helps us understand Kennedy'))
        self.assertIn(('United States','',''), mentions('U.S. trade talks'))

    def test_tags_topics_and_cross_border(self):
        rss = RSS.replace('</item>', '<city>Mumbai</city><category>London</category></item>')
        row = parse(rss,'BBC','India')[0]
        stories = regional_news([row,dict(row,topic='Technology'),row])
        self.assertEqual(len(stories),1)
        self.assertEqual(stories[0]['topics'],['India','Technology'])
        self.assertEqual(stories[0]['places'],[('India','Maharashtra','Mumbai'),
                                               ('United Kingdom','','London')])

    def test_missing_location(self):
        row = parse(RSS,'BBC','World')[0]
        self.assertEqual(regional_news([row])[0]['places'],[])
        self.assertEqual(regional_news([dict(row,topic='India')])[0]['places'],[('India','','')])
