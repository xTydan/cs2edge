(function () {
  "use strict";
  const api = window.CS2EDGE_WORKSPACE;
  if (!api || typeof api.buildWorkspaceData !== "function") return;

  const state = { teamQuery: "", selectedMap: null };
  const $ = (selector, root = document) => root.querySelector(selector);
  const esc = value => String(value ?? "—").replace(/[&<>"']/g, ch => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  })[ch]);
  const fmtPct = value => value === null || value === undefined || !Number.isFinite(Number(value))
    ? "—" : Number(value).toFixed(1) + "%";
  const fmtNum = value => value === null || value === undefined || !Number.isFinite(Number(value))
    ? "—" : Number(value).toFixed(1);
  const signed = value => value === null || value === undefined || !Number.isFinite(Number(value))
    ? "—" : (Number(value) > 0 ? "+" : "") + Number(value).toFixed(1);
  const fmtDate = value => {
    if (!value) return "Not recorded";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Not recorded" : date.toLocaleString(undefined, {
      day:"2-digit", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit", timeZone:"UTC"
    }) + " UTC";
  };
  const source = window.CS2EDGE_MAP_POOL_DATA || {};
  const data = api.buildWorkspaceData(source);
  const matchups = Array.isArray(source.matchups) ? source.matchups : [];
  const teamById = new Map(data.teams.map(team => [team.id, team]));
  const rankById = new Map(data.ranked_teams.map(team => [team.id, team.rank]));

  function metric(label, value, note) {
    return '<article class="workspace-metric"><span>' + esc(label) + '</span><strong>' + esc(value) + '</strong><small>' + esc(note || "") + '</small></article>';
  }
  function sectionHeader(title, note, extra) {
    return '<div class="workspace-section-heading"><div><h2>' + esc(title) + '</h2><p>' + esc(note) + '</p></div>' + (extra || "") + '</div>';
  }
  function sourceLine() {
    return '<div class="workspace-source-line"><span><i></i> Source: ' + esc(data.source) + '</span><span>Lookback: ' + esc(data.lookback_days || "—") + ' days</span><span>Retrieved: ' + esc(fmtDate(data.collected_at)) + '</span></div>';
  }
  function noData(title, detail) {
    return '<div class="workspace-empty"><strong>' + esc(title) + '</strong><p>' + esc(detail) + '</p></div>';
  }
  function mapEdgeText(signal) {
    if (signal.edge === "team") return signal.team_a + " edge";
    if (signal.edge === "opponent") return signal.team_b + " edge";
    return "Even";
  }
  function matchupButton(id, label) {
    return id ? '<button class="workspace-link" data-open-match="' + esc(id) + '">' + esc(label || "Open matchup") + ' →</button>' : '<span class="workspace-muted">No linked fixture</span>';
  }

  function renderAnalytics() {
    const host = $("#analyticsWorkspace");
    if (!host) return;
    const rated = data.map_signals.length;
    const strong = data.map_signals.filter(row => Math.abs(row.score) >= 8).length;
    const confidence = {
      high: data.map_signals.filter(row => row.confidence === "high").length,
      medium: data.map_signals.filter(row => row.confidence === "medium").length,
      low: data.map_signals.filter(row => row.confidence === "low").length
    };
    const signals = data.map_signals.slice(0, 8);
    host.innerHTML =
      '<div class="workspace-metric-grid">' +
      metric("Collected matchups", data.collected_matchups, data.eligible_matchups ? data.collected_matchups + " of " + data.eligible_matchups + " eligible" : "Provider comparison records") +
      metric("Teams covered", data.team_count, "Distinct team IDs in collected comparisons") +
      metric("Map records", data.map_records, "Unique team × map samples") +
      metric("Maps played in samples", data.maps_played, "Sum across unique team-map records") +
      '</div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("Map advantage signals", "Experimental map-level comparisons from the collected 90-day samples. These are not match or series predictions.", '<span class="workspace-tag">EXPERIMENTAL INDEX</span>') +
      (signals.length ? '<div class="workspace-signal-grid">' + signals.map(row =>
        '<article class="workspace-signal-card">' +
        '<div class="workspace-signal-top"><span class="workspace-map-name">' + esc(row.map) + '</span><span class="workspace-edge ' + (row.edge === "team" ? "edge-a" : row.edge === "opponent" ? "edge-b" : "edge-even") + '">' + esc(mapEdgeText(row)) + '</span></div>' +
        '<div class="workspace-signal-teams">' + esc(row.team_a) + '<span>vs</span>' + esc(row.team_b) + '</div>' +
        '<div class="workspace-signal-score">' + (row.score > 0 ? "+" : "") + fmtNum(row.score) + '<small>index · Team A perspective</small></div>' +
        '<div class="workspace-signal-meta"><span>Sample ' + row.sample_a + ' / ' + row.sample_b + '</span><span>' + esc(row.confidence) + ' confidence</span></div>' +
        matchupButton(row.match_id, "Inspect match") +
        '</article>'
      ).join("") + '</div>' : noData("No calculated map signals yet", "The map comparison collector has not returned any map records with a valid CS2EDGE assessment.")) +
      '</section>' +
      '<div class="workspace-two-col">' +
      '<section class="panel workspace-panel">' + sectionHeader("Model coverage", "Current evidence available to the analysis layer") +
      '<div class="workspace-coverage-list">' +
      '<div><span>Calculated map assessments</span><b>' + rated + '</b></div>' +
      '<div><span>Signals with |index| ≥ 8</span><b>' + strong + '</b></div>' +
      '<div><span>High / medium / low confidence</span><b>' + confidence.high + ' / ' + confidence.medium + ' / ' + confidence.low + '</b></div>' +
      '<div><span>Map records with at least 5 maps</span><b>' + data.rated_map_records + '</b></div>' +
      '</div></section>' +
      '<section class="panel workspace-panel">' + sectionHeader("Data boundaries", "What the current collection does and does not establish") +
      '<ul class="workspace-boundaries"><li>Map win rate, round differential and veto frequencies are source measurements.</li><li>The experimental index shrinks small samples but does not adjust for opponent strength.</li><li>Roster changes, player statistics, round events and official match vetoes are not in this dataset.</li><li>Missing values remain unavailable; they are not treated as zero.</li></ul></section>' +
      '</div>' + sourceLine();
  }

  function renderTeams() {
    const host = $("#teamsWorkspace");
    if (!host) return;
    const query = state.teamQuery.trim().toLowerCase();
    const rows = data.teams.filter(team => (team.name + " " + team.id).toLowerCase().includes(query));
    host.innerHTML =
      '<div class="workspace-toolbar"><label class="workspace-search"><span>⌕</span><input id="workspaceTeamSearch" type="search" value="' + esc(state.teamQuery) + '" placeholder="Search collected teams" /></label><span class="workspace-muted">' + rows.length + ' of ' + data.team_count + ' teams</span></div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("Collected team profiles", "Profiles are assembled from unique team × map records; duplicate appearances across matchups are not double-counted.") +
      (rows.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>TEAM</th><th>MAPS PLAYED</th><th>MAP WIN RATE</th><th>AVG ROUND DIFF / MAP</th><th>MAPS WITH ≥5 GAMES</th><th>COLLECTED MATCHUPS</th><th></th></tr></thead><tbody>' +
      rows.map(team => '<tr><td><strong>' + esc(team.name) + '</strong><small>' + esc(team.id) + '</small></td><td>' + team.maps_played + '</td><td><strong>' + fmtPct(team.win_rate_pct) + '</strong></td><td>' + signed(team.avg_round_diff) + '</td><td>' + team.rated_maps + ' / ' + team.map_records + '</td><td>' + team.matchup_count + '</td><td>' + matchupButton(team.match_ids[0], "View") + '</td></tr>').join("") +
      '</tbody></table></div>' : noData("No matching teams", "Try another team name or clear the search.")) +
      '</section>' +
      '<section class="panel workspace-panel">' + sectionHeader("Team profile detail", "Choose a team in the table to inspect its matchup. Map-level records are available in the match analysis view.") +
      '<div class="workspace-note">This directory currently covers only teams present in collected matchup comparisons. It is not a complete CS2 team directory and does not imply a global team ranking.</div></section>' +
      sourceLine();
  }

  function renderMaps() {
    const host = $("#mapsWorkspace");
    if (!host) return;
    const selected = data.maps.find(map => map.name === state.selectedMap) || data.maps[0] || null;
    if (selected) state.selectedMap = selected.name;
    const cards = data.maps.map(map =>
      '<button class="workspace-map-card ' + (selected && selected.name === map.name ? "selected" : "") + '" data-map-select="' + esc(map.name) + '">' +
      '<span>' + esc(map.name) + '</span><strong>' + fmtPct(map.win_rate_pct) + '</strong><small>' + map.maps_played + ' maps · ' + map.teams_with_data + ' teams</small></button>'
    ).join("");
    const records = selected ? selected.records.filter(row => row.played > 0) : [];
    host.innerHTML =
      '<div class="workspace-map-grid">' + (cards || noData("No map samples", "No map-pool comparisons have been collected.")) + '</div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader(selected ? selected.name + " · team samples" : "Map detail", "Unique team records from the current provider lookback window. Sample size is shown beside every rate.") +
      (records.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>TEAM</th><th>MAPS</th><th>RECORD</th><th>WIN RATE</th><th>AVG ROUND DIFF</th><th>PICK RATE</th><th>BAN RATE</th><th></th></tr></thead><tbody>' +
      records.map(row => '<tr><td><strong>' + esc(row.team_name) + '</strong><small>vs ' + esc(row.opponent_name || "multiple teams") + '</small></td><td>' + row.played + '</td><td>' + row.wins + '-' + row.losses + '</td><td><strong>' + fmtPct(row.win_rate_pct) + '</strong></td><td>' + signed(row.avg_round_diff) + '</td><td>' + fmtPct(row.pick_rate_pct) + '<small>n=' + row.veto_sample_matches + '</small></td><td>' + fmtPct(row.ban_rate_pct) + '<small>n=' + row.veto_sample_matches + '</small></td><td>' + matchupButton(row.match_id, "View") + '</td></tr>').join("") +
      '</tbody></table></div>' : noData("No played-map samples", "The selected map has no recorded map results in the collected comparison set.")) +
      '</section>' +
      '<div class="workspace-note">Map-level win rates are weighted by recorded maps played. Teams are deduplicated across matchup comparisons. This is a partial collected sample, not the complete global map pool.</div>' +
      sourceLine();
  }

  function renderRankings() {
    const host = $("#rankingsWorkspace");
    if (!host) return;
    const ranked = data.ranked_teams;
    host.innerHTML =
      '<div class="workspace-metric-grid">' +
      metric("Provisionally ranked", ranked.length, "Minimum 10 recorded maps per team") +
      metric("Teams below sample threshold", data.unranked_teams.length, "Shown separately, not silently excluded") +
      metric("Lookback window", data.lookback_days ? data.lookback_days + " days" : "—", "Provider map-pool comparison") +
      metric("Ranking type", "Map form", "Not global team strength or official ranking") +
      '</div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("CS2EDGE map-pool table", "Sorted by 90-day weighted map win rate. This descriptive table is not an Elo rating or a match prediction.", '<span class="workspace-tag">PROVISIONAL · MIN 10 MAPS</span>') +
      (ranked.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>RANK</th><th>TEAM</th><th>MAPS</th><th>W-L</th><th>WIN RATE</th><th>AVG ROUND DIFF / MAP</th><th>MAPS WITH ≥5 GAMES</th><th></th></tr></thead><tbody>' +
      ranked.map(team => '<tr><td><span class="workspace-rank">' + team.rank + '</span></td><td><strong>' + esc(team.name) + '</strong></td><td>' + team.maps_played + '</td><td>' + team.wins + '-' + team.losses + '</td><td><strong>' + fmtPct(team.win_rate_pct) + '</strong></td><td>' + signed(team.avg_round_diff) + '</td><td>' + team.rated_maps + '</td><td>' + matchupButton(team.match_ids[0], "View") + '</td></tr>').join("") +
      '</tbody></table></div>' : noData("Not enough collected data to rank teams", "No team has reached the 10-map minimum in the current comparison set.")) +
      '</section>' +
      '<section class="panel workspace-panel">' + sectionHeader("Below minimum sample", "These teams are visible for transparency but are not assigned a rank.") +
      (data.unranked_teams.length ? '<div class="workspace-chip-list">' + data.unranked_teams.map(team => '<span>' + esc(team.name) + ' · ' + team.maps_played + ' maps</span>').join("") + '</div>' : '<p class="workspace-muted">None</p>') +
      '</section>' +
      '<div class="workspace-note">Ranking methodology: aggregate unique map wins and losses over the provider&#39;s 90-day window, then sort by weighted win rate, average round differential and sample size. It does not account for opponent strength, roster quality, LAN status or match importance.</div>' +
      sourceLine();
  }

  function renderDashboardSummary() {
    const analyzed = $("#dashboardAnalyzedCount");
    const analyzedNote = $("#dashboardAnalyzedNote");
    const edgeCount = $("#dashboardEdgeCount");
    const edgeNote = $("#dashboardEdgeNote");
    const coverage = $("#dashboardCoverageCount");
    const coverageNote = $("#dashboardCoverageNote");
    const strongSignals = data.map_signals.filter(row => Math.abs(row.score) >= 8).length;
    if (analyzed) analyzed.textContent = String(data.collected_matchups);
    if (analyzedNote) analyzedNote.textContent = "Matchup comparisons with map-pool data";
    if (edgeCount) edgeCount.textContent = String(strongSignals);
    if (edgeNote) edgeNote.textContent = "Experimental index signals · not match predictions";
    if (coverage) coverage.textContent = data.eligible_matchups
      ? data.collected_matchups + " / " + data.eligible_matchups
      : String(data.collected_matchups);
    if (coverageNote) coverageNote.textContent = "Collected / eligible provider comparisons";
    const status = $(".data-status");
    if (status) {
      status.innerHTML = '<i></i> Fixture feed connected · map data partial';
      status.classList.add("is-connected");
      status.setAttribute("title", "Upcoming fixtures are connected; map-pool comparisons cover only the collected subset.");
    }
  }

  function renderAll() {
    renderDashboardSummary();
    renderAnalytics();
    renderTeams();
    renderMaps();
    renderRankings();
  }

  document.addEventListener("click", event => {
    const nav = event.target.closest("[data-view]");
    if (nav && ["analytics", "teams", "maps", "rankings"].includes(nav.dataset.view)) {
      renderAll();
      return;
    }
    const mapButton = event.target.closest("[data-map-select]");
    if (mapButton) {
      state.selectedMap = mapButton.dataset.mapSelect;
      renderMaps();
    }
  });
  document.addEventListener("input", event => {
    if (event.target && event.target.id === "workspaceTeamSearch") {
      state.teamQuery = event.target.value;
      const cursor = event.target.selectionStart;
      renderTeams();
      const next = $("#workspaceTeamSearch");
      if (next) { next.focus(); next.setSelectionRange(cursor, cursor); }
    }
  });
  renderAll();
})();
