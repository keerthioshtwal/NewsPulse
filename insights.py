"""Local, extractive analysis of publisher-supplied English text."""
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from textblob import TextBlob

STOP = set("""the and for with from new that this over into why how what after before
more about than has have had says say said amid are was were will can could would
their his her its they them you your but not out all who which first live news
updates latest day year years now when where one two three just may also five
back top time against other like these best only still some our watch today
here most world week last next take get gets under down off make made""".split())


def words(text):
    return [w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP]


@lru_cache(4096)
def analyze(title, text):
    tone = sentiment(title + '. ' + text)
    sentences = list(dict.fromkeys(
        s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9“])', text)
        if len(s.split()) >= 5 and s.strip() != title))
    # Rank sentences by similarity to the headline and document centroid.
    weights = Counter(words(text) + words(title) * 3)
    def rank(i):
        tokens = set(words(sentences[i]))
        return sum(weights[t] for t in tokens) / math.sqrt(1 + len(tokens))
    chosen = sorted(range(len(sentences)), key=rank, reverse=True)[:3]
    return tone, [sentences[i] for i in sorted(chosen)]


from nltk.stem import SnowballStemmer

stem = lru_cache(20000)(SnowballStemmer('english').stem)


@lru_cache(4096)
def features(title, summary):
    labels = {stem(w.lower()): w for w in re.findall(r'[A-Za-z]{3,}|[0-9]+', title)
              if w.lower() not in STOP}
    return labels, set(map(stem, words(summary)))


@lru_cache(10000)
def sentiment(text):
    score = TextBlob(text).sentiment.polarity
    return 'Positive' if score > .1 else 'Negative' if score < -.1 else 'Neutral'


def group_events(unique, window=172800):
    # Score candidate pairs, then require every pair in a cluster to match.
    index = defaultdict(set)
    heads, bodies = {}, {}
    for url, r in unique.items():
        heads[url], bodies[url] = features(r['title'], r['summary'])
        for t in heads[url]:
            index[t].add(url)
    weight = {t: math.log(1 + len(unique)/len(ids)) for t, ids in index.items()}
    norm = {u: math.sqrt(sum(weight[t] for t in h)) for u,h in heads.items()}
    neighbors = defaultdict(set)
    edges = []
    for u,h in heads.items():
        hits = Counter(v for t in h for v in index[t] if v > u)
        for v,n in hits.items():
            if n < 2 or abs(unique[u]['date']-unique[v]['date']) > window:
                continue
            common = h.keys() & heads[v].keys()
            if sum(not t.isdigit() for t in common) < 2:
                continue
            similarity = sum(weight[t] for t in sorted(common))/(norm[u]*norm[v])
            support = len((bodies[u] & bodies[v]) - common)
            if not ((n >= 3 and similarity >= .44) or
                    (similarity >= .32 and support >= 3) or
                    (n == len(h) == len(heads[v]))):
                continue
            neighbors[u].add(v)
            neighbors[v].add(u)
            edges.append((-similarity,u,v))
    groups = {u:{u} for u in unique}
    for _,u,v in sorted(edges):
        left, right = groups[u], groups[v]
        if left is right or not all(right <= neighbors[x] for x in left):
            continue
        merged = left | right
        for x in merged:
            groups[x] = merged
    return groups


def cross_coverage(unique):
    heads = {u: features(r['title'], r['summary'])[0] for u,r in unique.items()}
    for u,group in group_events(unique).items():
        if len({unique[x]['source'] for x in group}) < 2:
            continue
        other_words = {t for x in group if unique[x]['source'] != unique[u]['source']
                       for t in heads[x]}
        unique[u]['focus'] = [label for t,label in heads[u].items() if t not in other_words]
        unique[u]['related'] = sorted(group - {u},key=lambda x:(unique[x]['date'],x))


def enrich(rows, now):
    unique = {}
    for row in rows:
        text = row.pop('excerpt', row['summary'])
        row['tone'], row['points'] = analyze(row['title'], text)
        row['related'] = []
        unique.setdefault(row['url'], row)
    cross_coverage(unique)
    for row in rows:
        original = unique[row['url']]
        row['related'] = original['related']
        row['focus'] = original.get('focus', [])

    recent = [r for r in unique.values() if now-r['date'] <= 86400]
    recent.sort(key=lambda r: (-len(r['related']), -r['date']))
    briefing, used, topics = [], set(), set()
    for row in recent:
        if row['topic'] in topics or row['url'] in used or used.intersection(row['related']):
            continue
        briefing.append(row['url'])
        topics.add(row['topic'])
        used.update([row['url'], *row['related']])
        if len(briefing) == 5:
            break
    return briefing

