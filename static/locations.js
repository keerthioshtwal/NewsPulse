const $ = id => document.getElementById(id)
const levels = ['country','state','city']
const tabs = [...document.querySelectorAll('nav button')]
let scope = 'All', stories = [], limit = 15, busy = false

function options(id, values) {
  const input = $(id), selected = input.value
  const names = [...new Set(values.filter(Boolean))].sort((a,b)=>a.localeCompare(b))
  input.replaceChildren(new Option('All',''), ...names.map(x=>new Option(x,x)))
  input.value = names.includes(selected) ? selected : ''
  input.disabled = !names.length
  return input.value
}

function distribution(rows, level, topic) {
  const groups = new Map()
  for (const row of rows) {
    const keys = level === 3 ? row.topics : row.matches.map(p=>p[level])
    for (const key of new Set(keys.filter(Boolean))) {
      if (level === 3 && topic && key !== topic) continue
      if (!groups.has(key)) groups.set(key,[])
      groups.get(key).push(row)
    }
  }
  const sorted = [...groups].sort((a,b)=>b[1].length-a[1].length)
  $('chartTitle').textContent = ['Topics by country','Topics by state','Topics by city','Stories by topic'][level]
  $('chart').replaceChildren()
  for (const [key,items] of sorted) {
    const button = document.createElement('button')
    button.textContent = key+' · '+items.length
    const bar = document.createElement('i')
    bar.style.width = 100*items.length/sorted[0][1].length+'%'
    button.append(bar)
    if (level < 3) {
      const counts = new Map()
      for (const item of items) for (const t of item.topics)
        if (!topic || t===topic) counts.set(t,(counts.get(t)||0)+1)
      const info = document.createElement('small')
      info.textContent = [...counts].sort((a,b)=>b[1]-a[1]).map(([t,n])=>t+' '+n).join(' · ')
      button.append(info)
    }
    button.onclick = () => {
      const select = $(levels[level] || 'topic')
      select.value = key
      select.onchange()
      $('chart').scrollTop = 0
    }
    $('chart').append(button)
  }
}

function render() {
  let rows = stories.map(s=>({...s,matches:s.places.filter(p=>
    scope==='All' || (scope==='India' && p[0]==='India') ||
    (scope==='International' && p[0]!=='India'))}))
    .filter(s=>scope==='Unclassified' ? !s.places.length : scope==='All' || s.matches.length)
  for (const [i,id] of levels.entries()) {
    const selected = options(id,rows.flatMap(s=>s.matches.map(p=>p[i])))
    if (selected) rows = rows.filter(s=>{
      s.matches = s.matches.filter(p=>p[i]===selected)
      return s.matches.length
    })
  }
  const topic = options('topic',rows.flatMap(s=>s.topics))
  if (topic) rows = rows.filter(s=>s.topics.includes(topic))
  let level = $('city').value ? 3 : $('state').value ? 2 :
    $('country').value || scope==='India' ? 1 : 0
  while (level<3 && !rows.some(s=>s.matches.some(p=>p[level]))) level++
  distribution(rows, level, topic)
  $('status').textContent = rows.length+' stories'+(busy?' · Refreshing feeds…':'')+
    (!rows.length && !busy?' · No matching stories in the current feeds.':'')
  $('feed').replaceChildren()
  for (const s of rows.slice(0,limit)) {
    const article = document.createElement('article')
    const meta = document.createElement('small')
    meta.textContent = s.source+' · '+new Date(s.date*1000).toLocaleString()+' · '+s.topics.join(', ')
    const title = document.createElement('h3'), link = document.createElement('a')
    link.href = s.url
    link.textContent = s.title+' ↗'
    link.target = '_blank'
    link.rel = 'noopener'
    title.append(link)
    const desc = document.createElement('p'), places = document.createElement('small')
    desc.textContent = s.summary
    places.textContent = s.places.map(p=>[...new Set(p.filter(Boolean))].reverse().join(', ')).join(' · ') || 'Unclassified'
    article.append(meta,title,desc,places)
    $('feed').append(article)
  }
  $('more').hidden = rows.length<=limit
}

tabs.forEach(tab=>tab.onclick=()=>{
  scope = tab.textContent
  for (const t of tabs) t.setAttribute('aria-pressed',t===tab)
  for (const id of levels) $(id).value=''
  limit=15
  render()
})
$('reset').onclick=()=>{ $('topic').value=''; tabs[0].click() }
for (const [index,id] of [...levels,'topic'].entries()) $(id).onchange=()=>{
  for (const child of levels.slice(index+1)) $(child).value=''
  limit=15
  render()
}
$('more').onclick=()=>{ limit+=15; render() }
async function load(){
  try {
    const response = await fetch('/api/locations',{cache:'no-store'})
    if (!response.ok) throw Error()
    const data = await response.json()
    stories = data.stories
    busy = data.busy
    render()
  } catch {
    $('status').textContent='Could not refresh the news. Retrying shortly.'
  }
  setTimeout(load,busy?5000:60000)
}
load()
