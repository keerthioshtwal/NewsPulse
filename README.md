# NewsPulse

A single-instance news reader built with Flask, BeautifulSoup, SQLite and Waitress. It reads RSS XML from 12 sources, including BBC, The Guardian, The Hindu, The Indian Express, NPR, Al Jazeera and NASA and cleans HTML summaries with BeautifulSoup. It does not fetch full articles. Photos load directly from publishers. Bookmarks are local to the browser.

## Reading options

Browse 13 categories across 33 feeds. Scroll the topic bar horizontally on smaller screens. Customize feed saves your topic choices under My feed. Use the moon button for dark mode and Compact for text-only headlines. These preferences and saved stories stay in the current browser. Search, publication time and publisher filters work together. Reset filters clears all three and returns to All within the current library.

## Run on Windows with Python 3.14

    py -3.14 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe app.py

Open http://localhost:5000. The first request starts the feed refresh. Active pages poll once per minute, or every two seconds during refresh. Successful feeds refresh after ten minutes. Failed feeds retry after 90 seconds and keep their previous results. The lead is the newest story with an image among the first ten, with chronological updates alongside. Duplicate URLs and identical headlines are hidden after filtering.

## Deploy

    docker build -t newspulse .
    docker run -d --name newspulse --restart unless-stopped -p 5000:5000 -v newspulse-data:/data newspulse

Alternatively deploy this directory as a Docker web service. Set PORT to the host's assigned port and use /healthz for process health. Provide outbound HTTPS and put the service behind HTTPS. Use a writable volume mounted at /data for cache persistence. Without it the cache rebuilds on redeployment. Run one instance. The refresh lock is in process. Inspect /api/news for failed feeds and last update. Before public or commercial use check each publisher's syndication and photo permissions and remove unlicensed feeds or images in app.py.

## Tests

    .\.venv\Scripts\python.exe -m unittest
    .\.venv\Scripts\python.exe -m pip install playwright
    .\.venv\Scripts\python.exe -m playwright install chromium
    .\.venv\Scripts\python.exe check.py

The browser smoke test needs live feeds including The Hindu. The unit tests run offline.

## Local language analysis

Key points selects up to three sentences from the RSS description (first 4,000 characters), using headline-weighted word frequencies. Short feeds may offer only a headline. TextBlob labels English wording with polarity above 0.1 positive and below -0.1 negative. Neutral includes unrecognized language. Tone does not measure truth, bias or the impact of events.

Choose Perspectives to browse one card per matched event, or use Compare on a story. Filters select events, then comparison includes all matching reports in the feed, ordered by local publication time. Gold highlights mark words whose English stems were absent from the other publishers’ headlines in that group. These differences do not establish bias or factual disagreement.

The matcher uses NLTK Snowball stems, inverse document frequency, headline cosine similarity and excerpt overlap. Each pair must match within 48 hours, preventing chains of weakly related stories. Repeated URLs count once. At least two publishers are required. Automated groups can miss paraphrases or combine related developments. Only currently fetched feeds are included. The rolling briefing chooses up to five topics by related coverage and recency and includes a selected sentence when available. The briefing covers all feeds independently of reader filters. No LLM, API key or corpus download is required.

Open Daily briefing for a numbered reading list. Aa switches type size. Opening a publisher link marks the story read. Unread only hides these links. Up to 800 opened URLs stay in browser storage. Key points includes a copy-link action.

