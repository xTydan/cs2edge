
const demoFixtures = [
  {id:'1win-nemiga', time:'07:00', a:'1win', b:'Nemiga', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'liquid-mibr', time:'07:00', a:'Liquid', b:'MIBR', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'astralis-mongolz', time:'09:30', a:'Astralis', b:'The MongolZ', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'flyquest-eternal-fire', time:'09:30', a:'FlyQuest', b:'Eternal Fire', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'aimclub-xmeta', time:'10:00', a:'aimclub', b:'XMETA', event:'CCT 2026 Europe Series 15', format:'BO3', group:'other', tier:'Other'},
  {id:'nip-navi', time:'12:00', a:'Ninjas in Pyjamas', b:'Natus Vincere', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'100t-parivision', time:'12:00', a:'100 Thieves', b:'PARIVISION', event:'PGL Major Singapore 2026 Stage 2', format:'BO3', group:'major', tier:'Major'},
  {id:'fnatic-brute', time:'12:00', a:'fnatic', b:'BRUTE', event:'ROG Journey Winter 2026', format:'BO3', group:'other', tier:'Other'},
  {id:'betclic-alliance', time:'12:00', a:'Betclic', b:'Alliance', event:'ROG Journey Winter 2026', format:'BO3', group:'other', tier:'Other'}
];
const mapNames = ['Ancient','Anubis','Dust2','Inferno','Mirage','Nuke','Cache'];
function formatDate(value, options) {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleDateString(undefined, options);
}
function formatTime(value) {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '—';
  return parsed.toLocaleTimeString(undefined, {hour:'2-digit',minute:'2-digit'});
}
const hasImportedFixturePayload = Boolean(
  window.CS2EDGE_DATA &&
  window.CS2EDGE_DATA.data_status === 'fixture_discovery_only' &&
  Array.isArray(window.CS2EDGE_DATA.matches)
);
const importedFixtures = hasImportedFixturePayload ? window.CS2EDGE_DATA.matches.map(item => {
  const startsAt = item.starts_at_utc || null;
  const eventName = item.event || 'Event TBA';
  return {
    id: item.match_id,
    time: formatTime(startsAt),
    dateLabel: formatDate(startsAt, {day:'2-digit',month:'short'}) || 'Date TBA',
    fullDateLabel: formatDate(startsAt, {day:'numeric',month:'long',year:'numeric'}) || 'Date to be confirmed',
    startsAt,
    a: item.team_a || 'TBA',
    b: item.team_b || 'TBA',
    teamAId: item.team_a_id || null,
    teamBId: item.team_b_id || null,
    event: eventName,
    format: item.best_of ? 'BO' + item.best_of : 'TBA',
    group: /major/i.test(eventName) ? 'major' : 'other',
    tier: item.event_tier || 'Unranked',
    source: item.source || 'data provider',
    status: item.status || 'upcoming'
  };
}) : [];
const fixtures = hasImportedFixturePayload ? importedFixtures : demoFixtures;
let currentFilter='all';
let currentMatch=fixtures[0];
const $ = (s,root=document)=>root.querySelector(s);
const $$ = (s,root=document)=>[...root.querySelectorAll(s)];

