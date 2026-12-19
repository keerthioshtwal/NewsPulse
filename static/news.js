const $ = s => document.querySelector(s)
const create = (tag, text, cls) => {
  const el = document.createElement(tag)
  if (text) el.textContent = text
  if (cls) el.className = cls
  return el
}
let stories = [], saved = [], library = false, topic = 'All', limit = 12, timer
try { saved = JSON.parse(localStorage.getItem('news-v1') || '[]') } catch {}
let prefs = {dark:false, compact:false, topics:[]}
try { Object.assign(prefs, JSON.parse(localStorage.getItem('reading-v1'))) } catch {}
function preferences() {
  document.body.classList.toggle('dark',prefs.dark)
  document.body.classList.toggle('compact',prefs.compact)
  $('#layout').setAttribute('aria-pressed',prefs.compact)
  $('#theme').setAttribute('aria-pressed',prefs.dark)
  $('#theme').textContent = prefs.dark ? '☀' : '☾'
  try { localStorage.setItem('reading-v1',JSON.stringify(prefs)) } catch {}
}
preferences()
$('#theme').onclick = ()=>{ prefs.dark=!prefs.dark; preferences() }
$('#layout').onclick = ()=>{ prefs.compact=!prefs.compact; preferences(); render() }
const dialog = $('dialog')
const boxes = [...dialog.querySelectorAll('input')]
$('#edit').onclick = ()=>{
  boxes.forEach(b=>b.checked=prefs.topics.includes(b.value))
  dialog.returnValue=''
  dialog.showModal()
}
dialog.onclose = ()=>{
  if (dialog.returnValue!=='apply') return
  prefs.topics=boxes.filter(b=>b.checked).map(b=>b.value)
  preferences()
  library=false
  $('#clear').click()
  $('nav button:nth-child(2)').click()
}
const format = ms => new Date(ms).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})
function age(date) {
  const mins = Math.max(0, Math.floor((Date.now()/1000-date)/60))
  return mins < 1 ? 'Just now' : mins < 60 ? mins+'m ago' : mins < 1440 ? Math.floor(mins/60)+'h ago' : new Date(date*1000).toLocaleDateString()
}
let digest = [], byUrl = new Map()
const read = new Set(prefs.read || [])
let unread = false
function visited(s) {
  read.add(s.url)
  prefs.read = [...read].slice(-800)
  preferences()
  setTimeout(render, 0)
}
$('#unread').onclick=()=>{
  unread=!unread
  reset()
}
function resizeReader() {
  $('#reader').classList.toggle('large',!!prefs.large)
  $('#size').setAttribute('aria-pressed',!!prefs.large)
}
resizeReader()
$('#size').onclick=()=>{
  prefs.large=!prefs.large
  resizeReader()
  preferences()
}
function citation(s) {
  const a = create('a',s.source+' · '+s.title,'citation')
  a.href=s.url
  a.onclick=()=>visited(s)
  a.target='_blank'
  a.rel='noopener noreferrer'
  return a
}
let perspectives=false
$('#perspectives').onclick=()=>{
  perspectives=!perspectives
  reset()
}
function reports(s) {
  const item=byUrl.get(s.url)
  if(!item?.related?.length) return []
  return [item,...item.related.map(url=>byUrl.get(url)).filter(Boolean)].sort((a,b)=>a.date-b.date)
}
const sources=items=>[...new Set(items.map(x=>x.source))]
function compare(items) {
  const content=openReader('One story, multiple perspectives')
  $('#reader').classList.add('wide')
  content.append(create('p',sources(items).length+' publishers · '+items.length+' reports · Earliest first · Local time'))
  content.append(create('p','Highlighted words appear in this publisher’s headlines alone within this group. Matches are automatic and may include related events.','note'))
  const grid=create('div','','comparison')
  for(const s of items) {
    const report=create('section','','report')
    const date=new Date(s.date*1000)
    const stamp=create('time',date.toLocaleString([], {day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'}))
    stamp.dateTime=date.toISOString()
    const headline=citation(s)
    headline.replaceChildren()
    const focus=new Set(s.focus.map(w=>w.toLowerCase()))
    for(const part of s.title.split(/([A-Za-z]{3,}|[0-9]+)/)) {
      headline.append(focus.has(part.toLowerCase()) ? create('mark',part) : part)
    }
    headline.append(' ↗')
    report.append(create('b',s.source),stamp,headline)
    if(s.summary) report.append(create('p',s.summary+(s.summary.length===320?'…':'')))
    else report.append(create('p','No publisher excerpt available.'))
    grid.append(report)
  }
  content.append(grid)
}
function compareButton(items) {
  const btn=create('button','Compare '+sources(items).length+' publishers ↗','compare')
  btn.onclick=()=>compare(items)
  return btn
}
function eventCard(s) {
  const items=reports(s)
  const el=create('article','','event')
  el.append(create('b',s.topic+' · '+items.length+' reports'),create('h3',s.title),create('p',sources(items).join('  /  ')),compareButton(items))
  return el
}
function openReader(title) {
  $('#reader').classList.remove('wide')
  const content = $('#content')
  const heading = create('h2',title)
  heading.id='readerTitle'
  content.replaceChildren(heading)
  $('#reader').showModal()
  $('#reader').scrollTop=0
  return content
}
function showStory(s) {
  const content = openReader(s.title)
  content.append(create('p',s.source+' · '+age(s.date)),create('b','Key points'))
  const list=create('ul')
  for(const point of s.points || []) list.append(create('li',point))
  content.append(list.children.length ? list : create('p',s.summary || 'Only a headline is available.'))
  if(s.tone) content.append(create('p',s.tone+' wording · TextBlob estimates tone from the headline and feed text. It can misread context.'))
  const original = citation(s)
  original.textContent='Read at '+s.source+' ↗'
  const copy=create('button','Copy article link','details')
  copy.onclick=async()=>{
    try { await navigator.clipboard.writeText(s.url); copy.textContent='Link copied ✓' }
    catch { window.prompt('Copy article link',s.url) }
  }
  content.append(original,copy)
  const matches=(s.related || []).map(url=>byUrl.get(url)).filter(Boolean)
  if(matches.length) content.append(create('b','Related coverage'))
  for(const other of matches) content.append(citation(other))
}
$('#daily').onclick=()=>{
  const content=openReader('Daily briefing')
  content.append(create('p','Past 24 hours  ·  '+digest.length+' stories from across your news sources'))
  let number=0
  for(const url of digest) {
    const s=byUrl.get(url)
    if(!s) continue
    const entry=create('section','','entry')
    const link=citation(s)
    link.textContent=s.title+' ↗'
    entry.append(create('span',String(++number).padStart(2,'0'),'num'),create('b',s.topic),
      create('span',s.source+' · '+age(s.date),'credit'),link)
    if(s.points.length) entry.append(create('p',s.points[0]))
    content.append(entry)
  }
}
function highlights(data) {
  digest=data.briefing || []
  byUrl=new Map(stories.map(s=>[s.url,s]))
  $('#daily').hidden=!digest.length
}
function card(s, kind) {
  const article = create('article', '', kind)
  const link = create('a')
  link.href = s.url
  link.onclick=()=>visited(s)
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  if (!prefs.compact && kind !== 'rail' && s.photo) {
    const img = create('img')
    img.alt = ''
    img.referrerPolicy = 'no-referrer'
    img.loading = kind === 'lead' ? 'eager' : 'lazy'
    img.onerror = () => img.remove()
    img.src = s.photo
    const frame = create('div','','photo')
    frame.append(img)
    link.append(frame)
  }
  const info = create('div', '', 'info')
  info.append(create('b',s.topic), create('span',s.source+'  ·  '+age(s.date)+(s.cached ? '  ·  Cached' : '')))
  if(read.has(s.url)) info.append(create('span','✓ Read'))
  link.append(info, create('h3', s.title))
  if (kind === 'lead' && s.summary) link.append(create('p',s.summary))
  const marked = saved.some(x => x.url === s.url)
  const btn = create('button','','mark')
  btn.title = marked ? 'Remove from saved' : 'Save story'
  btn.setAttribute('aria-label',btn.title+' — '+s.title)
  btn.setAttribute('aria-pressed',marked)
  btn.innerHTML = '<svg width="17" height="21" viewBox="0 0 18 22" aria-hidden="true"><path d="M2 2H16V20L9 15L2 20Z" stroke="currentColor" stroke-width="1.7"/></svg>'
  btn.onclick = () => {
    const next = marked ? saved.filter(x=>x.url!==s.url) : [s,...saved]
    try { localStorage.setItem('news-v1',JSON.stringify(next)) }
    catch { alert('Browser storage unavailable. Story list unchanged.'); return }
    saved = next
    render()
  }
  const current=byUrl.get(s.url) || s
  const details=create('button','Key points ↗','details')
  details.onclick=()=>showStory(current)
  const actions=create('div','','actions')
  actions.append(details)
  if(current.tone) actions.append(create('span',current.tone+' tone',current.tone))
  const group=reports(current)
  if(group.length) actions.append(compareButton(group))
  article.append(link, btn, actions)
  return article
}
function reset() { limit = 12; render() }
function render() {
  $('#today').textContent = new Date().toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric',year:'numeric'})
  $('#count').textContent = saved.length
  $('#saved').setAttribute('aria-pressed',library)
  const q = $('#query').value.trim().toLowerCase()
  const source = $('#source').value
  $('h1').textContent = library ? 'Saved stories' : q ? 'Search results' : topic==='All' ? 'The Briefing' : topic
  $('#unread').setAttribute('aria-pressed',unread)
  const seen = new Set()
  $('#perspectives').setAttribute('aria-pressed',perspectives)
  if(perspectives) $('h1').textContent='Perspectives'
  let rows = (library?saved:stories).filter(s=>{
    if(perspectives && !byUrl.get(s.url)?.related?.length) return false
    if ((unread && read.has(s.url)) || ($('#period').value > 0 && Date.now()/1000-s.date > Number($('#period').value)*3600) ||
        (topic==='My feed' ? !prefs.topics.includes(s.topic) : topic!=='All' && s.topic!==topic) || (source && source!==s.source) ||
        !(s.title+' '+s.summary).toLowerCase().includes(q) || seen.has(s.url) || (!perspectives && seen.has(s.title))) return false
    seen.add(s.url); seen.add(s.title)
    return true
  })
  const feed = $('#feed')
  feed.replaceChildren()
  $('#matches').textContent = rows.length+' stories · '+new Set(rows.map(s=>s.source)).size+' publishers'
  if (topic==='My feed' && !prefs.topics.length) {
    feed.append(create('p','Choose Customize feed to follow topics here.'))
    return
  }
  if(perspectives) {
    const included=new Set()
    rows=rows.filter(s=>{
      if(included.has(s.url)) return false
      for(const item of reports(s)) included.add(item.url)
      return true
    })
    $('#matches').textContent=rows.length+' matched events · Open an event to see all matching publishers across the feed'
    if(!rows.length) feed.append(create('p','No multi-publisher matches in this selection. Try clearing filters or checking back after the next update.'))
  }
  if (!rows.length && !perspectives) {
    if (library || stories.length) feed.append(create('p', library && !saved.length ? 'Use the bookmark on any story to save it here.' : 'No matches. Try another topic or clear your filters.'))
    return
  }
  if (!perspectives && !prefs.compact && !library && !q && rows.length>=5) {
    const feature = create('section','','feature')
    const rail = create('aside')
    rail.append(create('h2','Latest updates'))
    let i = rows.slice(0,10).findIndex(s=>s.photo)
    feature.append(card(rows.splice(Math.max(i,0),1)[0],'lead'),rail)
    rows.splice(0,4).forEach(s=>rail.append(card(s,'rail')))
    feed.append(feature)
    if (rows.length) feed.append(create('h2','More stories'))
  }
  const grid = create('section','','grid')
  rows.slice(0,limit).forEach(s=>grid.append(perspectives ? eventCard(s) : card(s,'tile')))
  feed.append(grid)
  if (rows.length>limit) {
    const more = create('button','Show more stories','more')
    more.onclick = ()=>{ limit+=12; render() }
    feed.append(more)
  }
}
for (const btn of $('nav').children) {
  const name = btn.textContent
  btn.setAttribute('aria-pressed',name===topic)
  btn.onclick = ()=>{
    topic=name
    for (const b of $('nav').children) b.setAttribute('aria-pressed',b===btn)
    reset()
  }

}
$('#saved').onclick = ()=>{
  library=!library
  $('#clear').click()
 }
$('#period').onchange = reset
$('#clear').onclick = ()=>{
  $('#query').value=$('#source').value=''
  unread=false
  perspectives=false
  $('#period').value='0'
  $('nav button').click()
  $('nav').scrollLeft=0
}
$('#query').oninput = reset
$('#source').onchange = reset
async function update(retried = false) {
  let delay = 60000
  try {
    const response = await fetch('/api/news',{cache:'no-store',signal:AbortSignal.timeout(45000)})
    if (!response.ok) {
      if (!retried && response.status >= 500) {
        $('#status').textContent = 'Reconnecting to the news service…'
        timer=setTimeout(()=>update(true),2000)
        return
      }
      $('#status').textContent = 'News service error ('+response.status+'). Retrying in a minute.'
      timer=setTimeout(update,delay)
      return
    }
    const data = await response.json()
    stories = data.stories
    highlights(data)
    $('#status').textContent = (data.busy ? 'Updating stories…' : data.updated ? 'Last update '+age(data.updated)+' · '+format(data.updated*1000) : 'Publishers unavailable. Retrying automatically.') +
      (data.failed.length ? '  /  Delayed feeds: '+data.failed.join(', ') : '')
    if (data.busy) delay=2000
    render()
  } catch { $('#status').textContent='Connection interrupted. Retrying in a minute.' }
  timer=setTimeout(update,delay)
}
render()
update()
