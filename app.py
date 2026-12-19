from insights import enrich, group_events, sentiment, features
from collections import Counter
from functools import lru_cache
from datetime import datetime, timezone
import logging
import os
import re
import sqlite3
import threading
import time
import json
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from contextlib import closing

import requests
from bs4 import BeautifulSoup
from flask import Flask, render_template, jsonify, request

app = Flask(__name__)
DB = os.getenv("NEWS_DB", "news.db")
TTL = 600
FEEDS = {
    ("BBC", "World"): "https://feeds.bbci.co.uk/news/world/rss.xml",
    ("BBC", "Technology"): "https://feeds.bbci.co.uk/news/technology/rss.xml",
    ("BBC", "Science"): "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    ("The Guardian", "World"): "https://www.theguardian.com/world/rss",
    ("The Guardian", "Technology"): "https://www.theguardian.com/technology/rss",
    ("The Guardian", "Science"): "https://www.theguardian.com/science/rss",
    ("The Guardian", "Culture"): "https://www.theguardian.com/culture/rss",
    ("The Guardian", "India"): "https://www.theguardian.com/world/india/rss",
    ("The Hindu", "India"): "https://www.thehindu.com/news/national/feeder/default.rss",
    ("BBC", "Culture"): "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
    ("BBC", "Health"): "https://feeds.bbci.co.uk/news/health/rss.xml",
    ("BBC", "Sport"): "https://feeds.bbci.co.uk/sport/rss.xml",
    ("The Guardian", "Sport"): "https://www.theguardian.com/sport/rss",
    ("The Guardian", "Environment"): "https://www.theguardian.com/environment/rss",
    ("The Guardian", "Politics"): "https://www.theguardian.com/politics/rss",
    ("The Guardian", "Travel"): "https://www.theguardian.com/travel/rss",
    ("The Guardian", "Education"): "https://www.theguardian.com/education/rss",
    ("The Guardian", "Food"): "https://www.theguardian.com/food/rss",
    ("The Indian Express", "India"): "https://indianexpress.com/section/india/feed/",
    ("The Indian Express", "Education"): "https://indianexpress.com/section/education/feed/",
    ("The Indian Express", "Politics"): "https://indianexpress.com/section/political-pulse/feed/",
    ("The Indian Express", "Sport"): "https://indianexpress.com/section/sports/feed/",
    ("The Indian Express", "Health"): "https://indianexpress.com/section/lifestyle/health/feed/",
    ("Al Jazeera", "World"): "https://www.aljazeera.com/xml/rss/all.xml",
    ("NPR", "World"): "https://feeds.npr.org/1004/rss.xml",
    ("NPR", "Health"): "https://feeds.npr.org/1128/rss.xml",
    ("NPR", "Politics"): "https://feeds.npr.org/1014/rss.xml",
    ("Ars Technica", "Technology"): "https://feeds.arstechnica.com/arstechnica/index",
    ("TechCrunch", "Technology"): "https://techcrunch.com/feed/",
    ("NASA", "Space"): "https://www.nasa.gov/feed/",
    ("Space.com", "Space"): "https://www.space.com/feeds/all",
    ("ScienceDaily", "Science"): "https://www.sciencedaily.com/rss/top/science.xml",
    ("Mongabay", "Environment"): "https://news.mongabay.com/feed/",
}
lock = threading.Lock()


def clean(raw):
    return ' '.join(BeautifulSoup(raw or '', 'html.parser').get_text(' ', strip=True).split())


def parse(data, source, topic):
    result = []
    for item in ET.fromstring(data).iter('item'):
        try:
            url = (item.findtext('link') or '').strip()
            title = clean(item.findtext('title'))
            stamp = int(parsedate_to_datetime(item.findtext('pubDate') or '').timestamp())
            if not title or not valid(url) or stamp > time.time() + 300:
                continue
            images = [n.get('url', '') for n in item.iter()
                      if n.tag.split('}')[-1] in ('thumbnail', 'content', 'enclosure')
                      and valid(n.get('url', '')) and not n.get('type','').startswith(('audio','video'))]
            photo = images[-1] if images else ''
            if photo.startswith('https://ichef.bbci.co.uk/'):
                photo = re.sub(r'/\d+/', '/800/', photo, count=1)
            summary = clean(item.findtext('description')).replace('Continue reading...', '')
            result.append(dict(title=title, url=url, source=source, topic=topic,
                               date=stamp, photo=photo, summary=summary[:320], excerpt=summary[:4000]))
        except (TypeError, ValueError, OverflowError):
            continue
    if not result:
        raise ValueError('No usable stories')
    return result[:35]


def valid(url):
    return url.startswith('https://') and bool(urlsplit(url).hostname)


def fetch(key):
    try:
        with requests.get(FEEDS[key], headers={'User-Agent':'NewsPulse/1.0 RSS Reader'},
                          timeout=(4, 7), stream=True) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data) > 3000000:
                    raise ValueError('Feed too large')
        return parse(data, *key)
    except Exception as exc:
        logging.warning('%s: %s', key, exc)
        return None


