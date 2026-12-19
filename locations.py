"""Offline place mentions for the current RSS snapshot."""
import re
import unicodedata
from functools import lru_cache
from geonamescache import GeonamesCache

STATES = dict(zip(
    '01 02 03 05 07 09 10 11 12 13 16 17 18 19 20 21 22 23 24 25 26 28 29 30 31 33 34 35 36 37 38 39 40 41 52'.split(),
    ('Andaman and Nicobar Islands|Andhra Pradesh|Assam|Chandigarh|Delhi|Gujarat|Haryana|'
     'Himachal Pradesh|Jammu and Kashmir|Kerala|Maharashtra|Manipur|Meghalaya|Karnataka|'
     'Nagaland|Odisha|Puducherry|Punjab|Rajasthan|Tamil Nadu|Tripura|West Bengal|Sikkim|'
     'Arunachal Pradesh|Mizoram|Goa|Bihar|Madhya Pradesh|Uttar Pradesh|Chhattisgarh|'
     'Jharkhand|Uttarakhand|Telangana|Ladakh|Dadra and Nagar Haveli and Daman and Diu').split('|'),
    strict=True))
# Avoid common names, sports teams and everyday English words.
AMBIGUOUS = set('Reading Nice Mobile Orange Bath Hope Victoria Hamilton Jackson Austin Charlotte Jordan Georgia Chad Turkey May Sale Young Spring Union Clinton Madison Lincoln Londoner Manchester Liverpool Chelsea Arsenal Washington Boston Phoenix King Trump Richmond Newport Derby York Kent Delhi'.lower().split())


AMBIGUOUS.update({'kennedy','pereira','salem','victor','newton','jacksonville beach'})


def plain(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text)
                   if not unicodedata.combining(c))


@lru_cache(1)
def directory():
    geo = GeonamesCache()
    countries = geo.get_countries()
    states = geo.get_us_states()
    names = {}
    for city in sorted(geo.get_cities().values(), key=lambda c:c['population']):
        code, region = city['countrycode'], city['admin1code']
        name = plain(city['name'])
        if code not in countries or len(name)<4 or name.lower() in AMBIGUOUS:
            continue
        country = countries[code]
        if city['population'] < (50000 if code=='IN' else 400000) and city['name'] != country['capital']:
            continue
        state = STATES.get(region,'') if code=='IN' else ''
        if code=='US':
            state = states.get(region,{}).get('name','')
        names[name.lower()] = (country['name'],state,name)
    for state in states.values():
        name = state['name']
        if name.lower() not in AMBIGUOUS:
            names[name.lower()] = ('United States',name,'')
    for state in [*STATES.values(),'Lakshadweep']:
        names[state.lower()] = ('India',state,'')
    for c in countries.values():
        name = plain(c['name']).lower()
        if name not in AMBIGUOUS:
            names[name] = (c['name'],'','')
    for alias,code in {'Britain':'GB','England':'GB','Scotland':'GB','Wales':'GB',
                       'America':'US','USA':'US','UAE':'AE','Gaza':'PS','West Bank':'PS',
                       'Turkiye':'TR','South Korea':'KR','North Korea':'KP'}.items():
        names[alias.lower()] = (countries[code]['name'],'','')
    for name,state in [('Delhi','Delhi'),('New Delhi','Delhi'),('Bengaluru','Karnataka'),
                       ('Mumbai','Maharashtra'),('Chennai','Tamil Nadu'),('Kolkata','West Bengal'),
                       ('Hyderabad','Telangana'),('Gurugram','Haryana'),('Kochi','Kerala'),
                       ('Chandigarh','Chandigarh'),('Noida','Uttar Pradesh')]:
        names[name.lower()] = ('India',state,name)
    for alias,city in [('bangalore','bengaluru'),('bombay','mumbai'),('calcutta','kolkata'),
                       ('gurgaon','gurugram'),('madras','chennai')]:
        names[alias] = names[city]
    names['new york city'] = ('United States','New York','New York City')
    names['nyc'] = names['new york city']
    names['washington dc'] = ('United States','District of Columbia','Washington DC')
    return names


@lru_cache(8192)
def mentions(text):
    names = directory()
    text = re.sub(r'\bU\.?S\.?(?!\w)', 'United States', text)
    text = re.sub(r'\bU\.?K\.?(?!\w)', 'United Kingdom', text)
    words = re.findall(r"[\w'-]+|[^\w\s]", plain(text))
    found = set()
    i = 0
    while i<len(words):
        if words[i][:1].isupper():
            for end in range(min(len(words),i+8),i,-1):
                key = ' '.join(words[i:end]).lower().removesuffix("'s")
                if key in names:
                    found.add(names[key])
                    i = end-1
                    break
        i += 1
    return found


def regional_news(rows):
    stories = {}
    for row in rows:
        story = stories.setdefault(row['url'], {**{k:row[k] for k in
            ('url','title','source','date','summary')}, 'topics':set(), 'places':set()})
        story['topics'].add(row['topic'])
        for text in [row['title'],row['summary'],*row.get('places',[])]:
            story['places'].update(mentions(text))
    for story in stories.values():
        places = story['places']
        if 'India' in story['topics']:
            places.add(('India','',''))
        story['places'] = sorted(p for p in places if not any(
            q[0]==p[0] and (not p[1] or q[1]==p[1]) and q!=p and not p[2]
            and (q[1] or q[2]) for q in places))
        story['topics'] = sorted(story['topics'])
    return sorted(stories.values(),key=lambda r:-r['date'])
