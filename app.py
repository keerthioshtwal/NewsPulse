from insights import enrich, group_events
from locations import regional_news
from collections import defaultdict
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
SERVERLESS = os.getenv("VERCEL") == "1"
DB = os.getenv("NEWS_DB") or ("/tmp/newspulse.db" if SERVERLESS else "news.db")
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
            places = [clean(n.text) for n in item if n.tag.split('}')[-1].lower()
                      in ('location', 'city', 'country', 'state', 'spatial', 'category') and n.text]
            result.append(dict(title=title, url=url, source=source, topic=topic, places=places,
                               date=stamp, photo=photo, summary=summary[:320], excerpt=summary[:4000],
                               report=clean(item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded')) or summary))
        except (TypeError, ValueError, OverflowError):
            continue
    if not result:
        raise ValueError('No usable stories')
    return result


def valid(url):
    return url.startswith('https://') and bool(urlsplit(url).hostname)


def fetch(key):
    try:
        with requests.get(FEEDS[key], headers={'User-Agent':'NewsPulse/1.0 RSS Reader'},
                          timeout=(3, 5) if SERVERLESS else (4, 7), stream=True) as response:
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


HISTORY = 30 * 86400


def archive(db, rows, now):
    db.execute("""CREATE TABLE IF NOT EXISTS timeline(
        id INTEGER PRIMARY KEY, url TEXT, published INTEGER, body TEXT)""")
    db.execute('CREATE INDEX IF NOT EXISTS by_url ON timeline(url,id)')
    db.execute("""CREATE TABLE IF NOT EXISTS tags(
        url TEXT, topic TEXT, PRIMARY KEY(url,topic))""")
    # Keep the opening report while a story URL is still being updated.
    db.execute('DELETE FROM timeline WHERE url IN (SELECT url FROM timeline GROUP BY url HAVING max(published) < ?)', (now-HISTORY,))
    db.execute('DELETE FROM tags WHERE url NOT IN (SELECT url FROM timeline)')
    for row in rows:
        url = row['url']
        last = db.execute('SELECT published,body FROM timeline WHERE url=? ORDER BY id DESC LIMIT 1', (url,)).fetchone()
        stamp = row['date']
        if not last and stamp < now-HISTORY:
            continue
        db.execute('INSERT OR IGNORE INTO tags VALUES(?,?)', (url,row['topic']))
        report = {k:row[k] for k in ('url','source','title','summary','date')}
        report['text'] = row.get('report') or row.get('excerpt') or row['summary']
        report['revision'] = bool(last)
        if last:
            old = json.loads(last[1])
            if report['title'] == old['title'] and report['text'] == old['text']:
                continue
            if stamp < old['date']:
                continue
            if report['title'] == old['title'] and report['text'].startswith(old['text']) and old.get('legacy'):
                report['revision'] = old['revision']
                db.execute('UPDATE timeline SET body=? WHERE url=? AND published=?',
                           (json.dumps(report), url, last[0]))
                continue
            if stamp <= last[0]:
                stamp = max(last[0], now)
                report['observed'] = True
        elif 'report' not in row:
            report['legacy'] = True
        db.execute('INSERT INTO timeline(url,published,body) VALUES(?,?,?)',
                   (url,stamp,json.dumps(report)))


@lru_cache(2)
def coverage_data(records):
    versions = defaultdict(list)
    for ident, stamp, body in records:
        r = json.loads(body)
        r.update(id=ident, date=stamp, stamp=datetime.fromtimestamp(
            stamp, timezone.utc).strftime('%d %b %Y, %H:%M UTC'))
        versions[r['url']].append(r)
    # Match both opening and current headlines, keeping every version together.
    candidates = {r['id']:r for rows in versions.values() for r in (rows[0], rows[-1])}
    groups = group_events(candidates, HISTORY)
    links = defaultdict(set)
    for key, group in groups.items():
        links[candidates[key]['url']].update(candidates[i]['url'] for i in group)
    events = []
    seen = set()
    for url in versions:
        if url in seen:
            continue
        pending, reports = [url], []
        while pending:
            u = pending.pop()
            if u in seen:
                continue
            seen.add(u)
            reports.extend(versions[u])
            pending.extend(links[u]-seen)
        reports.sort(key=lambda r:(r['date'],r['id']))
        events.append(reports)
    return sorted(events, key=lambda e:(len(e)>1,e[-1]['date']), reverse=True)


@app.get('/coverage')
def coverage():
    now = int(time.time())
    topic = request.args.get('topic', '')
    query = request.args.get('q', '').strip()
    load_feeds()
    with closing(sqlite3.connect(DB)) as db:
        records = tuple(db.execute('SELECT id,published,body FROM timeline WHERE published<=? ORDER BY published,id', (now,)))
        urls = {u for u, in db.execute('SELECT url FROM tags WHERE topic=?', (topic,))}
    events = [e for e in coverage_data(records)
              if (not topic or any(r['url'] in urls for r in e))
              and (not query or any(query.casefold() in r['title'].casefold() for r in e))]
    page = max(1, min(request.args.get('page', 1, type=int), (len(events)+24)//25))
    return render_template('coverage.html', events=events[(page-1)*25:page*25],
        page=page, count=len(events), topic=topic, query=query,
        topics=sorted({t for _,t in FEEDS}), busy=lock.locked())


def refresh(keys):
    try:
        with ThreadPoolExecutor(max_workers=16 if SERVERLESS else 6) as pool:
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


def read_cache():
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS feeds(url TEXT PRIMARY KEY, checked INTEGER, updated INTEGER, body TEXT)')
        cache = {r[0]:r[1:] for r in db.execute('SELECT * FROM feeds')}
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='timeline'").fetchone():
            rows = [r for _,_,body in cache.values() if body for r in json.loads(body)]
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reports'").fetchone():
                known = {r['url'] for r in rows}
                rows.extend(r for b, in db.execute('SELECT body FROM reports')
                            if (r := json.loads(b))['url'] not in known)
            archive(db, rows, int(time.time()))
    return cache


def load_feeds():
    cache = read_cache()
    due = []
    for key, url in FEEDS.items():
        checked, updated, body = cache.get(url, (0, None, None))
        if time.time() - checked >= (TTL if updated == checked else 90):
            due.append(key)
    if due and lock.acquire(False):
        if SERVERLESS:
            # A function may be suspended as soon as its response is returned.
            refresh(due)
            return read_cache()
        threading.Thread(target=refresh, args=(due,), daemon=True).start()
    return cache


@app.get('/locations')
def locations():
    return render_template('locations.html')


@app.get('/api/locations')
def location_data():
    cache = load_feeds()
    rows = (r for url in FEEDS.values() if url in cache and cache[url][2]
            for r in json.loads(cache[url][2]))
    return jsonify(stories=regional_news(rows), busy=lock.locked())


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
            for row in json.loads(body)[:35]:
                row.pop('report', None)
                row['cached'] = updated != checked or time.time()-updated > TTL
                articles.append(row)
    briefing = enrich(articles, time.time())
    return jsonify(briefing=briefing, stories=sorted(articles, key=lambda x:-x['date']), failed=failed,
                   busy=lock.locked(), updated=max(updates, default=None))


if __name__ == '__main__':
    from waitress import serve
    serve(app, host='0.0.0.0', port=int(os.getenv('PORT','5000')))