def archive(db, rows, now):
    cutoff = (now // 86400 - 6) * 86400
    db.execute("""CREATE TABLE IF NOT EXISTS reports(
        url TEXT, topic TEXT, published INTEGER, body TEXT, PRIMARY KEY(url,topic))""")
    db.execute('DELETE FROM reports WHERE published < ?', (cutoff,))
    db.executemany('INSERT OR REPLACE INTO reports VALUES(?,?,?,?)', (
        (r['url'], r['topic'], r['date'], json.dumps({k:r[k] for k in
         ('url','source','topic','title','date','summary')}))
        for r in rows if r['date'] >= cutoff))


@lru_cache(4)
def coverage_data(bodies):
    unique, publishers = {}, {}
    for body in bodies:
        r = json.loads(body)
        p = publishers.setdefault(r['source'], dict(total=0, topics=Counter(),
                                    days=Counter(), tones=Counter()))
        p['topics'][r['topic']] += 1
        if r['url'] in unique:
            continue
        unique[r['url']] = r
        p['total'] += 1
        p['days'][r['date']//86400] += 1
        p['tones'][sentiment(r['title'])] += 1
        r['stamp'] = datetime.fromtimestamp(r['date'], timezone.utc).strftime('%d %b %H:%M')
    events = []
    seen = set()
    for url, group in group_events(unique, 7*86400).items():
        if url in seen or len(group) < 2:
            continue
        seen.update(group)
        reports = sorted((unique[u] for u in group), key=lambda r:(r['date'],r['url']))
        terms = set()
        for r in reports:
            labels = features(r['title'], '')[0]
            r['added'] = [v for k,v in labels.items() if k not in terms]
            terms.update(labels)
        events.append(reports)
    events.sort(key=lambda event: -event[-1]['date'])
    return events, sorted(publishers.items(), key=lambda item:-item[1]['total'])


@app.get('/coverage')
def coverage():
    now = int(time.time())
    today = now // 86400
    topic = request.args.get('topic', '')
    cache = load_feeds()
    with closing(sqlite3.connect(DB)) as db:
        bodies = tuple(b for b, in db.execute(
            "SELECT body FROM reports WHERE published BETWEEN ? AND ? AND (?='' OR topic=?) ORDER BY published DESC,url,topic",
            ((today-6)*86400,now,topic,topic)))
    events, publishers = coverage_data(bodies)
    days = [(d,time.strftime('%d %b',time.gmtime(d*86400))) for d in range(today-6,today+1)]
    return render_template('coverage.html', events=events, publishers=publishers,
        days=days, topic=topic, topics=sorted({t for _,t in FEEDS}),
        busy=lock.locked(), fresh=sum(1 for c,u,_ in cache.values() if u and c==u and now-u<=TTL), total=len(FEEDS))


def refresh(keys):
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            tasks = {pool.submit(fetch, key): key for key in keys}
            from concurrent.futures import as_completed
            for future in as_completed(tasks):
                key = tasks[future]
                rows = future.result()
                now = int(time.time())
                with closing(sqlite3.connect(DB)) as db, db:
                    if rows:
                        archive(db, rows, now)
                    db.execute("""INSERT INTO feeds VALUES(?,?,?,?)
                        ON CONFLICT(url) DO UPDATE SET checked=excluded.checked,
                        updated=coalesce(excluded.updated,updated),
                        body=coalesce(excluded.body,body)""",
                        (FEEDS[key], now, now if rows else None, json.dumps(rows) if rows else None))
    finally:
        lock.release()


@app.get('/')
def home():
    return render_template('index.html', topics=sorted({t for _, t in FEEDS}), publishers=sorted({p for p, _ in FEEDS}))


@app.get('/healthz')
def health():
    return {'status':'ok'}


def load_feeds():
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS feeds(url TEXT PRIMARY KEY, checked INTEGER, updated INTEGER, body TEXT)')
        cache = {r[0]:r[1:] for r in db.execute('SELECT * FROM feeds')}
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reports'").fetchone():
            archive(db, (r for _,_,body in cache.values() if body for r in json.loads(body)), int(time.time()))
    due = []
    for key, url in FEEDS.items():
        checked, updated, body = cache.get(url, (0, None, None))
        if time.time() - checked >= (TTL if updated == checked else 90):
            due.append(key)
    if due and lock.acquire(False):
        threading.Thread(target=refresh, args=(due,), daemon=True).start()
    return cache


@app.get('/api/news')
def news():
    cache = load_feeds()
    articles, failed, updates = [], [], []
    for key, url in FEEDS.items():
        checked, updated, body = cache.get(url, (0, None, None))
        if checked and updated != checked:
            failed.append(' · '.join(key))
        if body:
            updates.append(updated)
            for row in json.loads(body):
                row['cached'] = updated != checked or time.time()-updated > TTL
                articles.append(row)
    briefing = enrich(articles, time.time())
    return jsonify(briefing=briefing, stories=sorted(articles, key=lambda x:-x['date']), failed=failed,
                   busy=lock.locked(), updated=max(updates, default=None))


if __name__ == '__main__':
    from waitress import serve
    serve(app, host='0.0.0.0', port=int(os.getenv('PORT','5000')))

