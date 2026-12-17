/* CS2EDGE front end: renders fixtures, model predictions, ratings and the prediction log. */
(function () {
  'use strict';
  const MODEL = window.CS2EDGE_MODEL || null;
  const FIXTURE_FEED = window.CS2EDGE_DATA || null;
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const esc = v => String(v ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const pct = (v, d = 0) => (v === null || v === undefined || !Number.isFinite(Number(v))) ? '—' : (Number(v) * 100).toFixed(d) + '%';
  const num = (v, d = 0) => (v === null || v === undefined || !Number.isFinite(Number(v))) ? '—' : Number(v).toFixed(d);
  const MAPS = ['Ancient', 'Anubis', 'Dust2', 'Inferno', 'Mirage', 'Nuke', 'Overpass', 'Train'];

  function parseDate(value) { if (!value) return null; const d = new Date(value); return Number.isNaN(d.getTime()) ? null : d; }
  function fmtTime(value) { const d = parseDate(value); return d ? d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '—'; }
  function fmtDay(value) { const d = parseDate(value); return d ? d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' }) : 'Date TBA'; }
  function fmtFull(value) { const d = parseDate(value); return d ? d.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' }) + ' · ' + fmtTime(value) : 'Date to be confirmed'; }
  function ago(value) {
    const d = parseDate(value); if (!d) return 'never';
    const min = Math.round((Date.now() - d.getTime()) / 60000);
    if (min < 1) return 'just now'; if (min < 60) return min + ' min ago';
    const h = Math.round(min / 60); if (h < 48) return h + ' h ago';
    return Math.round(h / 24) + ' days ago';
  }

  // Fixtures: model output when available, otherwise the raw PandaScore feed without predictions.
  const fixtures = (MODEL && Array.isArray(MODEL.fixtures) ? MODEL.fixtures : (FIXTURE_FEED?.matches || []).map(m => ({
    id: m.match_id, source: m.source, starts_at: m.starts_at_utc, status: m.status === 'running' ? 'live' : 'upcoming',
    team_a: m.team_a, team_b: m.team_b, best_of: m.best_of, event: m.event, tier: m.event_tier, prediction: null, h2h: []
  }))).map(f => ({ ...f, team_a: f.team_a || 'TBA', team_b: f.team_b || 'TBA' }))
    // If data is delayed, matches that must have ended long ago would show as LIVE/upcoming. Drop them:
    // LIVE more than 6 h after the start (longer than a BO5), upcoming more than 3 h after the start.
    .filter(f => { const t = parseDate(f.starts_at); if (!t) return true; const h = (Date.now() - t.getTime()) / 36e5; return f.status === 'live' ? h < 6 : h < 3; });
  const DATA_AGE_MIN = MODEL ? (Date.now() - (parseDate(MODEL.generated_at)?.getTime() || Date.now())) / 6e4 : null;
  const DATA_STALE = DATA_AGE_MIN !== null && DATA_AGE_MIN > 90;
  const teams = MODEL?.teams || {};
  const log = MODEL?.prediction_log || [];
  // HLTV detail from the owner's scraper (data/hltv-insights.js), keyed like MODEL.teams.
  const HLTV = window.CS2EDGE_HLTV || null;
  const HT = HLTV?.teams || {};
  const hteam = key => (key && HT[key]) || null;
  const hltvWindow = () => HLTV ? fmtDay(HLTV.first_match) + ' – ' + fmtDay(HLTV.last_match) : '';
  const playerUrl = p => p.player_id ? 'https://www.hltv.org/player/' + p.player_id + '/' + encodeURIComponent(String(p.nick || '').toLowerCase()) : null;
  const rating = v => (v === null || v === undefined) ? '—' : '<span class="' + (v >= 1.1 ? 'rating-hi' : v < 0.95 ? 'rating-lo' : '') + '">' + num(v, 2) + '</span>';
  const rank = h => h && h.world_ranking ? '#' + h.world_ranking : '—';
  // ---------------------------------------------------------------- maps art & market prices
  const ART = window.CS2EDGE_MAP_ART || null;
  const mapArt = (m, cls) => ART ? ART.svg(m, { cls }) : '';
  const mapBadge = m => '<span class="map-badge with-art">' + mapArt(m, 'thumb') + '<span>' + esc(m) + '</span></span>';
  const MM = MODEL?.map_model || null;
  const MARKET = MODEL?.market || null;
  const VALUE_EDGE = MODEL?.parameters?.value_min_edge ?? 0.03;
  const VALUE_MAX_ODDS = MODEL?.parameters?.value_max_odds ?? 4;
  const VALUE_MIN_GAMES = MODEL?.parameters?.value_min_games ?? 20;
  // value picks only at odds up to VALUE_MAX_ODDS and between teams with enough rated matches
  const valueAllowed = (odds, f) => odds != null && odds <= VALUE_MAX_ODDS && !(f && f.games_a != null && f.games_b != null && Math.min(f.games_a, f.games_b) < VALUE_MIN_GAMES);
  const MARKET_LABEL = { match: 'Match winner', map1: 'Map 1 winner', map2: 'Map 2 winner', map3: 'Map 3 winner', 'total2.5': 'Over/under 2.5 maps', 'total3.5': 'Over/under 3.5 maps', 'total4.5': 'Over/under 4.5 maps' };
  const decOdds = price => (price > 0 && price < 1) ? (1 / price).toFixed(2) : '—';
  const signedPct = v => (v === null || v === undefined) ? '—' : (v > 0 ? '+' : '') + (v * 100).toFixed(1) + ' pp';
  const matchMarket = f => { const m = f.market?.markets?.match; return m && m.reliable ? m : null; };
  const ppDelta = d => { const r = Math.round(d); return r === 0 ? '±0' : (r > 0 ? '+' : '') + r; };
  const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
  const usd = v => v == null ? '—' : '$' + Math.round(v).toLocaleString('en-US');
  const pairChip = (label, a, b, cls, title) => '<span class="odds-chip ' + (cls || '') + '"' + (title ? ' title="' + esc(title) + '"' : '') + '><em>' + label + '</em><b>' + a + '</b><i>·</i><b>' + b + '</b></span>';
  function bookChip(f) {
    const bk = f.bookmaker; if (!bk) return '';
    const p = (f.status === 'live' && bk.live) ? bk.live : bk.close || bk.live;
    if (!p) return '';
    return pairChip('BK', num(p.a, 2), num(p.b, 2), 'is-book', 'Bookmaker odds shown on HLTV (' + (p === bk.live ? 'in-play' : 'pre-match') + '), seen ' + fmtDay(p.seen) + ' ' + fmtTime(p.seen));
  }
  function oddsChip(f) {
    const inner = polyChip(f), book = bookChip(f);
    if (!book) return inner;
    return '<span class="odds-stack">' + (inner.includes('odds-none') ? '' : inner) + book + '</span>';
  }
  function polyChip(f) {
    const mk = f.market;
    if (!mk) return '<span class="odds-none">—</span>';
    const m = mk.markets?.match, h = mk.history || {};
    if (mk.in_play) {
      const pre = h.close ? pairChip('PRE', decOdds(h.close.mid_a), decOdds(1 - h.close.mid_a), 'is-pre', 'Last Polymarket price before the start (mid)') : '';
      const live = m && m.reliable ? pairChip('LIVE', decOdds(m.ask_a), decOdds(1 - m.bid_a), 'is-live', 'In-play price to buy now; follows the live score') : '';
      return '<span class="odds-stack">' + (pre || '') + (live || (pre ? '' : '<span class="odds-chip is-thin">no price</span>')) + '</span>';
    }
    if (!m || !m.reliable) return '<span class="odds-chip is-thin" title="Polymarket order book too thin for a fair price">no price</span>';
    const v = m.value, best = v && v[v.pick].edge >= VALUE_EDGE ? v.pick : null;
    const moved = h.open && m.mid_a != null ? m.mid_a - h.open.mid_a : 0;
    return '<span class="odds-stack"><span class="odds-chip" title="Decimal odds to buy each side on Polymarket (1 / price)"><b class="' + (best === 'a' ? 'is-value' : '') + '">' + decOdds(m.ask_a) +
      '</b><i>·</i><b class="' + (best === 'b' ? 'is-value' : '') + '">' + decOdds(1 - m.bid_a) + '</b></span>' +
      (h.open && Math.abs(moved) >= 0.02 ? '<small class="odds-move">open ' + decOdds(h.open.mid_a) + ' · ' + decOdds(1 - h.open.mid_a) + '</small>' : '') + '</span>';
  }
  // ---------------------------------------------------------------- live prices (Polymarket CLOB, on load and every 60 s)
  const CLOB_PRICES = 'https://clob.polymarket.com/prices';
  const LIVE = { at: null, ok: null, error: null, busy: false };
  const MAX_SPREAD = MARKET?.max_spread ?? 0.12, MIN_LIQ = MARKET?.min_liquidity ?? 50;
  const priceAge = () => LIVE.at ? 'live prices, updated ' + LIVE.at.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : (MARKET?.collected_at ? 'prices ' + ago(MARKET.collected_at) + (LIVE.ok === false ? ' (live refresh failed)' : '') : 'no prices yet');
  function valueOf(p, m) {
    if (!m.reliable || m.ask_a == null || m.bid_a == null) return null;
    const out = {};
    [['a', p, m.ask_a], ['b', 1 - p, 1 - m.bid_a]].forEach(([k, q, c]) => { out[k] = { price: c, decimal_odds: c > 0 ? 1 / c : null, edge: q - c, ev: c > 0 ? q / c - 1 : null }; });
    out.pick = out.a.edge >= out.b.edge ? 'a' : 'b';
    return out;
  }
  function computeOpportunities() {
    const now = Date.now(), out = [];
    fixtures.forEach(f => {
      const t = parseDate(f.starts_at);
      if (f.status === 'live' || !f.market || f.market.in_play || !f.prediction || (t && t.getTime() <= now)) return;
      Object.entries(f.market.markets || {}).forEach(([key, m]) => {
        const v = m.value; if (!v || v[v.pick].edge < VALUE_EDGE || !valueAllowed(v[v.pick].decimal_odds, f)) return;
        const sd = v.pick;
        out.push({ fixture_id: f.id, market: key, team: sd === 'a' ? f.team_a : f.team_b, opponent: sd === 'a' ? f.team_b : f.team_a, side: sd,
          model: sd === 'a' ? m.model_a : 1 - m.model_a, ...v[sd], liquidity: m.liquidity, starts_at: f.starts_at, event: f.event, best_of: f.best_of, url: f.market.url, source: 'polymarket' });
      });
    });
    fixtures.forEach(f => {
      const t = parseDate(f.starts_at), bk = f.bookmaker, v = bk?.value;
      if (f.status === 'live' || !f.prediction || !v || !bk.fresh || (t && t.getTime() <= now) || v[v.pick].edge < VALUE_EDGE || !valueAllowed(v[v.pick].odds, f)) return;
      const sd = v.pick;
      out.push({ fixture_id: f.id, market: 'match', source: 'bookmaker', team: sd === 'a' ? f.team_a : f.team_b, opponent: sd === 'a' ? f.team_b : f.team_a, side: sd,
        model: sd === 'a' ? f.prediction.series_a : 1 - f.prediction.series_a, price: v[sd].price, decimal_odds: v[sd].odds, edge: v[sd].edge, ev: v[sd].ev,
        starts_at: f.starts_at, event: f.event, best_of: f.best_of, url: bk.url });
    });
    return out.sort((x, y) => (y.ev || 0) - (x.ev || 0)).slice(0, 40);
  }
  async function refreshPrices() {
    if (LIVE.busy) return;
    const refs = [];
    fixtures.forEach(f => Object.values(f.market?.markets || {}).forEach(m => { if (m.token_a) refs.push(m); }));
    if (!refs.length) return;
    LIVE.busy = true;
    const tokens = [...new Set(refs.map(m => m.token_a))], prices = {};
    try {
      for (let i = 0; i < tokens.length; i += 100) {
        const body = tokens.slice(i, i + 100).flatMap(t => [{ token_id: t, side: 'BUY' }, { token_id: t, side: 'SELL' }]);
        const r = await fetch(CLOB_PRICES, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        Object.assign(prices, await r.json());
      }
    } catch (e) {
      LIVE.ok = false; LIVE.error = String(e && e.message || e); LIVE.busy = false; renderValue(); return;
    }
    refs.forEach(m => {
      const p = prices[m.token_a]; if (!p) return;
      const x = parseFloat(p.BUY), y = parseFloat(p.SELL);
      if (!Number.isFinite(x) || !Number.isFinite(y)) return;
      const bid = Math.min(x, y), ask = Math.max(x, y);
      m.bid_a = bid; m.ask_a = ask; m.spread = ask - bid; m.mid_a = (bid + ask) / 2;
      m.reliable = bid > 0 && ask < 1 && m.spread <= MAX_SPREAD && (m.liquidity ?? 0) >= MIN_LIQ;
    });
    fixtures.forEach(f => {
      const mk = f.market; if (!mk) return;
      Object.values(mk.markets || {}).forEach(m => { if (m.model_a != null) m.value = mk.in_play ? null : valueOf(m.model_a, m); });
      const mm = mk.markets?.match;
      if (mk.in_play && mm?.reliable && mk.history) mk.history.live = { t: new Date().toISOString(), mid_a: mm.mid_a };
    });
    LIVE.ok = true; LIVE.at = new Date(); LIVE.error = null; LIVE.busy = false;
    renderDashboard(); renderValue(); renderMatches(); renderOpportunities();
    const activeTab = $('.detail-tab.active')?.dataset.tab;
    if (current && $('#view-match-detail')?.classList.contains('active') && activeTab === 'overview') renderDetailTab('overview');
  }
  function priceLine(points) {
    const pts = (points || []).filter(p => p[1] != null);
    if (pts.length < 2) return '';
    const t0 = parseDate(pts[0][0]).getTime(), t1 = parseDate(pts[pts.length - 1][0]).getTime(), span = Math.max(1, t1 - t0);
    const vals = pts.map(p => p[1]), lo = Math.max(0.01, Math.min(...vals) - 0.03), hi = Math.min(0.99, Math.max(...vals) + 0.03);
    const y = v => (54 - (v - lo) / Math.max(0.01, hi - lo) * 48).toFixed(1);
    const xy = p => ((parseDate(p[0]).getTime() - t0) / span * 296 + 2).toFixed(1) + ',' + y(p[1]);
    const pre = pts.filter(p => !p[2]), live = pts.filter((p, i) => p[2] || (pts[i + 1] && pts[i + 1][2]));
    const first = pts[0][1], last = pts[pts.length - 1][1];
    return '<div class="price-line-wrap"><div class="price-line-labels"><span>' + esc(fmtDay(pts[0][0]) + ' ' + fmtTime(pts[0][0])) + '<b>' + decOdds(first) + '</b></span><span>' +
      esc(fmtDay(pts[pts.length - 1][0]) + ' ' + fmtTime(pts[pts.length - 1][0])) + '<b>' + decOdds(last) + '</b></span></div>' +
      '<svg class="price-line" viewBox="0 0 300 60" preserveAspectRatio="none" aria-hidden="true">' +
      (pre.length > 1 ? '<polyline class="pre" points="' + pre.map(xy).join(' ') + '"/>' : '') + (live.length > 1 ? '<polyline class="live" points="' + live.map(xy).join(' ') + '"/>' : '') + '</svg></div>';
  }

  let currentFilter = 'all';
  let current = null;

  function probBlock(f, compact) {
    const p = f.prediction?.series_a;
    if (p === undefined || p === null) {
      return '<span class="prob-none">' + (compact ? 'Too few games' : 'Not enough rated matches for both teams') + '</span>';
    }
    const a = Math.round(p * 100), b = 100 - a;
    return '<div class="prob"><div class="prob-labels"><span class="' + (a >= b ? 'is-fav' : '') + '">' + a + '%</span><span class="' + (b > a ? 'is-fav' : '') + '">' + b + '%</span></div>' +
      '<div class="prob-bar"><i style="width:' + a + '%"></i><i style="width:' + b + '%"></i></div></div>';
  }
  function formChips(results, n = 5) {
    if (!results || !results.length) return '<span class="workspace-muted">No results</span>';
    return '<span class="form-chips">' + results.slice(0, n).map(r => '<i class="' + (r[2] === 'W' ? 'w' : 'l') + '" title="' + esc(r[0] + ' vs ' + r[1]) + '">' + r[2] + '</i>').join('') + '</span>';
  }
  function sparkline(values) {
    if (!values || values.length < 2) return '';
    const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
    const pts = values.map((v, i) => (i / (values.length - 1) * 88 + 1).toFixed(1) + ',' + (22 - (v - min) / span * 20).toFixed(1)).join(' ');
    return '<svg class="sparkline" viewBox="0 0 90 24" aria-hidden="true"><polyline points="' + pts + '"/></svg>';
  }
  function metric(label, value, note) {
    return '<article class="workspace-metric"><span>' + esc(label) + '</span><strong>' + esc(value) + '</strong><small>' + esc(note) + '</small></article>';
  }
  function heading(title, text, tag) {
    return '<div class="workspace-section-heading"><div><h2>' + esc(title) + '</h2>' + (text ? '<p>' + esc(text) + '</p>' : '') + '</div>' + (tag ? '<span class="workspace-tag">' + esc(tag) + '</span>' : '') + '</div>';
  }
  function empty(title, text) { return '<div class="workspace-empty"><strong>' + esc(title) + '</strong><p>' + esc(text) + '</p></div>'; }

  // ---------------------------------------------------------------- dashboard
  function fixtureRow(f) {
    const time = f.status === 'live' ? '<span class="state-pill live">LIVE</span>' : esc(fmtTime(f.starts_at)) + '<br><span class="table-event">' + esc(fmtDay(f.starts_at)) + '</span>';
    return '<div class="match-row has-prob has-odds"><div class="match-time">' + time + '</div><div><div class="match-teams"><span class="team-name">' + esc(f.team_a) +
      '</span><span class="versus">vs</span><span class="team-name">' + esc(f.team_b) + '</span></div><div class="event-name">' + esc((f.event || 'Event TBA') + (f.best_of ? ' · BO' + f.best_of : '')) +
      '</div></div><div>' + probBlock(f, true) + '</div><div class="row-odds">' + oddsChip(f) + '</div><button class="row-arrow" data-open-match="' + esc(f.id) + '" aria-label="Open ' + esc(f.team_a + ' vs ' + f.team_b) + '">→</button></div>';
  }
  function renderDashboard() {
    const predicted = fixtures.filter(f => f.prediction);
    const list = fixtures.filter(f => f.prediction).slice(0, 6);
    $('#dashboardMatches').innerHTML = (list.length ? list : fixtures.slice(0, 6)).map(fixtureRow).join('') ||
      '<div class="empty-list-note">No upcoming matches were returned by the data sources.</div>';
    $('#matchesScheduledCount').textContent = String(fixtures.length);
    $('#dashboardAnalyzedCount').textContent = String(predicted.length);
    const bt = MODEL?.backtest;
    $('#dashboardEdgeCount').textContent = bt && bt.matches ? pct(bt.accuracy, 1) : '—';
    $('#dashboardEdgeNote').textContent = bt && bt.matches ? 'Out-of-sample · ' + bt.matches + ' matches' : 'Waiting for enough results';
    $('#dashboardCoverageCount').textContent = String(MODEL?.inputs?.combined_matches ?? 0);
    $('#dashboardCoverageNote').textContent = MODEL?.inputs?.last_match ? 'Latest result ' + fmtDay(MODEL.inputs.last_match) : 'No results collected yet';
    $('#matchesPanelSubtitle').textContent = list.length ? 'Next fixtures with model output' : 'Fixtures (no team has enough rated matches yet)';
    $('#dashboardDate') && ($('#dashboardDate').textContent = 'MATCH SCANNER · ' + new Date().toLocaleDateString(undefined, { day: '2-digit', month: 'long', year: 'numeric' }).toUpperCase());
    const status = $('.data-status');
    if (status) {
      status.classList.toggle('is-connected', Boolean(MODEL) && !DATA_STALE);
      status.classList.toggle('is-stale', DATA_STALE);
      status.innerHTML = '<i></i> ' + esc(MODEL ? (DATA_STALE ? 'Data delayed · model updated ' : 'Model updated ') + ago(MODEL.generated_at) : (FIXTURE_FEED ? 'Fixtures only · model not built yet' : 'No data loaded'));
      status.title = DATA_STALE ? 'The 30-minute refresh has not run recently. Matches that should already be over are hidden.' : '';
    }

    const sources = new Set(fixtures.flatMap(f => f.sources || [f.source]).filter(Boolean));
    $('#matchesDataNote').textContent = sources.size ? [...sources].join(' + ') + ' fixtures' : 'No fixture source';
  }

  const fairOdds = p => (p > 0 && p < 1) ? (1 / p).toFixed(2) : '—';
  const valuePct = ev => ev == null ? '—' : (ev > 0 ? '+' : '') + Math.round(ev * 100) + '%';
  function oppTable(list) {
    const rows = list.map(o => '<tr><td><strong>' + esc(fmtTime(o.starts_at)) + '</strong><small>' + esc(fmtDay(o.starts_at)) + '</small></td><td><span class="table-match" data-open-match="' +
      esc(o.fixture_id) + '"><strong>' + esc(o.team) + '</strong> <span class="versus">vs</span> ' + esc(o.opponent) + '</span><small>' + esc((o.event || '') + (o.best_of ? ' · BO' + o.best_of : '')) +
      '</small></td><td>' + esc(MARKET_LABEL[o.market] || o.market) + '</td><td class="odds-cell"><strong>' + num(o.decimal_odds, 2) + '</strong><small>' + (o.source === 'bookmaker' ? 'bookmaker (HLTV)' : 'Polymarket') +
      '</small></td><td class="odds-cell"><strong>' + fairOdds(o.model) + '</strong><small>model ' + pct(o.model) + '</small></td><td class="edge-pos"><strong>' + valuePct(o.ev) + '</strong>' +
      (o.edge > 0.15 ? '<small class="gap-warn">big gap · check lineups and news</small>' : '') + '</td><td>' +
      (o.url ? '<a class="table-link" href="' + esc(o.url) + '" target="_blank" rel="noopener">' + (o.source === 'bookmaker' ? 'HLTV' : 'Polymarket') + ' ↗</a>' : '') + '</td></tr>').join('');
    return '<div class="table-scroll sticky-head"><table class="workspace-table value-table"><thead><tr><th>START</th><th>PICK</th><th>MARKET</th><th>ODDS</th><th>MODEL ODDS</th><th>VALUE</th><th></th></tr></thead><tbody>' + rows + '</tbody></table></div>';
  }
  const VALUE_NOTE = '<p class="value-note"><b>How to read it:</b> model odds = 1 ÷ model chance (the odds at which a bet would break even if the model is right). Value = model chance × odds − 1: +20% means 1.20 back per 1 staked on average, <i>if</i> the model is right. ' +
    'Listed when the model gives the pick at least ' + (VALUE_EDGE * 100) + ' percentage points more than the odds imply, the odds are ' + num(VALUE_MAX_ODDS, 2) + ' or lower and both teams have ' + VALUE_MIN_GAMES + '+ rated matches (long odds and thinly rated teams make the value too uncertain). The model has not yet been shown to beat the market (see Analytics), and a big gap often means news it cannot see, such as a stand-in. Not betting advice.</p>';
  function renderValue() {
    const root = $('#valuePanel'); if (!root) return;
    const opps = computeOpportunities();
    const intro = '<div class="panel-heading"><div><h3>Best opportunities</h3><p>Upcoming matches where the odds are higher than the model\'s fair odds · ' + esc(priceAge()) +
      '</p></div>' + (opps.length > 6 ? '<a class="text-button" href="#/opportunities">View all ' + opps.length + ' →</a>' : '<span class="soft-tag">MODEL VS MARKET</span>') + '</div>';
    if (!MARKET && !opps.length) { root.innerHTML = intro + '<div class="empty-list-note">No odds have been collected yet.</div>'; return; }
    root.innerHTML = intro + (opps.length ? oppTable(opps.slice(0, 6)) : '<div class="empty-list-note">No upcoming match has odds above the model\'s fair odds right now.</div>') + VALUE_NOTE;
    renderOpportunities();
  }
  function renderOpportunities() {
    const root = $('#opportunitiesWorkspace'); if (!root) return;
    const src = $('#oppSource')?.value || '', mkt = $('#oppMarket')?.value || '', min = parseFloat($('#oppMin')?.value || '0'), noBig = $('#oppNoBig')?.checked;
    const list = computeOpportunities().filter(o => (!src || o.source === src) && (!mkt || (mkt === 'match' ? o.market === 'match' : o.market !== 'match')) &&
      (o.ev || 0) >= min && !(noBig && o.edge > 0.15));
    root.innerHTML = '<p class="card-sub" style="margin:0 0 10px">' + list.length + ' markets · ' + esc(priceAge()) + '</p>' +
      (list.length ? oppTable(list) : '<div class="empty-list-note">Nothing matches these filters right now.</div>') + VALUE_NOTE;
  }

  function renderFlow() {
    const root = $('#flowPanel'); if (!root) return;
    const F = MODEL?.flow;
    if (!F) { root.style.display = 'none'; return; }
    const recent = (F.imbalances || []).filter(i => { const t = parseDate(i.starts_at); return !t || (Date.now() - t.getTime()) / 36e5 < 6; });
    const pre = recent.filter(i => !i.in_play), live = recent.filter(i => i.in_play);
    const list = pre.slice(0, 4).concat(live.slice(0, Math.max(0, 4 - pre.length)));
    const card = i => {
      const other = i.team === i.team_a ? i.team_b : i.team_a;
      const open = i.fixture_id ? ' data-open-match="' + esc(i.fixture_id) + '"' : '';
      return '<div class="flow-card' + (i.single_wallet ? ' is-weak' : '') + (i.in_play ? ' is-live' : '') + '"' + open + '>' + (i.in_play ? '<span class="flow-live">LIVE · in-play buying follows the score</span>' : '<span class="flow-pre">PRE-MATCH</span>') + '<div class="flow-card-top"><strong>' + esc(i.team) + ' <span class="versus">vs</span> ' + esc(other) + '</strong><span class="flow-share">' + pct(i.share) + '</span></div>' +
        '<small>' + esc(MARKET_LABEL[i.market] || i.market) + ' · ' + esc(fmtDay(i.starts_at) + ' ' + fmtTime(i.starts_at)) + '</small><div class="prob-bar"><i style="width:' + (i.share * 100).toFixed(0) + '%"></i><i style="width:' + (100 - i.share * 100).toFixed(0) + '%"></i></div>' +
        '<p>' + esc(i.team) + ': ' + usd(i.usd) + ' in ' + plural(i.buys, 'buy') + ' from ' + plural(i.wallets, 'wallet') + (i.delta_pp != null ? ' · ' + ppDelta(i.delta_pp) + ' pp vs earlier' : ' · no earlier buys to compare') + '</p>' +
        (i.single_wallet ? '<p class="flow-warn">Mostly one wallet</p>' : '') + (i.fixture_id ? '' : (i.url ? '<a class="table-link" href="' + esc(i.url) + '" target="_blank" rel="noopener">Polymarket ↗</a>' : '')) + '</div>';
    };
    const anomalies = MODEL?.anomalies || [];
    root.innerHTML = (anomalies.length ? '<a class="anomaly-strip" href="#/activity">⚑ ' + anomalies.length + (anomalies.length === 1 ? ' match' : ' matches') + ' with unusual odds movement · see Market activity →</a>' : '') +
      '<div class="panel-heading"><div><h3>Biggest buying imbalances · last ' + (F.window_minutes || 60) + ' min</h3><p>Share of the observed Polymarket buys ($' + (F.min_trade_usd || 100) + '+) that went to one team, compared with the ' +
      (F.baseline_hours || 6) + ' h before · ' + esc(ago(F.collected_at)) + '</p></div><span class="soft-tag">BUY FLOW</span></div>' +
      (list.length ? '<div class="flow-grid">' + list.map(card).join('') + '</div>' : '<div class="empty-list-note">No market has a one-sided hour right now (75%+ of $500+ in buys).</div>') +
      '<p class="value-note">Observed buys only, not net positions or full volume. A one-sided hour can come from one large wallet, hedging or public news; it is not proof of a fixed match or inside information.</p>';
  }

  function anomalyCard(a) {
    return '<div class="anomaly-card is-' + a.level + '" data-open-match="' + esc(a.fixture_id) + '"><div class="flow-card-top"><strong>' + esc(a.team_a) + ' <span class="versus">vs</span> ' + esc(a.team_b) +
      '</strong><span class="anomaly-score">' + (a.level === 'high' ? 'strong' : 'watch') + ' · ' + a.score + '</span></div><small>' + esc((a.event || '') + ' · ' + (a.status === 'live' ? 'live' : fmtDay(a.starts_at) + ' ' + fmtTime(a.starts_at)) +
      (a.lower_tier ? ' · lower-tier event' : '')) + '</small><p>Money moved towards <b>' + esc(a.team) + '</b>:</p><ul>' + a.reasons.map(r => '<li>' + esc(r) + '</li>').join('') + '</ul></div>';
  }
  function renderActivity() {
    const root = $('#activityWorkspace'); if (!root) return;
    const A = MODEL?.anomalies || [], F = MODEL?.flow;
    const imb = (F?.imbalances || []).filter(i => { const t = parseDate(i.starts_at); return !t || (Date.now() - t.getTime()) / 36e5 < 6; });
    const flowCard = i => {
      const other = i.team === i.team_a ? i.team_b : i.team_a;
      return '<div class="flow-card' + (i.single_wallet ? ' is-weak' : '') + (i.in_play ? ' is-live' : '') + '"' + (i.fixture_id ? ' data-open-match="' + esc(i.fixture_id) + '"' : '') + '>' +
        (i.in_play ? '<span class="flow-live">LIVE · follows the score</span>' : '<span class="flow-pre">PRE-MATCH</span>') + '<div class="flow-card-top"><strong>' + esc(i.team) + ' <span class="versus">vs</span> ' + esc(other) +
        '</strong><span class="flow-share">' + pct(i.share) + '</span></div><small>' + esc((MARKET_LABEL[i.market] || i.market) + ' · ' + fmtDay(i.starts_at) + ' ' + fmtTime(i.starts_at)) + '</small><p>' + usd(i.usd) + ' in ' +
        plural(i.buys, 'buy') + ' from ' + plural(i.wallets, 'wallet') + (i.delta_pp != null ? ' · ' + ppDelta(i.delta_pp) + ' pp vs earlier' : '') + '</p>' +
        (i.single_wallet ? '<p class="flow-warn">Mostly one wallet</p>' : '') + '</div>';
    };
    root.innerHTML = '<section class="panel workspace-panel">' + heading('Unusual odds movements', 'Matches where at least two independent signals point at the same team before the start: a large or sudden move of the Polymarket odds, the bookmaker odds moving the same way, or one-sided buying.', 'WATCH') +
      (A.length ? '<div class="flow-grid">' + A.map(anomalyCard).join('') + '</div>' : empty('Nothing unusual right now', 'Odds history builds up from each 30-minute refresh, so moves since opening become visible a few hours after a market opens.')) +
      '<p class="value-note">A flag describes the market, not the reason. Odds move for many ordinary reasons: a stand-in or roster news, illness, visa problems, a team announcing a lineup, or a few large bettors. Inside information or a fixed match are possible explanations too, especially at lower tiers, but a flag is never proof. Check the news before drawing conclusions.</p></section>' +
      '<section class="panel workspace-panel">' + heading('One-sided buying · last ' + (F?.window_minutes || 60) + ' min', 'Share of the observed Polymarket buys ($' + (F?.min_trade_usd || 100) + '+) that went to one team, compared with the ' + (F?.baseline_hours || 6) + ' h before.', 'BUY FLOW') +
      (imb.length ? '<div class="flow-grid">' + imb.map(flowCard).join('') + '</div>' : empty('No one-sided hour', 'No market had 75%+ of $500+ in buys go to one team in the last hour.')) + '</section>';
  }

  // ---------------------------------------------------------------- matches
  const FILTERS = { status: 'all', flags: new Set(), tier: '', day: '', sort: 'time' };
  const bestValue = f => {
    const vals = [];
    Object.values(f.market?.markets || {}).forEach(m => { if (m.value) vals.push(m.value[m.value.pick].ev); });
    const v = f.bookmaker?.value; if (v && f.bookmaker.fresh) vals.push(v[v.pick].ev);
    return vals.length ? Math.max(...vals) : null;
  };
  const dayKey = d => d ? d.toDateString() : '';
  function matchFilter(f) {
    const t = parseDate(f.starts_at), now = new Date();
    if (FILTERS.status === 'live' && f.status !== 'live') return false;
    if (FILTERS.status === 'upcoming' && f.status === 'live') return false;
    if (FILTERS.flags.has('prediction') && !f.prediction) return false;
    if (FILTERS.flags.has('odds') && !(f.market || f.bookmaker)) return false;
    if (FILTERS.flags.has('value') && !((bestValue(f) || 0) > 0 && computeOpportunities().some(o => o.fixture_id === f.id))) return false;
    if (FILTERS.flags.has('unusual') && !f.anomaly) return false;
    if (FILTERS.tier && String(f.tier || '').toLowerCase() !== FILTERS.tier) return false;
    if (FILTERS.day === 'today' && dayKey(t) !== dayKey(now)) return false;
    if (FILTERS.day === 'tomorrow' && dayKey(t) !== dayKey(new Date(now.getTime() + 864e5))) return false;
    return true;
  }
  const anomalyBadge = f => f.anomaly ? '<span class="anomaly-badge is-' + f.anomaly.level + '" title="' + esc(f.anomaly.reasons.join('; ')) + '">⚑ unusual market</span>' : '';
  function renderMatches() {
    const term = ($('#matchSearch')?.value || '').trim().toLowerCase();
    let filtered = fixtures.filter(f => matchFilter(f) && (f.team_a + ' ' + f.team_b + ' ' + (f.event || '')).toLowerCase().includes(term));
    if (FILTERS.sort === 'value') filtered = filtered.slice().sort((x, y) => (bestValue(y) ?? -9) - (bestValue(x) ?? -9));
    if (FILTERS.sort === 'fav') filtered = filtered.slice().sort((x, y) => Math.abs((y.prediction?.series_a ?? 0.5) - 0.5) - Math.abs((x.prediction?.series_a ?? 0.5) - 0.5));
    $('#matchesTable').innerHTML = filtered.map(f => '<tr><td>' + (f.status === 'live' ? '<span class="state-pill live">LIVE</span>' : '<strong>' + esc(fmtTime(f.starts_at)) + '</strong>') +
      '<br><span class="table-event">' + esc(fmtDay(f.starts_at)) + '</span></td><td><span class="table-match" data-open-match="' + esc(f.id) + '"><span class="team-pair">' + esc(f.team_a) +
      ' <span class="versus">vs</span> ' + esc(f.team_b) + '</span></span>' + anomalyBadge(f) + '</td><td><span class="table-event">' + esc(f.event || 'Event TBA') + (f.tier ? ' · tier ' + esc(String(f.tier).toUpperCase()) : '') +
      '</span></td><td><span class="table-tag">' + esc(f.best_of ? 'BO' + f.best_of : 'TBA') + '</span></td><td>' + probBlock(f, true) + '</td><td>' + oddsChip(f) + '</td><td><button class="view-match" data-open-match="' + esc(f.id) + '">View →</button></td></tr>').join('') ||
      '<tr><td colspan="7" class="data-pending">No matches match your filters.</td></tr>';
    const counts = { all: fixtures.length, upcoming: fixtures.filter(f => f.status !== 'live').length, live: fixtures.filter(f => f.status === 'live').length };
    $$('#matchFilters [data-filter]').forEach(b => { const sp = b.querySelector('span'); if (sp) sp.textContent = String(counts[b.dataset.filter] ?? ''); });
    const inputs = MODEL?.inputs;
    $('#matchesSourceNote').textContent = MODEL
      ? 'Fixtures from PandaScore and HLTV, merged by team name and start time. Model built ' + ago(MODEL.generated_at) + ' from ' + (inputs?.combined_matches || 0) +
        ' finished matches. Probabilities are experimental and only shown when both teams have at least ' + (MODEL.parameters?.min_games || 8) + ' rated matches.'
      : 'Fixtures only. The prediction model has not been built yet.';
  }

  // ---------------------------------------------------------------- match detail
  function openMatch(id, tab = 'overview') {
    current = fixtures.find(f => String(f.id) === String(id)) || null;
    if (!current) { switchView('matches'); toast('This match is no longer in the schedule.'); return; }
    $('#detailEvent').textContent = (current.event || 'Event TBA').toUpperCase();
    $('#detailTeamA').textContent = current.team_a; $('#detailTeamB').textContent = current.team_b;
    $('#detailDate').textContent = current.status === 'live' ? 'Live now' : fmtFull(current.starts_at);
    $('#detailFormat').textContent = current.best_of ? 'BO' + current.best_of : 'Format TBA';
    $('#detailTier').textContent = current.tier ? 'Tier ' + String(current.tier).toUpperCase() : (current.sources || [current.source]).join(' + ');
    const logged = log.find(e => String(e.id) === String(current.id));
    $('#detailStatus').innerHTML = '<span class="status-dot"></span> ' + esc(current.status === 'live' ? 'Live · prediction locked'
      : current.prediction ? (logged ? 'Prediction logged ' + ago(logged.predicted_at) : 'Prediction available') : 'Not enough data for a prediction');
    const valid = $$('.detail-tab').some(b => b.dataset.tab === tab) ? tab : 'overview';
    $$('.detail-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === valid));
    renderDetailTab(valid);
    switchView('match-detail');
  }
  function teamOf(key) { return key ? teams[key] : null; }
  function overview() {
    const f = current, p = f.prediction, ta = teamOf(f.team_a_key), tb = teamOf(f.team_b_key);
    const side = (name, prob, rating, games, team, key) => '<div><strong>' + esc(name) + '</strong><div class="big-prob' + (prob !== null && prob < 0.5 ? ' is-under' : '') + '">' + (prob === null ? '—' : pct(prob)) +
      '</div><small>Series win probability</small><small>Rating ' + num(rating) + ' · ' + (games || 0) + ' rated matches</small><small>' + formChips(team?.recent) + '</small>' +
      (hteam(key) ? '<small>HLTV world ' + rank(hteam(key)) + ' · lineup rating ' + num(hteam(key).roster_avg_rating, 2) + ' (last 10)</small>' : '') + '</div>';
    const outcomes = mapMarkets(f);
    const links = [f.hltv_url ? '<a class="workspace-link" href="' + esc(f.hltv_url) + '" target="_blank" rel="noopener">Match page on HLTV ↗</a>' : ''].join('');
    return '<div class="detail-top-grid"><article class="detail-card" style="grid-column:1/-1"><h3>Match outlook</h3><p class="card-sub">' +
      (p ? 'Experimental rating model fitted on all results at once, anchored by event tier. Probabilities reflect results only, not rosters, maps or vetoes.' : 'At least one team has fewer than ' + (MODEL?.parameters?.min_games || 8) + ' rated matches, so no probability is shown.') +
      '</p><div class="team-compare">' + side(f.team_a, p ? p.series_a : null, f.rating_a, f.games_a, ta, f.team_a_key) + side(f.team_b, p ? 1 - p.series_a : null, f.rating_b, f.games_b, tb, f.team_b_key) +
      '</div>' + (p ? '<div style="margin-top:14px">' + probBlock(f) + '</div>' : '') + links + '</article></div>' +
      (f.anomaly ? '<article class="detail-card"><h3>Unusual market activity</h3>' + anomalyCard({ ...f.anomaly, fixture_id: f.id, team_a: f.team_a, team_b: f.team_b, starts_at: f.starts_at, status: f.status, event: f.event }) +
        '<p class="value-note">A flag describes the market, not the reason; see Market activity for what it can and cannot mean.</p></article>' : '') + marketCard() + outcomes + hltvSnapshot();
  }
  // fair odds for map markets, from the model's single-map chance and the series score distribution
  function mapMarkets(f) {
    const p = f.prediction; if (!p) return '';
    const A = f.team_a, B = f.team_b, bo = f.best_of, pm = p.map_a, sc = p.outcomes || {};
    const P = k => sc[k] || 0;
    const mk = f.market?.markets || {};
    const pmOdds = (m, side) => { if (!m || !m.reliable || f.market?.in_play) return ''; const price = side === 'a' ? m.ask_a : 1 - m.bid_a, v = m.value?.[side];
      return '<small>Polymarket ' + decOdds(price) + (v ? ' · <span class="' + (v.edge >= VALUE_EDGE ? 'edge-pos' : v.edge < 0 ? 'edge-neg' : '') + '">value ' + valuePct(v.ev) + '</span>' : '') + '</small>'; };
    const cell = (prob, extra) => '<td class="odds-cell"><strong>' + fairOdds(prob) + '</strong><small>' + pct(prob) + '</small>' + (extra || '') + '</td>';
    const row = (label, note, pa, pb, xa, xb) => '<tr><td>' + label + (note ? '<small>' + note + '</small>' : '') + '</td>' + cell(pa, xa) + cell(pb, xb) + '</tr>';
    let rows = '';
    if (bo === 1) {
      rows = row('Map winner', 'BO1: the map is the match', pm, 1 - pm);
    } else if (bo === 3 || bo === 5) {
      const mapNo = ['map1', 'map2', 'map3', 'map4', 'map5'].filter(k => mk[k]);
      rows += row('Any single map', 'map 1, map 2' + (bo === 3 ? ', map 3 if 1–1' : '…'), pm, 1 - pm);
      mapNo.forEach(k => { rows += row(MARKET_LABEL[k] || k, f.market?.in_play ? 'Polymarket · match is live' : mk[k].reliable ? 'Polymarket market' : 'Polymarket book too thin to compare', pm, 1 - pm, pmOdds(mk[k], 'a'), pmOdds(mk[k], 'b')); });
      if (bo === 3) {
        rows += row('Handicap −1.5 maps', 'wins 2–0', P('2-0'), P('0-2'));
        rows += row('Handicap +1.5 maps', 'wins at least one map', 1 - P('0-2'), 1 - P('2-0'));
      } else {
        rows += row('Handicap −1.5 maps', 'wins 3–0 or 3–1', P('3-0') + P('3-1'), P('0-3') + P('1-3'));
        rows += row('Handicap +1.5 maps', 'loses by at most one map', 1 - P('0-3') - P('1-3'), 1 - P('3-0') - P('3-1'));
        rows += row('Handicap −2.5 maps', 'wins 3–0', P('3-0'), P('0-3'));
        rows += row('Handicap +2.5 maps', 'wins at least one map', 1 - P('0-3'), 1 - P('3-0'));
      }
    }
    const lines = bo === 3 ? [2.5] : bo === 5 ? [3.5, 4.5] : [];
    const totals = lines.map(l => {
      const over = Object.entries(sc).reduce((t, [k, v]) => { const [x, y] = k.split('-').map(Number); return t + (x + y > l ? v : 0); }, 0);
      const m = mk['total' + l];
      return '<tr><td>Over / under ' + l + ' maps<small>' + (bo === 3 ? 'over = goes to map 3' : 'number of maps played') + '</small></td>' + cell(over, pmOdds(m, 'a')) + cell(1 - over, pmOdds(m, 'b')) + '</tr>';
    }).join('');
    const scores = Object.entries(sc).map(([k, v]) => '<div><b>' + fairOdds(v) + '</b><span>' + esc(k) + ' · ' + pct(v) + '</span></div>').join('');
    const dc = MODEL?.backtest?.tuning?.deciders;
    const calib = dc && dc.matches ? ' Check on ' + dc.matches + ' past BO3s: the model expected a third map in ' + pct(dc.predicted_rate) + ', it happened in ' + pct(dc.actual_rate) +
      (dc.predicted_rate - dc.actual_rate > 0.015 ? ', so the "over" side is slightly too generous.' : '.') : '';
    return '<article class="detail-card"><h3>Map markets</h3><p class="card-sub">Fair odds (1 ÷ chance) for the usual map bets. ' + esc(A) + ' wins a single map with ' + pct(pm) +
      '; the model gives every map the same chance, because map-by-map differences did not predict better on past matches.' + calib + '</p>' +
      (rows ? '<div class="table-scroll"><table class="map-table compare-table"><thead><tr><th>MARKET</th><th>' + esc(A) + '</th><th>' + esc(B) + '</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '') +
      (totals ? '<div class="table-scroll"><table class="map-table compare-table"><thead><tr><th>MAPS PLAYED</th><th>OVER</th><th>UNDER</th></tr></thead><tbody>' + totals + '</tbody></table></div>' : '') +
      (scores ? '<h4 class="card-subhead">Exact score</h4><div class="outcome-grid">' + scores + '</div>' : '') + '</article>';
  }
  function marketCard() {
    const mk = current.market;
    if (!mk) return (MARKET ? '<article class="detail-card"><h3>Market prices</h3>' + empty('No Polymarket market for this match', 'Polymarket lists mainly bigger CS2 matches; prices appear here when one is found with the same teams and start time.') + '</article>' : '') + bookmakerCard();
    const A = current.team_a, B = current.team_b, h = mk.history || {}, p = current.prediction;
    const hrow = (label, point, note) => point ? '<tr><td>' + label + '<small>' + esc(fmtDay(point.t) + ' ' + fmtTime(point.t)) + '</small></td><td class="odds-cell"><strong>' + decOdds(point.mid_a) +
      '</strong></td><td class="odds-cell"><strong>' + decOdds(1 - point.mid_a) + '</strong></td><td>' + (note || '') + '</td></tr>' : '';
    const closeNote = p && h.close ? (mk.in_play ? 'model odds ' + fairOdds(p.series_a) + ' · ' + fairOdds(1 - p.series_a) : 'latest before the match') : '';
    const history = (h.open || h.close || h.live) ? '<h4 class="card-subhead">Price history · match winner</h4><div class="table-scroll"><table class="map-table compare-table"><thead><tr><th></th><th>' + esc(A) + '</th><th>' + esc(B) +
      '</th><th></th></tr></thead><tbody>' + hrow('Opening', h.open, 'first price seen') + hrow(mk.in_play ? 'Pre-match (close)' : 'Now', h.close, closeNote) +
      (mk.in_play ? hrow('Live', h.live, 'in-play, follows the score') : '') + '</tbody></table></div>' + priceLine(h.points) +
      '<p class="card-sub" style="margin:6px 0 0">Odds of ' + esc(A) + ' over time: line going up = odds getting shorter (the market rates them higher). Blue before the match, orange during it.</p>' : '';
    const order = ['match', 'map1', 'map2', 'map3'].filter(k => mk.markets?.[k]);
    const side = (m, s_) => {
      const price = s_ === 'a' ? m.ask_a : 1 - m.bid_a, v = m.value?.[s_];
      return '<td class="odds-cell"><strong>' + decOdds(price) + '</strong>' + (v ? '<small class="' + (v.edge >= VALUE_EDGE ? 'edge-pos' : v.edge < 0 ? 'edge-neg' : '') + '">value ' + valuePct(v.ev) + '</small>' : '') + '</td>';
    };
    const rows = order.map(k => {
      const m = mk.markets[k];
      if (!m.reliable) return '<tr><td>' + esc(MARKET_LABEL[k] || k) + '</td><td colspan="3"><span class="workspace-muted">' + (m.spread == null ? 'No open orders (map decided or market paused)' :
        'Order book too thin (spread ' + pct(m.spread) + ', liquidity ' + usd(m.liquidity) + '), no fair price') + '</span></td></tr>';
      return '<tr><td>' + esc(MARKET_LABEL[k] || k) + (k === 'map3' ? '<small>only if 1–1</small>' : '') + '</td>' + side(m, 'a') + side(m, 'b') + '<td class="odds-cell">' +
        (m.model_a != null ? '<strong>' + fairOdds(m.model_a) + ' · ' + fairOdds(1 - m.model_a) + '</strong><small>' + pct(m.model_a) + ' · ' + pct(1 - m.model_a) + '</small>' : '—') + '</td></tr>';
    }).join('');
    return '<article class="detail-card"><h3>' + (mk.in_play ? 'Market prices · live now' : 'Market prices · Polymarket') + '</h3><p class="card-sub">' +
      (mk.in_play ? 'The match has started: these are in-play prices that follow the score, so no edge is calculated from them. The model is compared with the last price before the start (below).'
        : 'Odds to back each side now. Model odds = 1 ÷ model chance; value = model chance × odds − 1. Map markets use the model\'s chance for an average map, because the map order is known only after the veto.') +
      ' ' + esc(priceAge().replace(/^./, c => c.toUpperCase())) + '; fees not included.</p><div class="table-scroll"><table class="map-table compare-table"><thead><tr><th>MARKET</th><th>' + esc(A) + '</th><th>' + esc(B) +
      '</th><th>MODEL ODDS</th></tr></thead><tbody>' + rows + '</tbody></table></div>' + history +
      (mk.url ? '<a class="workspace-link" href="' + esc(mk.url) + '" target="_blank" rel="noopener">Open on Polymarket ↗</a>' : '') + '</article>' + bookmakerCard() + flowCard();
  }
  function bookmakerCard() {
    const bk = current.bookmaker; if (!bk) return '';
    const A = current.team_a, B = current.team_b, p = current.prediction;
    const row = (label, x, note) => x ? '<tr><td>' + label + '<small>' + esc(x.seen ? fmtDay(x.seen) + ' ' + fmtTime(x.seen) : '') + '</small></td><td class="odds-cell"><strong>' + num(x.a, 2) +
      '</strong></td><td class="odds-cell"><strong>' + num(x.b, 2) + '</strong></td><td>' + (note || '') + '</td></tr>' : '';
    const v = bk.value;
    const ev = v ? ['a', 'b'].map(k => '<span class="' + (v[k].edge >= VALUE_EDGE ? 'edge-pos' : '') + '">' + esc(k === 'a' ? A : B) + ' value ' + valuePct(v[k].ev) + '</span>').join(' · ') : '';
    return '<article class="detail-card"><h3>Bookmaker odds · HLTV</h3><p class="card-sub">Odds of the bookmaker that HLTV features on its match list, saved by the scraper when it runs on your PC' +
      (bk.fresh ? '' : ' (the last odds before the match are over 12 h old, so they are not used for opportunities)') + '. Bookmaker margin ' + pct((bk.close || bk.live || bk.open || {}).margin, 1) + '.</p>' +
      '<div class="table-scroll"><table class="map-table compare-table"><thead><tr><th></th><th>' + esc(A) + '</th><th>' + esc(B) + '</th><th></th></tr></thead><tbody>' +
      row('Opening', bk.open, 'first odds seen') + row(current.status === 'live' ? 'Before the match' : 'Latest', bk.close, ev) + row('Live', bk.live, 'during the match') +
      (p ? '<tr><td>Model<small>fair odds</small></td><td class="odds-cell"><strong>' + fairOdds(p.series_a) + '</strong></td><td class="odds-cell"><strong>' + fairOdds(1 - p.series_a) + '</strong></td><td></td></tr>' : '') +
      '</tbody></table></div>' +
      (bk.url ? '<a class="workspace-link" href="' + esc(bk.url) + '" target="_blank" rel="noopener">Match page on HLTV ↗</a>' : '') + '</article>';
  }
  function flowCard() {
    const fl = current.market?.flow, F = MODEL?.flow;
    if (!fl || !fl.match) return '';
    const A = current.team_a, B = current.team_b;
    const block = (key, label) => {
      const m = fl[key]; if (!m) return '';
      const row = (s_, name) => '<tr><td><strong>' + esc(name) + '</strong></td><td><strong>' + usd(s_.recent_usd) + '</strong><small>' + (s_.recent_share != null ? pct(s_.recent_share) + ' of the hour' : 'no buys') +
        '</small></td><td>' + (s_.prior_share != null ? pct(s_.prior_share) : '—') + '</td><td><strong>' + usd(s_.usd) + '</strong><small>' + pct(s_.share) + ' · ' + plural(s_.buys, 'buy') + '</small></td><td>' + s_.wallets +
        '<small>largest ' + (s_.top_wallet_share != null ? pct(s_.top_wallet_share) : '—') + '</small></td><td>' + num(s_.avg_odds, 2) + '</td></tr>';
      const imb = m.imbalance;
      const flag = imb ? '<p class="flow-flag' + (imb.single_wallet ? ' is-weak' : '') + '">' + esc((imb.side === 'a' ? A : B)) + ' took ' + pct(imb.share) + ' of the last hour\'s buys (' + usd(imb.usd) + ', ' + plural(imb.wallets, 'wallet') +
        (imb.delta_pp != null ? ', ' + ppDelta(imb.delta_pp) + ' pp vs earlier' : '') + ').' + (imb.single_wallet ? ' Mostly one wallet, so it says little about the wider market.' : '') + '</p>' : '';
      return '<h4 class="card-subhead">' + esc(label) + ' · ' + usd(m.total_usd) + ' bought in ' + (F?.baseline_hours || 6) + ' h' + (m.rate_vs_prior != null ? ' · last hour ' + num(m.rate_vs_prior, 1) + '× the usual pace' : '') + '</h4>' + flag +
        '<div class="table-scroll"><table class="map-table compare-table"><thead><tr><th>TEAM</th><th>LAST ' + (F?.window_minutes || 60) + ' MIN</th><th>SHARE BEFORE</th><th>' + (F?.baseline_hours || 6) + ' H TOTAL</th><th>WALLETS</th><th>AVG ODDS</th></tr></thead><tbody>' +
        row(m.a, A) + row(m.b, B) + '</tbody></table></div>';
    };
    return '<article class="detail-card"><h3>Buying flow · Polymarket</h3><p class="card-sub">Buys of $' + (F?.min_trade_usd || 100) + '+ seen in public Polymarket trades' + (F?.collected_at ? ', ' + esc(ago(F.collected_at)) : '') +
      '. This is not the full volume or net positions, and an imbalance is not evidence of a fixed match or inside information: one big wallet, hedging or public news can explain it.</p>' +
      block('match', 'Match winner') + block('map1', 'Map 1 winner') + block('map2', 'Map 2 winner') + block('map3', 'Map 3 winner') + '</article>';
  }
  function hltvSnapshot() {
    const a = hteam(current.team_a_key), b = hteam(current.team_b_key);
    if (!a && !b) return '';
    const mapsPlayed = h => h ? Object.values(h.maps || {}).reduce((s, r) => s + r.played, 0) : null;
    const rows = [
      ['HLTV world ranking', rank(a), rank(b)],
      ['Valve ranking', a?.valve_ranking ? '#' + a.valve_ranking : '—', b?.valve_ranking ? '#' + b.valve_ranking : '—'],
      ['Win rate, last 3 months (HLTV)', a?.winrate_3m != null ? num(a.winrate_3m, 1) + '%' : '—', b?.winrate_3m != null ? num(b.winrate_3m, 1) + '%' : '—'],
      ['Lineup rating, last 10 matches', rating(a?.roster_avg_rating), rating(b?.roster_avg_rating)],
      ['Series in HLTV data', a ? a.wins + '–' + (a.matches - a.wins) : '—', b ? b.wins + '–' + (b.matches - b.wins) : '—'],
      ['Maps played in HLTV data', num(mapsPlayed(a)), num(mapsPlayed(b))],
      ['Current win streak', a?.current_winstreak ?? '—', b?.current_winstreak ?? '—'],
    ];
    return '<article class="detail-card"><h3>HLTV snapshot</h3><p class="card-sub">From the HLTV scraper (' + esc(hltvWindow()) +
      '). Shown for context; the probability above does not use it yet.</p><div class="table-scroll"><table class="map-table compare-table"><thead><tr><th></th><th>' + esc(current.team_a) + '</th><th>' + esc(current.team_b) +
      '</th></tr></thead><tbody>' + rows.map(r => '<tr><td>' + esc(r[0]) + '</td><td>' + r[1] + '</td><td>' + r[2] + '</td></tr>').join('') + '</tbody></table></div></article>';
  }
  function resultsTable(rows, title) {
    if (!rows || !rows.length) return '<article class="detail-card"><h3>' + esc(title) + '</h3>' + empty('No results', 'This team has no finished matches in the collected data.') + '</article>';
    return '<article class="detail-card"><h3>' + esc(title) + '</h3><p class="card-sub">Most recent first</p><div class="table-scroll"><table class="map-table"><thead><tr><th>DATE</th><th>OPPONENT</th><th>RESULT</th><th>EVENT</th></tr></thead><tbody>' +
      rows.map(r => '<tr><td>' + esc(r[0]) + '</td><td>' + esc(r[1]) + '</td><td class="' + (r[2] === 'W' ? 'result-w' : 'result-l') + '">' + esc(r[2] + (r[3] ? ' ' + r[3] : '')) + '</td><td>' + esc(r[4] || '—') + '</td></tr>').join('') +
      '</tbody></table></div></article>';
  }
  function hltvResults(h, title) {
    if (!h || !h.recent?.length) return '';
    return '<article class="detail-card"><h3>' + esc(title) + ' · HLTV results with maps</h3><p class="card-sub">Most recent first, from the HLTV scraper</p><div class="table-scroll"><table class="map-table"><thead><tr><th>DATE</th><th>OPPONENT</th><th>RESULT</th><th>MAPS</th><th>EVENT</th></tr></thead><tbody>' +
      h.recent.map(r => '<tr><td>' + esc(r[0]) + '</td><td>' + esc(r[1]) + '</td><td class="' + (r[2] === 'W' ? 'result-w' : 'result-l') + '">' + esc(r[2] + (r[3] ? ' ' + r[3] : '')) + '</td><td>' + esc(r[5] || '—') +
        '</td><td>' + (r[6] ? '<a class="table-link" href="' + esc(r[6]) + '" target="_blank" rel="noopener">' + esc(r[4] || 'HLTV') + ' ↗</a>' : esc(r[4] || '—')) + '</td></tr>').join('') + '</tbody></table></div></article>';
  }
  function form() {
    return resultsTable(teamOf(current.team_a_key)?.recent, current.team_a) + resultsTable(teamOf(current.team_b_key)?.recent, current.team_b) +
      hltvResults(hteam(current.team_a_key), current.team_a) + hltvResults(hteam(current.team_b_key), current.team_b);
  }
  // ---------------------------------------------------------------- match detail: maps & players (HLTV)
  function noHltv(title) {
    return '<article class="detail-card"><h3>' + esc(title) + '</h3>' + empty('No HLTV data for these teams', 'Neither team appears in the HLTV matches collected by the scraper' + (HLTV ? ' (' + hltvWindow() + ').' : '.')) + '</article>';
  }
  function mapCell(h, map) {
    const r = h?.maps?.[map];
    if (!r) return '<span class="workspace-muted">' + (h ? 'not played' : '—') + '</span>';
    const diff = r.rounds_for - r.rounds_against;
    return '<strong>' + r.won + '–' + (r.played - r.won) + '</strong> <span class="map-wr">' + pct(r.won / r.played) + '</span><small>rounds ' + (diff > 0 ? '+' : '') + diff +
      (r.picked ? ' · picked ' + r.picked + '×' : '') + '</small>';
  }
  function mapChances() {
    const p = current.prediction, pool = MM?.pool || [];
    if (!p || !p.maps || !pool.length) return '';
    const A = current.team_a, B = current.team_b, perMap = MM.tau > 0;
    const recA = current.map_records?.a || {}, recB = current.map_records?.b || {};
    const rec = (r, name) => {
      if (!r) return '<div class="map-rec"><b>' + esc(name) + '</b><span class="workspace-muted">not played</span></div>';
      const d = r.won - r.expected;
      const tag = d >= 0.75 ? ['better', 'better than expected'] : d <= -0.75 ? ['worse', 'worse than expected'] : ['even', 'as expected'];
      return '<div class="map-rec" title="' + esc(name + ' won ' + r.won + ' of ' + r.played + ' maps here; against these opponents the ratings expected about ' + num(r.expected, 1) + ' wins.') + '"><b>' + esc(name) + '</b><span>' +
        r.won + '–' + (r.played - r.won) + '</span><em class="rec-' + tag[0] + '">' + tag[1] + '</em></div>';
    };
    const V = current.veto?.maps || null;
    const order = V ? pool.slice().sort((x, y) => (V[y]?.played ?? 0) - (V[x]?.played ?? 0))
      : perMap ? pool.slice().sort((x, y) => (p.maps[y] ?? 0) - (p.maps[x] ?? 0)) : pool;
    const vetoLine = m => {
      const v = V?.[m]; if (!v) return '';
      const bo = current.best_of || 3, share = Math.min(bo, 7) / 7;   // average chance of a map being played in this format
      const who = v.pick_a >= 0.25 && v.pick_a >= v.pick_b ? 'usually ' + A + '\'s pick' : v.pick_b >= 0.25 ? 'usually ' + B + '\'s pick'
        : (bo !== 1 && v.decider >= 0.25) ? 'often the decider' : '';
      const lvl = v.played >= Math.min(0.6, 1.6 * share) ? 'likely' : v.played >= 0.6 * share ? 'possible' : 'unlikely';
      return '<div class="veto-line"><em class="veto-' + lvl + '">' + lvl + ' · ' + pct(v.played) + '</em>' + (who ? '<span>' + esc(who) + '</span>' : '') + '</div>';
    };
    const cards = order.map(m => {
      const pa = p.maps[m];
      const head = perMap ? '<span>' + fairOdds(pa) + ' · ' + fairOdds(1 - pa) + '</span>' : '';
      return '<div class="map-chance-card">' + mapArt(m, 'banner') + '<div class="map-chance-body"><div class="map-chance-title"><strong>' + esc(m) + '</strong>' + head + '</div>' +
        (perMap ? '<div class="prob-bar"><i style="width:' + Math.round(pa * 100) + '%"></i><i style="width:' + (100 - Math.round(pa * 100)) + '%"></i></div>' : '') +
        vetoLine(m) + '<div class="map-chance-recs">' + rec(recA[m], A) + rec(recB[m], B) + '</div></div></div>';
    }).join('');
    const pm = p.map_a;
    const intro = perMap
      ? 'Model odds for each map (' + esc(A) + ' · ' + esc(B) + '), from the overall ratings plus each team\'s results on that map.'
      : '<b>On any single map the model gives ' + esc(A) + ' ' + pct(pm) + ' (odds ' + fairOdds(pm) + ') and ' + esc(B) + ' ' + pct(1 - pm) + ' (odds ' + fairOdds(1 - pm) + ').</b> ' +
        'It is the same for every map on purpose: map-by-map differences were tested on past matches and did not predict better yet (' + esc(MM.holdout_maps || 0) +
        ' maps), so they are not used. They switch on by themselves once more map history shows they help.';
    const VM = MODEL?.veto_model;
    const habits = (t, name) => t ? '<li><strong>' + esc(name) + '</strong> (' + plural(t.vetoes, 'veto') + (t.vetoes < 5 ? ', few: mostly the pool average' : '') + '): bans ' +
      esc((t.bans || []).map(([m, x]) => m + ' ' + pct(x)).join(', ') || '—') + ' · picks ' + esc((t.picks || []).map(([m, x]) => m + ' ' + pct(x)).join(', ') || '—') + '</li>'
      : '<li><strong>' + esc(name) + '</strong>: no veto data</li>';
    const vetoBlock = current.veto ? '<h4 class="card-subhead">Picks and bans</h4><p class="card-sub">' + (current.best_of === 1 ? 'BO1: one map is played. ' : '') + 'Cards are sorted by how likely each map is to be played: the veto is simulated from both teams\' recent bans and picks, with either team starting.' +
      (VM && VM.matches ? ' Checked on ' + VM.matches + ' past matches: the most likely maps were actually played ' + pct(VM.top_maps_hit_rate) + ' of the time (random guess ' + pct(VM.top_maps_hit_rate_random) + ').' : '') +
      '</p><ul class="workspace-boundaries">' + habits(current.veto.a, A) + habits(current.veto.b, B) + '</ul>' : '';
    return '<article class="detail-card"><h3>Maps</h3><p class="card-sub">' + intro + '</p>' + vetoBlock + '<div class="map-chance-grid">' + cards + '</div>' +
      '<p class="card-sub" style="margin:12px 0 0">Each card: maps won–lost on that map in the HLTV data (' + esc(hltvWindow()) + '). "Better/worse than expected" compares the wins with what the ratings of the opponents they faced predicted; hover a line for the numbers. Small samples, so treat single maps with care.</p></article>';
  }
  function maps() {
    const a = hteam(current.team_a_key), b = hteam(current.team_b_key);
    if (!a && !b) return mapChances() + noHltv('Map pool');
    const pool = [...new Set([...(HLTV?.maps || []).map(m => m.map), ...Object.keys(a?.maps || {}), ...Object.keys(b?.maps || {}),
      ...Object.keys(a?.profile_map_winrates || {}), ...Object.keys(b?.profile_map_winrates || {})])];
    const prof = (h, m) => h?.profile_map_winrates?.[m] != null ? num(h.profile_map_winrates[m], 1) + '%' : '—';
    const edge = m => {
      const ra = a?.maps?.[m], rb = b?.maps?.[m];
      if (!ra || !rb || ra.played < 2 || rb.played < 2) return '<span class="workspace-muted">small sample</span>';
      const d = ra.won / ra.played - rb.won / rb.played;
      if (Math.abs(d) < 0.1) return '<span class="workspace-muted">even</span>';
      return '<strong>' + esc(d > 0 ? current.team_a : current.team_b) + '</strong>';
    };
    const vetoes = (h, name) => {
      if (!h) return '<li>' + esc(name) + ': no HLTV data</li>';
      const recs = Object.entries(h.maps || {});
      const picks = recs.filter(([, r]) => r.picked).sort((x, y) => y[1].picked - x[1].picked).map(([m, r]) => m + ' ' + r.picked + '× (' + r.picked_won + ' won)');
      const unplayed = pool.filter(m => !h.maps?.[m]);
      return '<li><strong>' + esc(name) + '</strong> picks: ' + esc(picks.join(', ') || 'none recorded') + '. Not played in the window: ' + esc(unplayed.join(', ') || '—') +
        ' (likely bans or simply not drawn).</li>';
    };
    return mapChances() + '<article class="detail-card"><h3>Map pool</h3><p class="card-sub">Map record from HLTV matches in the scraper window (' + esc(hltvWindow()) +
      '), plus the map win rates on each team\'s HLTV profile. Samples are small; treat single maps with care.</p><div class="table-scroll"><table class="map-table"><thead><tr><th>MAP</th><th>' +
      esc(current.team_a) + '</th><th>' + esc(current.team_b) + '</th><th>PROFILE ' + esc(current.team_a) + '</th><th>PROFILE ' + esc(current.team_b) + '</th><th>EDGE</th></tr></thead><tbody>' +
      pool.map(m => '<tr><td>' + mapBadge(m) + '</td><td>' + mapCell(a, m) + '</td><td>' + mapCell(b, m) + '</td><td>' + prof(a, m) + '</td><td>' + prof(b, m) +
        '</td><td>' + edge(m) + '</td></tr>').join('') + '</tbody></table></div></article>' +
      '<article class="detail-card"><h3>Veto tendencies</h3><p class="card-sub">Picks recorded on HLTV match pages. Bans are not exported yet, so unplayed maps are only a hint.</p><ul class="workspace-boundaries">' +
      vetoes(a, current.team_a) + vetoes(b, current.team_b) + '</ul></article>';
  }
  function rosterTable(h, name) {
    if (!h || !h.roster?.length) return '<article class="detail-card"><h3>' + esc(name) + '</h3>' + empty('No lineup data', 'No HLTV match with player statistics for this team in the scraper window.') + '</article>';
    return '<article class="detail-card"><h3>' + esc(name) + '</h3><p class="card-sub">Lineup from the last HLTV match with statistics (' + esc(h.roster_as_of || '—') +
      '). HLTV Rating 3.0 averaged over matches in the scraper window.</p><div class="table-scroll"><table class="map-table"><thead><tr><th>PLAYER</th><th>MATCHES</th><th>RATING</th><th>LAST 10</th><th>LAST MATCH</th><th>ADR</th><th>KAST</th><th>K/D</th></tr></thead><tbody>' +
      h.roster.map(p => '<tr><td>' + (playerUrl(p) ? '<a class="table-link" href="' + esc(playerUrl(p)) + '" target="_blank" rel="noopener">' + esc(p.nick) + '</a>' : esc(p.nick)) +
        (p.country ? '<small>' + esc(p.country) + '</small>' : '') + '</td><td>' + num(p.matches) + '</td><td>' + rating(p.avg_rating) + '</td><td>' + rating(p.last10_avg_rating) + '</td><td>' + rating(p.last_match_rating) +
        '</td><td>' + num(p.avg_adr, 1) + '</td><td>' + (p.avg_kast != null ? num(p.avg_kast, 1) + '%' : '—') + '</td><td>' + num(p.kd, 2) + '</td></tr>').join('') +
      '</tbody></table></div><p class="workspace-note" style="margin-top:10px">Average lineup rating (last 10): ' + rating(h.roster_avg_rating) + '</p></article>';
  }
  function players() {
    const a = hteam(current.team_a_key), b = hteam(current.team_b_key);
    if (!a && !b) return noHltv('Players');
    return rosterTable(a, current.team_a) + rosterTable(b, current.team_b);
  }
  function h2h() {
    const rows = current.h2h || [];
    const winsA = rows.filter(r => r.winner === current.team_a).length;
    return '<article class="detail-card"><h3>Head to head</h3><p class="card-sub">Meetings found in the collected results (up to 10 most recent).</p><div class="team-compare"><div><strong>' + esc(current.team_a) +
      '</strong><div class="big-prob">' + winsA + '</div><small>Series wins</small></div><div><strong>' + esc(current.team_b) + '</strong><div class="big-prob">' + (rows.length - winsA) + '</div><small>Series wins</small></div></div>' +
      (rows.length ? '<table class="map-table" style="margin-top:14px"><thead><tr><th>DATE</th><th>EVENT</th><th>WINNER</th><th>SCORE</th></tr></thead><tbody>' + rows.map(r => '<tr><td>' + esc(r.date) + '</td><td>' + esc(r.event || '—') +
        '</td><td>' + esc(r.winner) + '</td><td>' + esc(r.score || '—') + '</td></tr>').join('') + '</tbody></table>' : empty('No meetings', 'These teams have not played each other in the collected results.')) + '</article>';
  }
  function modelTab() {
    const prm = MODEL?.parameters || {}, bt = MODEL?.backtest || {};
    return '<article class="detail-card"><h3>How this number is produced</h3><ul class="workspace-boundaries">' +
      '<li>All finished maps are fitted together (Bradley–Terry): every result moves not only the two teams but, through common opponents, their whole pool. Older results count less (half-life ' + esc(prm.half_life_days ?? '—') + ' days).</li>' +
      (prm.prior_source === 'hltv_ranking'
        ? '<li>Each team is anchored to its position in the HLTV world ranking published before the match (unranked teams: the tier of their events), prior strength ±' + esc(prm.prior_sd ?? '—') + '. The backtest chose this over event tiers.</li>'
        : '<li>Each team is anchored to the tier of the events it plays (S ' + esc(prm.tier_prior?.s ?? 1620) + ' … D ' + esc(prm.tier_prior?.d ?? 1400) + ', prior strength ±' + esc(prm.prior_sd ?? '—') + '), so dominating weak opponents alone cannot lift a team to the top.</li>') +
      '<li>The map win chance is 1 / (1 + 10^(−rating difference / 400)); it is converted into a BO' + esc(current.best_of || 'N') + ' series probability.</li>' +
      '<li>A probability is shown once both teams have at least ' + esc(prm.min_games ?? 8) + ' rated matches.</li>' +
      '<li>Out-of-sample backtest: ' + esc(bt.matches || 0) + ' matches, accuracy ' + pct(bt.accuracy, 1) + ', log loss ' + num(bt.log_loss, 3) + ' (coin flip ' + num(bt.baseline_log_loss, 3) + ')' +
        (bt.tuning?.elo_baseline ? '; previous Elo model on the same matches: accuracy ' + pct(bt.tuning.elo_baseline.accuracy, 1) + ', log loss ' + num(bt.tuning.elo_baseline.log_loss, 3) : '') + '.</li>' +
      '<li>Per-map strength (HLTV map results, rating-adjusted): ' + (MM ? (MM.tau > 0 ? 'used, it improved the map backtest.' : 'tested every run, not used yet because it did not beat the overall rating on unseen maps.') : 'not available.') + '</li>' +
      '<li>Market prices (Polymarket) are shown next to the model and logged with each prediction, but never change the model\'s number.</li>' +
      '<li>Not modelled yet: rosters and stand-ins, veto, LAN vs online, player form. The Maps and Players tabs show this HLTV data for context.</li></ul></article>';
  }
  function renderDetailTab(tab) {
    const content = { overview, form, maps, players, h2h, model: modelTab };
    $('#detailContent').innerHTML = (content[tab] || overview)();
  }

  // ---------------------------------------------------------------- analytics
  function renderAnalytics() {
    const root = $('#analyticsWorkspace'); if (!root) return;
    if (!MODEL) { root.innerHTML = '<section class="panel workspace-panel">' + empty('Model not built yet', 'The scheduled workflow builds data/model.js after the first collection run.') + '</section>'; return; }
    const bt = MODEL.backtest || {}, inp = MODEL.inputs || {}, st = inp.source_status || {}, summary = MODEL.prediction_log_summary || {};
    const calib = (bt.calibration || []).map(c => '<div class="calib-row"><span>' + esc(c.range) + '</span><div class="calib-track"><div class="act" style="width:' + (c.actual * 100).toFixed(1) + '%"></div><div class="pred" style="left:' +
      (c.predicted * 100).toFixed(1) + '%"></div></div><span>' + pct(c.actual, 1) + ' won · ' + c.matches + ' matches</span></div>').join('');
    const srcLine = (name, ok, when, detail, neutral) => '<div><span>' + esc(name) + '</span><b class="' + (neutral ? 'src-neutral' : ok === false ? 'src-bad' : ok ? 'src-ok' : '') + '">' +
      esc((neutral ? '' : ok === false ? 'Failing · ' : ok ? 'OK · ' : '') + detail + (when ? ' · ' + ago(when) : '')) + '</b></div>';
    root.innerHTML =
      '<div class="workspace-metric-grid">' +
      metric('Backtest accuracy', pct(bt.accuracy, 1), (bt.matches || 0) + ' out-of-sample matches') +
      metric('Log loss', num(bt.log_loss, 3), 'Coin flip = ' + num(bt.baseline_log_loss, 3) + ' (lower is better)') +
      metric('Brier score', num(bt.brier, 3), 'Coin flip = 0.250 (lower is better)') +
      metric('Live predictions graded', String(summary.settled || 0), summary.settled ? 'Accuracy ' + pct(summary.accuracy, 1) : (summary.pending || 0) + ' waiting for results') +
      '</div>' +
      '<div class="workspace-two-col"><section class="panel workspace-panel">' + heading('Calibration', 'When the favourite is given X%, how often did it win? The dark line marks the average predicted probability, the bar the actual win rate.', 'HOLDOUT') +
      (calib || empty('Not enough data', 'Calibration appears once enough matches have been predicted.')) + '</section>' +
      '<section class="panel workspace-panel">' + heading('Data sources', 'Collected every 30 minutes by GitHub Actions.', 'PIPELINE') + '<div class="workspace-coverage-list">' +
      srcLine('PandaScore results', st.pandascore_results?.ok, st.pandascore_results?.last_attempt_at || inp.pandascore_collected_at, (inp.pandascore_results || 0) + ' matches' + (inp.pandascore_backfill_complete === false ? ' · history still loading' : '')) +
      srcLine('PandaScore fixtures', st.pandascore_fixtures?.ok, st.pandascore_fixtures?.last_attempt_at || FIXTURE_FEED?.collected_at, (FIXTURE_FEED?.match_count || 0) + ' fixtures') +
      srcLine('HLTV direct (GitHub)', st.results?.ok, st.results?.last_attempt_at, st.results?.ok === false ? 'blocked by HLTV for cloud servers, not bypassed; HLTV data comes from your scraper below' : (inp.hltv_results || 0) + ' matches', st.results?.ok === false) +
      (st.fixtures?.ok === false ? '' : srcLine('HLTV fixtures', st.fixtures?.ok, st.fixtures?.last_attempt_at, (st.fixtures?.count ?? 0) + ' fixtures')) +
      srcLine('HLTV scraper export', HLTV ? true : null, HLTV?.collected_at, (inp.hltv_csv_matches || 0) + ' matches' + (HLTV ? ' · ' + HLTV.forfeits_excluded + ' forfeits excluded · ' +
        Object.keys(HT).length + ' teams with maps and lineups' : '')) +
      srcLine('Polymarket prices', st.polymarket_odds?.ok, st.polymarket_odds?.last_attempt_at, st.polymarket_odds?.message || 'not run yet') +
      srcLine('Polymarket buying flow', st.polymarket_flow?.ok, st.polymarket_flow?.last_attempt_at, st.polymarket_flow?.message || 'not run yet') +
      '<div><span>Results in the model</span><b>' + esc((inp.combined_matches || 0) + (inp.first_match ? ' · ' + fmtDay(inp.first_match) + ' – ' + fmtDay(inp.last_match) : '')) + '</b></div>' +
      '</div></section></div>' +
      analyticsMarket(summary) +
      '<section class="panel workspace-panel">' + heading('Method', bt.method || '', MODEL.model_version) + '<ul class="workspace-boundaries">' +
      '<li>Ratings are fitted on all results at once (Bradley–Terry, map level) and anchored to ' + (MODEL.parameters?.prior_source === 'hltv_ranking' ? 'the HLTV world ranking known before each match' : 'the tier of the events each team plays') +
        ', so a team that only beats weak opponents is not lifted to the top. Half-life ' +
        esc(MODEL.parameters?.half_life_days) + ' days and prior ±' + esc(MODEL.parameters?.prior_sd) + ' were the best of ' + Object.keys(bt.tuning?.grid_log_loss || {}).length + ' tested settings on the tuning part.</li>' +
      (bt.tuning?.rank_prior_holdout ? '<li>Anchor comparison on the same holdout (' + esc(bt.tuning.ranking_weeks) + ' weeks of HLTV rankings): event tier log loss ' + num(bt.tuning.tier_prior_holdout?.log_loss, 3) +
        ', HLTV ranking log loss ' + num(bt.tuning.rank_prior_holdout?.log_loss, 3) + '. Chosen: ' + (MODEL.parameters?.prior_source === 'hltv_ranking' ? 'HLTV ranking' : 'event tier') + ' (decided on the tuning part only).</li>' : '') +
      (bt.tuning?.elo_baseline ? '<li>Previous sequential Elo on the same holdout: accuracy ' + pct(bt.tuning.elo_baseline.accuracy, 1) + ', log loss ' + num(bt.tuning.elo_baseline.log_loss, 3) + ', Brier ' + num(bt.tuning.elo_baseline.brier, 3) + '.</li>' : '') +
      '<li>The same series reported by PandaScore and HLTV is counted once (same teams and winner within 36 hours).</li>' +
      '<li>Team identity across sources is matched by normalised name (e.g. "Team Vitality" = "Vitality"); rare name clashes are possible.</li>' +
      '<li>Forfeits and draws are excluded. Results older than 270 days are dropped.</li></ul></section>';
  }

  function analyticsMarket(summary) {
    const vm = summary.vs_market;
    const market = '<section class="panel workspace-panel">' + heading('Model vs market', 'Each prediction stores the Polymarket odds at the last update before the start (when the book was liquid). After the result both are scored on the same matches.', 'POLYMARKET') +
      (vm && vm.matches ? '<div class="workspace-metric-grid">' + metric('Matches compared', String(vm.matches), 'settled, with a market price') + metric('Model Brier', num(vm.model_brier, 3), 'lower is better') +
        metric('Market Brier', num(vm.market_brier, 3), 'lower is better') + metric('Verdict', vm.matches < 100 ? 'Too early' : (vm.model_brier < vm.market_brier ? 'Model ahead' : 'Market ahead'), vm.matches < 100 ? 'needs 100+ matches' : 'on these matches') + '</div>'
        : empty('No graded comparison yet', 'The first comparisons appear after matches with a Polymarket price have finished.')) +
      '<div class="workspace-coverage-list" style="margin-top:12px"><div><span>Polymarket prices</span><b>' + esc(MARKET ? (MARKET.events || 0) + ' CS2 matches · ' + (MARKET.matched_fixtures || 0) + ' matched to fixtures · ' + ago(MARKET.collected_at) : 'not collected yet') + '</b></div></div></section>';
    const maps = MM ? '<section class="panel workspace-panel">' + heading('Per-map model', 'Team strength on each map on top of the overall rating, fitted on HLTV map results and tested by daily refits (tuning before ' + esc(MM.split_day || '—') + ', holdout after).', 'MAPS') +
      (MM.note ? '<p class="workspace-note">' + esc(MM.note) + '</p>' : '<div class="workspace-metric-grid">' + metric('HLTV maps', String(MM.maps || 0), (MM.evaluated_maps || 0) + ' evaluated') +
        metric('Without map effects', num(MM.holdout_without_map_effects, 4), 'holdout log loss') + metric('With map effects', num(MM.holdout_best_tau_found, 4), 'holdout log loss, best tuned setting') +
        metric('Status', MM.tau > 0 ? 'In use' : 'Not used', MM.tau > 0 ? 'beat the overall rating' : 'no gain yet') + '</div>') + '</section>' : '';
    return market + maps;
  }

  // ---------------------------------------------------------------- teams & rankings
  const teamList = Object.entries(teams).map(([key, t]) => ({ key, ...t })).sort((a, b) => b.rating - a.rating);
  function teamRow(t, i) {
    const delta = t.rating_30d_ago === null || t.rating_30d_ago === undefined ? null : t.rating - t.rating_30d_ago;
    return '<tr class="clickable-row" data-team="' + esc(t.key) + '"><td><span class="workspace-rank">' + (i + 1) + '</span></td><td><strong>' + esc(t.name) + '</strong><small>Last played ' + esc(t.last_played) + (hteam(t.key)?.world_ranking ? ' · HLTV #' + hteam(t.key).world_ranking : '') + '</small></td><td><strong>' +
      num(t.rating) + '</strong><small class="' + (delta > 0 ? 'delta-up' : delta < 0 ? 'delta-down' : '') + '">' + (delta === null ? 'new' : (delta > 0 ? '+' : '') + num(delta) + ' / 30 days') + '</small></td><td>' + esc(t.wins + '–' + t.losses) +
      '<small>' + t.games + ' rated</small></td><td>' + formChips(t.recent) + '</td><td>' + sparkline(t.trend) + '</td></tr>';
  }
  function teamTable(list, id) {
    return '<div class="table-scroll"><table class="workspace-table" id="' + id + '"><thead><tr><th>#</th><th>TEAM</th><th>RATING</th><th>RECORD</th><th>LAST 5</th><th>TREND</th></tr></thead><tbody>' +
      list.map(teamRow).join('') + '</tbody></table></div>';
  }
  function renderTeams() {
    const root = $('#teamsWorkspace'); if (!root) return;
    if (!teamList.length) { root.innerHTML = '<section class="panel workspace-panel">' + empty('No teams yet', 'Teams appear after the first results are collected.') + '</section>'; return; }
    root.innerHTML = '<section class="panel workspace-panel">' + heading('All teams', teamList.length + ' teams with recent results. Click a row for recent matches.', 'RATING') +
      '<div class="workspace-toolbar" style="margin-bottom:12px"><label class="workspace-search"><span>⌕</span><input id="teamSearch" type="search" placeholder="Search teams"></label></div><div id="teamsTableWrap"></div><div id="teamDetail" class="team-detail"></div></section>';
    let teamsShown = 50;
    const draw = () => {
      const term = ($('#teamSearch').value || '').trim().toLowerCase();
      const all = teamList.filter(t => t.name.toLowerCase().includes(term)), shown = all.slice(0, teamsShown);
      $('#teamsTableWrap').innerHTML = teamTable(shown, 'teamsTable') + (all.length > shown.length ? '<div class="show-more"><button class="text-button" id="teamsMore">Show ' + Math.min(50, all.length - shown.length) + ' more · ' + shown.length + ' of ' + all.length + ' teams</button></div>' : '');
    };
    $('#teamSearch').addEventListener('input', () => { teamsShown = 50; draw(); });
    $('#teamsTableWrap').addEventListener('click', e => { if (e.target.closest('#teamsMore')) { teamsShown += 50; draw(); } });
    draw();
  }
  function renderRankings() {
    const root = $('#rankingsWorkspace'); if (!root) return;
    const minGames = MODEL?.parameters?.min_games || 8;
    const cutoff = new Date(Date.now() - 60 * 864e5).toISOString().slice(0, 10);
    const ranked = teamList.filter(t => t.games >= minGames && t.last_played >= cutoff).slice(0, 50);
    root.innerHTML = '<section class="panel workspace-panel">' + heading('Top 50 by rating', 'Requires ' + minGames + '+ rated matches and a match in the last 60 days. Ratings are fitted on all results together and anchored to event tier, so wins over weak opponents count for little.', 'BT · MAP') +
      (ranked.length ? teamTable(ranked, 'rankingsTable') : empty('No ranked teams yet', 'Rankings appear once teams have enough rated matches.')) + '<div id="rankDetail" class="team-detail"></div></section>' + topPlayers();
  }
  function topPlayers() {
    const list = (HLTV?.players || []).slice(0, 50);
    if (!list.length) return '';
    return '<section class="panel workspace-panel">' + heading('Top players by HLTV rating', 'HLTV Rating 3.0 averaged over matches in the scraper window (' + hltvWindow() + '), minimum ' +
      (HLTV.params?.min_player_matches || 5) + ' matches. Tier mix matters: lower-tier stats are not directly comparable.', 'HLTV') +
      '<div class="table-scroll"><table class="workspace-table"><thead><tr><th>#</th><th>PLAYER</th><th>TEAM</th><th>MATCHES</th><th>RATING</th><th>LAST 10</th><th>ADR</th><th>KAST</th><th>K/D</th></tr></thead><tbody>' +
      list.map((p, i) => '<tr><td><span class="workspace-rank">' + (i + 1) + '</span></td><td>' + (playerUrl(p) ? '<a class="table-link" href="' + esc(playerUrl(p)) + '" target="_blank" rel="noopener"><strong>' + esc(p.nick) + '</strong></a>' : '<strong>' + esc(p.nick) + '</strong>') +
        (p.country ? '<small>' + esc(p.country) + '</small>' : '') + '</td><td>' + esc(p.team || '—') + '</td><td>' + num(p.matches) + '</td><td>' + rating(p.avg_rating) + '</td><td>' + rating(p.last10_avg_rating) +
        '</td><td>' + num(p.avg_adr, 1) + '</td><td>' + (p.avg_kast != null ? num(p.avg_kast, 1) + '%' : '—') + '</td><td>' + num(p.kd, 2) + '</td></tr>').join('') + '</tbody></table></div></section>';
  }
  function showTeam(key, target) {
    const t = teams[key]; if ((!t && !hteam(key)) || !target) return;
    if (!t) { target.innerHTML = '<div class="workspace-note"><strong>' + esc(hteam(key).name) + '</strong> · not rated by the model yet</div>' + teamHltv(key); target.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); return; }
    target.innerHTML = '<div class="workspace-note"><strong>' + esc(t.name) + '</strong> · rating ' + num(t.rating) + ' · ' + esc(t.wins + '–' + t.losses) + '</div>' +
      '<div class="table-scroll"><table class="workspace-table"><thead><tr><th>DATE</th><th>OPPONENT</th><th>RESULT</th><th>EVENT</th></tr></thead><tbody>' +
      (t.recent || []).map(r => '<tr><td>' + esc(r[0]) + '</td><td>' + esc(r[1]) + '</td><td class="' + (r[2] === 'W' ? 'result-w' : 'result-l') + '">' + esc(r[2] + (r[3] ? ' ' + r[3] : '')) + '</td><td>' + esc(r[4] || '—') + '</td></tr>').join('') +
      '</tbody></table></div>' + teamHltv(key);
    target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function teamHltv(key) {
    const h = hteam(key); if (!h) return '';
    const mapRows = Object.entries(h.maps || {}).map(([m, r]) => '<tr><td>' + mapBadge(m) + '</td><td>' + r.won + '–' + (r.played - r.won) + ' · ' + pct(r.won / r.played) +
      '</td><td>' + (r.rounds_for - r.rounds_against > 0 ? '+' : '') + (r.rounds_for - r.rounds_against) + '</td><td>' + (r.picked || 0) + '</td><td>' +
      (h.profile_map_winrates?.[m] != null ? num(h.profile_map_winrates[m], 1) + '%' : '—') + '</td></tr>').join('');
    return '<div class="workspace-note" style="margin-top:14px"><strong>HLTV</strong> · world ' + rank(h) + (h.valve_ranking ? ' · Valve #' + h.valve_ranking : '') + (h.region ? ' · ' + esc(h.region) : '') +
      (h.winrate_3m != null ? ' · win rate ' + num(h.winrate_3m, 1) + '% (3 months)' : '') + ' · lineup rating ' + num(h.roster_avg_rating, 2) +
      (h.hltv_url ? ' · <a class="table-link" href="' + esc(h.hltv_url) + '" target="_blank" rel="noopener">profile ↗</a>' : '') + '</div>' +
      (mapRows ? '<div class="table-scroll"><table class="workspace-table"><thead><tr><th>MAP</th><th>RECORD</th><th>ROUND DIFF</th><th>PICKED</th><th>PROFILE WIN %</th></tr></thead><tbody>' + mapRows + '</tbody></table></div>' : '') +
      (h.roster?.length ? '<div class="table-scroll"><table class="workspace-table"><thead><tr><th>PLAYER</th><th>MATCHES</th><th>RATING</th><th>LAST 10</th><th>ADR</th></tr></thead><tbody>' +
        h.roster.map(p => '<tr><td><strong>' + esc(p.nick) + '</strong>' + (p.country ? '<small>' + esc(p.country) + '</small>' : '') + '</td><td>' + num(p.matches) + '</td><td>' + rating(p.avg_rating) + '</td><td>' +
          rating(p.last10_avg_rating) + '</td><td>' + num(p.avg_adr, 1) + '</td></tr>').join('') + '</tbody></table></div>' : '');
  }

  // ---------------------------------------------------------------- maps
  function renderMaps() {
    const root = $('#mapsWorkspace'); if (!root) return;
    const rows = HLTV?.maps || [];
    if (!rows.length) {
      root.innerHTML = '<section class="panel workspace-panel">' + heading('Map pool', 'Per-map statistics come from the HLTV scraper exports. None have been imported yet.', 'DATA GAP') +
        '<div class="map-gallery">' + MAPS.map(m => '<div class="map-gallery-card">' + mapArt(m, 'banner') + '<div><strong>' + esc(m) + '</strong></div></div>').join('') + '</div></section>';
      return;
    }
    const total = rows.reduce((s, r) => s + r.played, 0);
    const gallery = '<div class="map-gallery">' + rows.map(r => '<div class="map-gallery-card">' + mapArt(r.map, 'banner') + '<div><strong>' + esc(r.map) + '</strong><span>' + r.played + ' maps · ' +
      pct(r.played / total, 1) + (r.top_teams?.[0] ? ' · best: ' + esc(r.top_teams[0].name) : '') + '</span></div></div>').join('') + '</div>';
    root.innerHTML = gallery + '<div class="workspace-metric-grid">' + metric('Matches', String(HLTV.match_count), hltvWindow()) + metric('Maps played', String(total), 'excluding forfeits') +
      metric('Most played', rows[0].map, pct(rows[0].played / total, 1) + ' of maps') + metric('Teams with map data', String(Object.values(HT).filter(t => Object.keys(t.maps || {}).length).length), 'HLTV scraper') + '</div>' +
      '<section class="panel workspace-panel">' + heading('Map pool usage', 'Every map played in the HLTV matches collected by the scraper. Picks are maps chosen by a team; deciders are the leftover map.', 'HLTV') +
      '<div class="table-scroll"><table class="workspace-table"><thead><tr><th>MAP</th><th>PLAYED</th><th>SHARE</th><th>PICKED</th><th>DECIDER</th><th>AVG ROUNDS</th><th>OVERTIME</th><th>BEST TEAMS (' +
      esc(HLTV.params?.min_team_maps_for_top || 5) + '+ MAPS)</th></tr></thead><tbody>' +
      rows.map(r => '<tr><td>' + mapBadge(r.map) + '</td><td><strong>' + r.played + '</strong></td><td><div class="share-bar"><i style="width:' + (r.played / rows[0].played * 100).toFixed(0) +
        '%"></i></div><small>' + pct(r.played / total, 1) + '</small></td><td>' + r.picks + '</td><td>' + r.deciders + '</td><td>' + num(r.avg_rounds, 1) + '</td><td>' + pct(r.overtime_pct, 1) + '</td><td>' +
        (r.top_teams.length ? r.top_teams.map(t => '<span class="team-chip" data-team-link="' + esc(t.key) + '">' + esc(t.name) + ' ' + t.won + '–' + (t.played - t.won) + '</span>').join(' ') : '<span class="workspace-muted">—</span>') +
        '</td></tr>').join('') + '</tbody></table></div></section>';
  }

  // ---------------------------------------------------------------- prediction history
  function renderHistory() {
    const root = $('#historyWorkspace'); if (!root) return;
    const s = MODEL?.prediction_log_summary || {};
    if (!log.length) {
      root.innerHTML = '<section class="panel empty-panel"><div class="empty-icon">↺</div><h2>No predictions recorded yet</h2><p>Predictions are stored by the scheduled workflow before each match starts, then graded when the result is collected.</p></section>';
      return;
    }
    const state = e => e.status === 'settled' ? (e.correct ? 'correct' : 'wrong') : e.status;
    const label = { pending: 'Pending', correct: 'Correct', wrong: 'Wrong', void: 'No result' };
    const vm = s.vs_market, vb = s.value_bets || {};
    const roiCard = (src, name) => { const x = vb[src]; return metric('Value bets · ' + name, x ? (x.roi > 0 ? '+' : '') + (x.roi * 100).toFixed(1) + '%' : '—',
      x ? plural(x.bets, 'bet') + ', ' + x.wins + ' won, ' + (x.profit > 0 ? '+' : '') + num(x.profit, 2) + ' units' : 'no settled value bets yet'); };
    const pair = (a, b, cls) => '<span class="odds-pair ' + (cls || '') + '">' + a + '<i>·</i>' + b + '</span>';
    const winnerSide = e => e.status === 'settled' ? (e.winner === e.team_a ? 'a' : 'b') : null;
    const oddsCell = (odds, e, note) => {
      if (!odds) return '<span class="workspace-muted">—</span>';
      const w = winnerSide(e);
      return pair('<b class="' + (w === 'a' ? 'won' : '') + '">' + num(odds[0], 2) + '</b>', '<b class="' + (w === 'b' ? 'won' : '') + '">' + num(odds[1], 2) + '</b>') + (note ? '<small>' + note + '</small>' : '');
    };
    const pmCell = e => e.pm_odds ? oddsCell(e.pm_odds, e) : (e.market_a != null ? oddsCell([1 / e.market_a, 1 / (1 - e.market_a)], e) : oddsCell(null, e));
    const betCell = e => {
      const bets = e.value_bets;
      if (e.status !== 'settled') {
        const pending = [['Polymarket', e.pm_odds], ['bookmaker', e.bk_odds]].map(([n, o]) => {
          if (!o) return null;
          const opts = [['a', e.prob_a, o[0]], ['b', 1 - e.prob_a, o[1]]].map(([sd, q, x]) => ({ sd, edge: q - 1 / x, x }));
          const best = opts.sort((u, v) => v.edge - u.edge)[0];
          return best.edge >= VALUE_EDGE && valueAllowed(best.x, e) ? esc(best.sd === 'a' ? e.team_a : e.team_b) + ' @ ' + num(best.x, 2) + ' <small>' + n + '</small>' : null;
        }).filter(Boolean);
        return pending.length ? pending.join('<br>') : '<span class="workspace-muted">no value</span>';
      }
      if (!bets || !bets.length) return '<span class="workspace-muted">' + (e.pm_odds || e.bk_odds ? 'no value' : '—') + '</span>';
      return bets.map(x => '<span class="' + (x.won ? 'edge-pos' : 'edge-neg') + '">' + esc(x.side === 'a' ? e.team_a : e.team_b) + ' @ ' + num(x.odds, 2) + ' → ' + (x.profit > 0 ? '+' : '') + num(x.profit, 2) +
        '</span> <small>' + (x.source === 'bookmaker' ? 'bookmaker' : 'Polymarket') + '</small>').join('<br>');
    };
    root.innerHTML = '<div class="workspace-metric-grid">' + metric('Graded', String(s.settled || 0), (s.pending || 0) + ' pending') + metric('Accuracy', pct(s.accuracy, 1), 'favourite won') +
      metric('Model vs market', vm ? num(vm.model_brier, 3) + ' vs ' + num(vm.market_brier, 3) : '—', vm ? 'Brier on ' + vm.matches + (vm.matches === 1 ? ' match' : ' matches') + ', lower is better' + (vm.matches < 100 ? ' · too early to judge' : '') : 'needs settled matches with a Polymarket price') +
      roiCard('polymarket', 'Polymarket') + roiCard('bookmaker', 'bookmaker') + '</div>' +
      '<section class="panel workspace-panel">' + heading('Prediction log', 'Model odds and the market odds as they stood at the last update before the start; never changed afterwards. The winner\'s odds are in green.', MODEL?.model_version) +
      '<div class="table-scroll sticky-head"><table class="workspace-table history-table"><thead><tr><th>START</th><th>MATCH</th><th>MODEL ODDS</th><th>POLYMARKET<small>before start</small></th><th>BOOKMAKER<small>before start</small></th><th>RESULT</th><th>VALUE BET (1 UNIT)</th><th>STATUS</th></tr></thead><tbody>' +
      log.map(e => '<tr><td><strong>' + esc(fmtDay(e.starts_at)) + '</strong><small>' + esc(fmtTime(e.starts_at)) + '</small></td><td><strong>' + esc(e.team_a) + '</strong> <span class="versus">vs</span> <strong>' + esc(e.team_b) +
        '</strong><small>' + esc((e.event || '') + (e.best_of ? ' · BO' + e.best_of : '')) + '</small></td><td>' + oddsCell([1 / e.prob_a, 1 / (1 - e.prob_a)], e, pct(e.prob_a) + ' · ' + pct(1 - e.prob_a)) +
        '</td><td>' + pmCell(e) + '</td><td>' + oddsCell(e.bk_odds, e) + '</td><td>' + esc(e.status === 'settled' ? e.winner + (e.score && !e.score.includes('null') ? ' ' + e.score : '') : '—') +
        '</td><td>' + betCell(e) + '</td><td><span class="state-pill ' + state(e) + '">' + label[state(e)] + '</span></td></tr>').join('') + '</tbody></table></div>' +
      '<p class="value-note">Value bet = a 1-unit bet on the side whose odds were above the model\'s fair odds by at least ' + (VALUE_EDGE * 100) + ' points of chance, at odds up to ' + num(VALUE_MAX_ODDS, 2) + ' and with ' + VALUE_MIN_GAMES + '+ rated matches for both teams, at the last odds before the start (Polymarket: price to buy, fees not included). Older entries logged before odds were recorded show "—". Hypothetical results, not betting advice.</p></section>';
  }


  // ---------------------------------------------------------------- navigation
  const TITLES = { dashboard: 'Dashboard', matches: 'Matches', opportunities: 'Opportunities', activity: 'Market activity', analytics: 'Analytics',
    teams: 'Teams', maps: 'Maps', rankings: 'Rankings', history: 'Prediction history', 'match-detail': 'Match analysis' };
  let shownView = null;
  function switchView(name) {
    if (!TITLES[name]) name = 'dashboard';
    $$('.view').forEach(v => v.classList.remove('active'));
    const target = $('#view-' + name); if (target) target.classList.add('active');
    $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.view === name || (name === 'match-detail' && b.dataset.view === 'matches')));
    $('#topbarSection').textContent = TITLES[name];
    document.title = (name === 'dashboard' ? '' : (name === 'match-detail' && current ? current.team_a + ' vs ' + current.team_b : TITLES[name]) + ' · ') + 'CS2EDGE';
    if (shownView !== name) window.scrollTo({ top: 0 });
    shownView = name;
    $('#sidebar').classList.remove('open');
  }
  function toast(msg) { const t = $('#toast'); if (!t) return; t.textContent = msg; t.classList.add('show'); setTimeout(() => t.classList.remove('show'), 2600); }
  // ---------------------------------------------------------------- routing: every page has its own address (#/matches, #/match/<id>/maps ...)
  const go = path => { const h = '#/' + path; if (location.hash !== h) location.hash = h; else route(); };
  function filterQuery() {
    const q = new URLSearchParams();
    if (FILTERS.status !== 'all') q.set('status', FILTERS.status);
    if (FILTERS.flags.size) q.set('only', [...FILTERS.flags].join(','));
    if (FILTERS.tier) q.set('tier', FILTERS.tier);
    if (FILTERS.day) q.set('day', FILTERS.day);
    if (FILTERS.sort !== 'time') q.set('sort', FILTERS.sort);
    const term = ($('#matchSearch')?.value || '').trim(); if (term) q.set('q', term);
    return q.toString();
  }
  function applyFilterQuery(query) {
    const q = new URLSearchParams(query || '');
    FILTERS.status = ['upcoming', 'live'].includes(q.get('status')) ? q.get('status') : 'all';
    FILTERS.flags = new Set((q.get('only') || '').split(',').filter(x => ['prediction', 'odds', 'value', 'unusual'].includes(x)));
    FILTERS.tier = q.get('tier') || ''; FILTERS.day = q.get('day') || ''; FILTERS.sort = q.get('sort') || 'time';
    if ($('#matchSearch')) $('#matchSearch').value = q.get('q') || '';
    $$('#matchFilters [data-filter]').forEach(b => b.classList.toggle('active', b.dataset.filter === FILTERS.status));
    $$('#matchFilterBar [data-flag]').forEach(c => { c.checked = FILTERS.flags.has(c.dataset.flag); });
    if ($('#filterTier')) $('#filterTier').value = FILTERS.tier;
    if ($('#filterDay')) $('#filterDay').value = FILTERS.day;
    if ($('#filterSort')) $('#filterSort').value = FILTERS.sort;
  }
  function syncFilters() { const q = filterQuery(); history.replaceState(null, '', '#/matches' + (q ? '?' + q : '')); renderMatches(); }
  function route() {
    const raw = location.hash.replace(/^#\/?/, '');
    const [path, query] = raw.split('?');
    const parts = path.split('/').filter(Boolean).map(x => { try { return decodeURIComponent(x); } catch (e) { return x; } });
    if (parts[0] === 'match' && parts[1]) { openMatch(parts[1], parts[2] || 'overview'); return; }
    const name = TITLES[parts[0]] && parts[0] !== 'match-detail' ? parts[0] : 'dashboard';
    if (name === 'matches') { applyFilterQuery(query); renderMatches(); }
    switchView(name);
  }
  window.addEventListener('hashchange', route);
  document.addEventListener('click', e => {
    const nav = e.target.closest('[data-view]'); if (nav) { go(nav.dataset.view === 'dashboard' ? '' : nav.dataset.view); return; }
    const gt = e.target.closest('[data-goto]'); if (gt) { go(gt.dataset.goto === 'dashboard' ? '' : gt.dataset.goto); return; }
    const first = e.target.closest('[data-open-first]');
    if (first) { const f = fixtures.find(x => x.prediction) || fixtures[0]; if (f) go('match/' + encodeURIComponent(f.id)); return; }
    if (e.target.closest('a[href]')) return;
    const open = e.target.closest('[data-open-match]'); if (open) { go('match/' + encodeURIComponent(open.dataset.openMatch)); return; }
    const tab = e.target.closest('[data-tab]');
    if (tab && current) {
      history.replaceState(null, '', '#/match/' + encodeURIComponent(current.id) + (tab.dataset.tab === 'overview' ? '' : '/' + tab.dataset.tab));
      $$('.detail-tab').forEach(b => b.classList.toggle('active', b === tab)); renderDetailTab(tab.dataset.tab); return;
    }
    const filter = e.target.closest('[data-filter]');
    if (filter) { FILTERS.status = filter.dataset.filter; $$('.filter-pill').forEach(b => b.classList.toggle('active', b === filter)); syncFilters(); return; }
    const teamLink = e.target.closest('[data-team-link]');
    if (teamLink) {
      const key = teamLink.dataset.teamLink, name = teams[key]?.name || hteam(key)?.name || '';
      go('teams');
      const search = $('#teamSearch'); if (search) { search.value = name; search.dispatchEvent(new Event('input')); }
      showTeam(key, $('#teamDetail')); return;
    }
    const teamRowEl = e.target.closest('[data-team]');
    if (teamRowEl) { showTeam(teamRowEl.dataset.team, teamRowEl.closest('#rankingsTable') ? $('#rankDetail') : $('#teamDetail')); }
  });
  $$('#matchFilterBar [data-flag]').forEach(c => c.addEventListener('change', () => { if (c.checked) FILTERS.flags.add(c.dataset.flag); else FILTERS.flags.delete(c.dataset.flag); syncFilters(); }));
  [['#filterTier', 'tier'], ['#filterDay', 'day'], ['#filterSort', 'sort']].forEach(([sel, key]) => $(sel)?.addEventListener('change', e => { FILTERS[key] = e.target.value; syncFilters(); }));
  $('#filterReset')?.addEventListener('click', () => { applyFilterQuery(''); syncFilters(); });
  ['#oppSource', '#oppMarket', '#oppMin', '#oppNoBig'].forEach(sel => $(sel)?.addEventListener('change', renderOpportunities));
  $('#matchSearch').addEventListener('input', syncFilters);
  $('#mobileMenu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

  refreshPrices();
  setInterval(() => { if (document.visibilityState === 'visible') refreshPrices(); }, 60000);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && (!LIVE.at || Date.now() - LIVE.at > 60000)) refreshPrices(); });
  renderDashboard(); renderValue(); renderFlow(); renderActivity(); renderMatches(); renderAnalytics(); renderTeams(); renderMaps(); renderRankings(); renderHistory();
  route();
})();