function fixtureRow(f){
  return `<div class="match-row"><div class="match-time">${f.time}</div><div><div class="match-teams"><span class="team-name">${f.a}</span><span class="versus">vs</span><span class="team-name">${f.b}</span></div><div class="event-name">${f.event}</div></div><div class="match-format">${f.format}</div><button class="row-arrow" data-open-match="${f.id}" aria-label="Open ${f.a} vs ${f.b}">→</button></div>`;
}
function renderDashboard(){
  $('#dashboardMatches').innerHTML = fixtures.length
    ? fixtures.slice(0,5).map(f=>fixtureRow(f)).join('')
    : '<div class="empty-list-note">No upcoming matches were returned by the connected data source.</div>';
  const count = $('#matchesScheduledCount');
  if (count) count.textContent = String(fixtures.length).padStart(2,'0');
  const note = $('#matchesDataNote');
  if (note) note.textContent = hasImportedFixturePayload ? 'Upcoming fixtures · connected data feed' : 'Reference fixtures · live data not connected';
  const panelTitle = $('#matchesPanelTitle');
  if (panelTitle) panelTitle.textContent = hasImportedFixturePayload ? 'Upcoming matches' : 'Reference matches';
  const panelSubtitle = $('#matchesPanelSubtitle');
  if (panelSubtitle) panelSubtitle.textContent = hasImportedFixturePayload ? 'Fixtures supplied by the configured match-data provider' : 'Fixtures transcribed from the supplied HLTV screenshot';
  const sourceNote = $('#matchesSourceNote');
  if (sourceNote) sourceNote.textContent = hasImportedFixturePayload ? 'Fixture metadata is imported automatically. Detailed HLTV statistics and map models are not connected yet.' : 'Reference fixtures are shown until an automated data source is configured.';
  const dateLabel = $('#dashboardDate');
  if (dateLabel) dateLabel.textContent = 'MATCH SCANNER · ' + new Date().toLocaleDateString(undefined,{day:'2-digit',month:'long',year:'numeric'}).toUpperCase();
  const allCount = $('[data-filter="all"] span');
  if (allCount) allCount.textContent = String(fixtures.length);
}
function renderMatches(){
  const term=($('#matchSearch')?.value||'').trim().toLowerCase();
  const filtered=fixtures.filter(f=>(currentFilter==='all'||f.group===currentFilter)&&(`${f.a} ${f.b} ${f.event}`).toLowerCase().includes(term));
  $('#matchesTable').innerHTML=filtered.map(f=>`<tr><td><strong>${f.time}</strong><br><span class="table-event">${f.dateLabel || '30 Nov'}</span></td><td><span class="table-match" data-open-match="${f.id}"><span class="team-pair">${f.a} <span class="versus">vs</span> ${f.b}</span></span></td><td><span class="table-event">${f.event}</span></td><td><span class="table-tag">${f.format}</span></td><td><span class="data-pending">Pending</span></td><td><button class="view-match" data-open-match="${f.id}">View →</button></td></tr>`).join('') || `<tr><td colspan="6" class="data-pending">No matches match your search.</td></tr>`;
}
function switchView(name){
  $$('.view').forEach(v=>v.classList.remove('active'));
  const target=$(`#view-${name}`); if(target) target.classList.add('active');
  $$('.nav-item').forEach(b=>b.classList.toggle('active',b.dataset.view===name || (name==='match-detail'&&b.dataset.view==='matches')));
  $('#topbarSection').textContent=name==='match-detail'?'Match analysis':name.charAt(0).toUpperCase()+name.slice(1);
  window.scrollTo({top:0,behavior:'smooth'});
  $('#sidebar').classList.remove('open');
}
function openMatch(id){
  currentMatch=fixtures.find(f=>f.id===id)||fixtures[0];
  if (!currentMatch) return;
  $('#detailEvent').textContent=currentMatch.event.toUpperCase();
  $('#detailTeamA').textContent=currentMatch.a;$('#detailTeamB').textContent=currentMatch.b;
  $('#detailDate').textContent=`${currentMatch.fullDateLabel || '30 November 2026'} · ${currentMatch.time}`;
  $('#detailFormat').textContent=currentMatch.format;$('#detailTier').textContent=currentMatch.tier;
  $$('.detail-tab').forEach(b=>b.classList.toggle('active',b.dataset.tab==='overview'));
  renderDetailTab('overview');switchView('match-detail');
}
function escapeStat(value){return String(value ?? '').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));}
function statPercent(value){return value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))?Number(value).toFixed(1)+'%':'Data unavailable';}
function statTeamRecord(teamId){const record=teamId&&window.CS2EDGE_TEAM_STATS_DATA?.teams?.[teamId];return record&&record.data_available?record:null;}
function statHistoryRecord(teamId){const record=teamId&&window.CS2EDGE_OPPONENT_HISTORY?.teams?.[teamId];return record&&Array.isArray(record.matches)?record:null;}
function recentTeamForm(teamId,count){
  const record=statHistoryRecord(teamId);if(!record)return 'Data unavailable';
  const played=record.matches.filter(m=>!m.is_forfeit&&m.result_type!=='forfeit'&&(m.team_result==='W'||m.team_result==='L')).sort((a,b)=>Date.parse(b.played_at||0)-Date.parse(a.played_at||0)).slice(0,count);
  if(!played.length)return 'Data unavailable';
  const wins=played.filter(m=>m.team_result==='W').length,losses=played.length-wins;
  return wins+'W–'+losses+'L · '+(wins/played.length*100).toFixed(0)+'% ('+played.length+'/'+count+')';
}
function teamStatPair(getter){return '<span class="stat-team-value">'+escapeStat(currentMatch.a)+': '+escapeStat(getter(currentMatch.teamAId))+'</span><span class="stat-team-value">'+escapeStat(currentMatch.b)+': '+escapeStat(getter(currentMatch.teamBId))+'</span>';}
function roundProfileValue(teamId,key){const record=statTeamRecord(teamId);return record?statPercent(record.side_economy?.[key]):'Data unavailable';}
function overviewStatGroups(){
  const form=[['Last 5 matches',id=>recentTeamForm(id,5)],['Last 10 matches',id=>recentTeamForm(id,10)],['Last 20 matches',id=>recentTeamForm(id,20)],['Opponent strength',()=>'Not validated · historical ranking dates unavailable']];
  const rounds=[['CT round win rate',id=>roundProfileValue(id,'ct_win_percent')],['T round win rate',id=>roundProfileValue(id,'t_win_percent')],['Pistol round win',id=>roundProfileValue(id,'pistol_win_percent')],['Opening duel success',()=>'Data unavailable · no connected source']];
  const context=[['Roster stability',()=>'Not supplied by current data source'],['LAN / online',()=>'Not supplied by current data source'],['Veto status',()=>'Not supplied by current data source'],['Format',()=>currentMatch.format||'Data unavailable']];
  const render=(title,rows,note='')=>'<article class="stat-group"><h4>'+title+'</h4>'+rows.map(([label,getter])=>'<div class="stat-line"><span>'+label+'</span><b>'+(label==='Format'?escapeStat(getter(null)):teamStatPair(getter))+'</b></div>').join('')+(note?'<p class="card-sub">'+note+'</p>':'')+'</article>';
  return '<div class="stat-groups">'+render('Team form',form,'Sample is shown as available matches / requested window. Smaller samples are not extrapolated.')+render('Round profile',rounds)+render('Match context',context)+'</div>';
}
function overviewContent(){return `
  <div class="detail-top-grid">
    <article class="detail-card"><h3>Match outlook</h3><p class="card-sub">Model output will appear after validation</p><div class="team-compare"><div><strong>${currentMatch.a}</strong><div class="big-placeholder">—</div><small>Win probability</small></div><div><strong>${currentMatch.b}</strong><div class="big-placeholder">—</div><small>Win probability</small></div></div></article>
    <article class="detail-card"><h3>Map advantage</h3><p class="card-sub">Opponent-adjusted map strength</p><div class="big-placeholder">—</div><div class="placeholder-caption">No map mismatch score generated</div></article>
    <article class="detail-card"><h3>Data coverage</h3><p class="card-sub">Source completeness for this fixture</p><div class="big-placeholder">—</div><div class="placeholder-caption">Coverage audit not connected</div></article>
  </div>
  <article class="detail-card"><h3>Map pool comparison</h3><p class="card-sub">Map win rates and sample sizes will be shown separately for both teams.</p><table class="map-table"><thead><tr><th>MAP</th><th>${currentMatch.a.toUpperCase()}</th><th>${currentMatch.b.toUpperCase()}</th><th>MODEL EDGE</th></tr></thead><tbody>${mapNames.map(m=>`<tr><td><span class="map-badge">${m}</span></td><td>— <span class="placeholder-caption">· sample pending</span></td><td>— <span class="placeholder-caption">· sample pending</span></td><td>—</td></tr>`).join('')}</tbody></table></article>
  ${overviewStatGroups()}`}
function mapsContent(){return `<article class="detail-card"><h3>Map-by-map performance</h3><p class="card-sub">The engine will compare map strength after adjusting for opponent level, recency and sample size.</p><table class="map-table"><thead><tr><th>MAP</th><th>${currentMatch.a}</th><th>${currentMatch.b}</th><th>CT / T SPLIT</th><th>EDGE</th></tr></thead><tbody>${mapNames.map(m=>`<tr><td><span class="map-badge">${m}</span></td><td>—</td><td>—</td><td>—</td><td>Pending</td></tr>`).join('')}</tbody></table></article><div class="stat-groups"><article class="stat-group"><h4>Map sample</h4>${['Maps played','Win rate','Recent map form'].map(x=>`<div class="stat-line"><span>${x}</span><b>—</b></div>`).join('')}</article><article class="stat-group"><h4>Round quality</h4>${['CT conversion','T conversion','Pistol rounds'].map(x=>`<div class="stat-line"><span>${x}</span><b>—</b></div>`).join('')}</article><article class="stat-group"><h4>Map context</h4>${['Pick frequency','Ban frequency','Decider frequency'].map(x=>`<div class="stat-line"><span>${x}</span><b>—</b></div>`).join('')}</article></div>`}
function teamsContent(){return `<div class="stat-groups">${[{h:'Team strength',xs:['Overall rating','Map-specific Elo','Recent form','Strength of schedule']},{h:'Round analytics',xs:['CT / T performance','Pistol round success','Opening duels','Clutch conversion']},{h:'Player contribution',xs:['Average rating','ADR / KAST','Trade impact','Roster continuity']},{h:'Utility profile',xs:['HE damage','Flash assists','Utility damage / round','Smoke / molotov usage']},{h:'Economy',xs:['Full-buy conversion','Force-buy conversion','Eco conversion','Save frequency']},{h:'Context',xs:['LAN / online split','Rest days','Tournament stage','Roster changes']}].map(g=>`<article class="stat-group"><h4>${g.h}</h4>${g.xs.map(x=>`<div class="stat-line"><span>${x}</span><b>—</b></div>`).join('')}</article>`).join('')}</div>`}
function vetoContent(){return `<div class="detail-top-grid"><article class="detail-card"><h3>Veto prediction</h3><p class="card-sub">Expected bans and picks based on team history</p><div class="big-placeholder">—</div><div class="placeholder-caption">Veto model not connected</div></article><article class="detail-card"><h3>Map probability</h3><p class="card-sub">Probability each map appears in the series</p><div class="empty-chart"></div></article><article class="detail-card"><h3>Official veto</h3><p class="card-sub">Updated when the map veto is published</p><div class="big-placeholder">—</div><div class="placeholder-caption">Awaiting official veto</div></article></div>`}
function h2hContent(){return `<article class="detail-card"><h3>Head to head</h3><p class="card-sub">Historical meetings will be filtered by current roster relevance.</p><div class="team-compare"><div><strong>${currentMatch.a}</strong><div class="big-placeholder">—</div><small>Series wins</small></div><div><strong>${currentMatch.b}</strong><div class="big-placeholder">—</div><small>Series wins</small></div></div><table class="map-table"><thead><tr><th>DATE</th><th>EVENT</th><th>MAP</th><th>RESULT</th></tr></thead><tbody><tr><td colspan="4">Historical meetings will appear after data import.</td></tr></tbody></table></article>`}
function renderDetailTab(tab){const content={overview:overviewContent,maps:mapsContent,teams:teamsContent,veto:vetoContent,h2h:h2hContent};$('#detailContent').innerHTML=(content[tab]||overviewContent)();}
function renderMaps(){const names=['Ancient','Anubis','Dust2','Inferno','Mirage','Nuke','Cache'];$('#mapCatalog').innerHTML=names.map((m,i)=>`<article class="map-card"><strong>${m}</strong><span>Competitive map pool</span><small>${i===6?'Legacy / event dependent':'Map metrics pending import'}</small></article>`).join('')}

document.addEventListener('click',e=>{
  const nav=e.target.closest('[data-view]');if(nav){switchView(nav.dataset.view);return;}
  const goto=e.target.closest('[data-goto]');if(goto){switchView(goto.dataset.goto);return;}
  const open=e.target.closest('[data-open-match]');if(open){openMatch(open.dataset.openMatch);return;}
  const tab=e.target.closest('[data-tab]');if(tab){$$('.detail-tab').forEach(b=>b.classList.toggle('active',b===tab));renderDetailTab(tab.dataset.tab);return;}
  const filter=e.target.closest('[data-filter]');if(filter){currentFilter=filter.dataset.filter;$$('.filter-pill').forEach(b=>b.classList.toggle('active',b===filter));renderMatches();return;}
});
$('#matchSearch').addEventListener('input',renderMatches);
$('#mobileMenu').addEventListener('click',()=>$('#sidebar').classList.toggle('open'));
renderDashboard();renderMatches();renderMaps();
