(function () {
  "use strict";
  const api = window.CS2EDGE_WORKSPACE;
  if (!api || typeof api.buildWorkspaceData !== "function") return;

  const state = { teamQuery: "", rankQuery: "", selectedMap: null };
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
  const teamStatsPayload = window.CS2EDGE_TEAM_STATS_DATA || {};
  const teamStatsById = teamStatsPayload.teams && typeof teamStatsPayload.teams === "object" ? teamStatsPayload.teams : {};
  const worldRanking = window.CS2EDGE_WORLD_RANKING_DATA || {};
  const worldRankRows = Array.isArray(worldRanking.teams) ? worldRanking.teams : [];
  const worldRankById = new Map(worldRankRows.map(row => [row.team_id, row]));
  const matchups = Array.isArray(source.matchups) ? source.matchups : [];
  const teamById = new Map(data.teams.map(team => [team.id, team]));
  const rankById = new Map(data.ranked_teams.map(team => [team.id, team.rank]));
  const opponentHistoryPayload = window.CS2EDGE_OPPONENT_HISTORY || {};
  const opponentHistoryById = opponentHistoryPayload.teams && typeof opponentHistoryPayload.teams === "object"
    ? opponentHistoryPayload.teams : {};
  const opponentAnalysis = window.CS2EDGE_OPPONENT_ANALYSIS || null;
  function isCompetitiveHistoryMatch(row) {
    return Boolean(row && !row.is_forfeit && row.result_type !== "forfeit" &&
      (row.team_result === "W" || row.team_result === "L"));
  }
  function historyStats(teamId) {
    const record = opponentHistoryById[teamId];
    const matches = record && Array.isArray(record.matches) ? record.matches : [];
    const competitiveMatches = matches.filter(isCompetitiveHistoryMatch);
    const forfeits = matches.filter(row => row.is_forfeit || row.result_type === "forfeit").length;
    const wins = competitiveMatches.filter(row => row.team_result === "W").length;
    const losses = competitiveMatches.filter(row => row.team_result === "L").length;
    const maps = competitiveMatches.flatMap(row => Array.isArray(row.maps) ? row.maps : []);
    const mapWins = maps.filter(row => row.result === "W").length;
    const mapLosses = maps.filter(row => row.result === "L").length;
    const recencySummary = opponentAnalysis && typeof opponentAnalysis.summarize === "function"
      ? opponentAnalysis.summarize(matches, opponentHistoryPayload.collected_at, 30) : null;
    const datedMatches = competitiveMatches.filter(row => row.played_at && !Number.isNaN(Date.parse(row.played_at))).length;
    const uniqueOpponents = new Set(competitiveMatches.map(row => row.opponent_id).filter(Boolean)).size;
    const rankedOpponents = competitiveMatches.filter(row => Number.isFinite(Number(row.opponent_world_ranking)) && Number(row.opponent_world_ranking) > 0).length;
    return {
      matches, matchCount: matches.length, competitiveCount: competitiveMatches.length, forfeits, wins, losses, maps: maps.length,
      mapWins, mapLosses, datedMatches, uniqueOpponents, rankedOpponents,
      latestPlayed: recencySummary ? recencySummary.latestPlayed : null,
      form: recencySummary ? recencySummary.recentForm : competitiveMatches.slice(0, 5).map(row => row.team_result)
    };
  }
  function opponentHistoryCoverage() {
    return Object.entries(opponentHistoryById).map(([id, record]) => ({
      id, name: record.team_name || id, stats: historyStats(id)
    })).filter(row => row.stats.matchCount > 0);
  }
  function sharedOpponentRows() {
    const teams = opponentHistoryCoverage();
    if (teams.length < 2) return [];
    const opponentSets = teams.map(team => new Set(team.stats.matches.filter(isCompetitiveHistoryMatch).map(match => match.opponent_id).filter(Boolean)));
    const commonIds = [...opponentSets[0]].filter(id => opponentSets.every(set => set.has(id)));
    return commonIds.map(id => {
      const appearances = teams.map(team => ({
        name: team.name,
        matches: team.stats.matches.filter(match => match.opponent_id === id)
      }));
      return { id, opponent: appearances[0].matches[0]?.opponent_name || id, appearances };
    }).sort((a, b) => a.opponent.localeCompare(b.opponent));
  }
  function opponentRecord(matches) {
    const competitive = matches.filter(isCompetitiveHistoryMatch);
    const maps = competitive.flatMap(row => Array.isArray(row.maps) ? row.maps : []);
    const scoredMaps = maps.filter(row =>
      row.rounds_for !== null && row.rounds_for !== undefined && row.rounds_for !== "" &&
      row.rounds_against !== null && row.rounds_against !== undefined && row.rounds_against !== "" &&
      Number.isFinite(Number(row.rounds_for)) && Number.isFinite(Number(row.rounds_against)));
    const dates = competitive.map(row => Date.parse(row.played_at)).filter(Number.isFinite);
    const mapWins = maps.filter(row => row.result === "W").length;
    const mapLosses = maps.filter(row => row.result === "L").length;
    const roundsFor = scoredMaps.reduce((sum, row) => sum + Number(row.rounds_for), 0);
    const roundsAgainst = scoredMaps.reduce((sum, row) => sum + Number(row.rounds_against), 0);
    return {
      matches: competitive.length,
      wins: competitive.filter(row => row.team_result === "W").length,
      losses: competitive.filter(row => row.team_result === "L").length,
      mapWins, mapLosses,
      mapWinRate: mapWins + mapLosses ? mapWins / (mapWins + mapLosses) * 100 : null,
      scoredMaps: scoredMaps.length,
      roundsFor, roundsAgainst, roundDiff: scoredMaps.length ? roundsFor - roundsAgainst : null,
      latestPlayed: dates.length ? new Date(Math.max(...dates)).toISOString() : null,
      forfeits: matches.filter(row => row.is_forfeit || row.result_type === "forfeit").length
    };
  }
  function sharedOpponentComparison() {
    if (!opponentAnalysis || typeof opponentAnalysis.compareSharedOpponents !== "function") return null;
    return opponentAnalysis.compareSharedOpponents(
      opponentHistoryById,
      opponentHistoryPayload.collected_at,
      30
    );
  }
  function opponentRecordText(record) {
    return record.matches + " matches · " + record.wins + "–" + record.losses +
      " · maps " + record.mapWins + "–" + record.mapLosses +
      (record.mapWinRate === null ? "" : " (" + record.mapWinRate.toFixed(0) + "%)") +
      " · rounds " + (record.roundDiff === null ? "—" : (record.roundDiff > 0 ? "+" : "") + record.roundDiff) +
      " · last " + (record.latestPlayed ? fmtDate(record.latestPlayed) : "date n/a") +
      (record.forfeits ? " · " + record.forfeits + " FF excluded" : "");
  }
  function opponentRecordHtml(matches) {
    const base = opponentRecordText(opponentRecord(matches));
    if (!opponentAnalysis || typeof opponentAnalysis.summarize !== "function") return esc(base);
    const recent = opponentAnalysis.summarize(matches, opponentHistoryPayload.collected_at, 30);
    const weighted = recent.weightedWinRate === null ? "n/a" : recent.weightedWinRate.toFixed(0) + "%";
    const effective = recent.effectiveSample === null ? "—" : recent.effectiveSample.toFixed(1);
    return esc(base) + '<small>30d half-life: ' + esc(weighted) + ' · effective n ' + esc(effective) +
      ' · dated ' + recent.datedMatches + '/' + recent.matches + ' · ' + esc(recent.freshness) + '</small>';
  }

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
      '<div><span>World ranking rows loaded</span><b>' + worldRankRows.length + ' / ' + (worldRanking.total_teams || "—") + '</b></div>' +
      '<div><span>Matchup teams with world rank</span><b>' + data.teams.filter(team => worldRankById.has(team.id)).length + ' / ' + data.team_count + '</b></div>' +
      '<div><span>Team side/economy profiles</span><b>' + data.teams.filter(team => teamStatsById[team.id]?.data_available).length + ' / ' + data.team_count + '</b></div>' +
      '</div></section>' +
      '<section class="panel workspace-panel">' + sectionHeader("Data boundaries", "What the current collection does and does not establish") +
      '<ul class="workspace-boundaries"><li>Map win rate, round differential and veto frequencies are source measurements.</li><li>The experimental index shrinks small samples but does not adjust for opponent strength.</li><li>Roster changes, player statistics, round events and official match vetoes are not in this dataset.</li><li>Missing values remain unavailable; they are not treated as zero.</li></ul></section>' +
      '</div>' +
      (function () {
        const comparison = sharedOpponentComparison();
        if (!comparison || comparison.teams.length < 2 || !comparison.commonOpponentCount) return "";
        const left = comparison.teams[0];
        const right = comparison.teams[1];
        const difference = comparison.weightedWinRateDifference;
        const differenceText = difference === null ? "Not enough dated results on both sides" :
          (difference > 0 ? "+" : "") + difference.toFixed(1) + " pp · " + left.name + " perspective";
        return '<section class="panel workspace-panel">' +
          sectionHeader("Shared-opposition comparison", "Both teams are compared only on competitive matches against opponents present in both collected histories. The same 30-day half-life is applied to dated results.") +
          '<div class="workspace-metric-grid">' +
          metric(left.name + " · shared opponents", left.summary.wins + "–" + left.summary.losses, left.summary.matches + " matches · " + left.summary.datedMatches + " dated") +
          metric(right.name + " · shared opponents", right.summary.wins + "–" + right.summary.losses, right.summary.matches + " matches · " + right.summary.datedMatches + " dated") +
          metric(left.name + " · weighted win rate", fmtPct(left.summary.weightedWinRate), "30-day half-life · effective n " + fmtNum(left.summary.effectiveSample)) +
          metric(right.name + " · weighted win rate", fmtPct(right.summary.weightedWinRate), "30-day half-life · effective n " + fmtNum(right.summary.effectiveSample)) +
          '</div><div class="workspace-note">Common opponents: ' + comparison.commonOpponentCount + '. Weighted-rate difference: ' + esc(differenceText) + '. This is a descriptive comparison of the two teams’ results against the same opponent set, not an opponent-strength adjustment or a match prediction. Date coverage: ' +
          left.summary.datedMatches + '/' + left.summary.matches + ' vs ' + right.summary.datedMatches + '/' + right.summary.matches + '.</div></section>';
      })() +
      '<section class="panel workspace-panel">' +
      sectionHeader("Opponent history & common opposition", "Shared-opponent results include a 30-day half-life recency-weighted win rate, effective sample size and date coverage. This describes each collected team’s results against that opponent; it is not the opponent’s own strength rating.") +
      (opponentHistoryCoverage().length ? '<div class="workspace-coverage-list">' +
        opponentHistoryCoverage().map(team => '<div><span><strong>' + esc(team.name) + '</strong> · ' + team.stats.matchCount + ' records · ' + team.stats.competitiveCount + ' played · ' + team.stats.uniqueOpponents + ' unique opponents · dates ' + team.stats.datedMatches + '/' + team.stats.competitiveCount + ' · rank fields ' + team.stats.rankedOpponents + '/' + team.stats.competitiveCount + ' · ' + team.stats.forfeits + ' forfeits excluded · last five ' + (team.stats.form.join(" ") || "—") + '</span><b>' + team.stats.wins + '–' + team.stats.losses + ' · maps ' + team.stats.mapWins + '–' + team.stats.mapLosses + '</b></div>').join("") +
        '<div><span>Shared opponents across collected teams</span><b>' + sharedOpponentRows().length + '</b></div>' +
        '</div>' +
        (sharedOpponentRows().length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>COMMON OPPONENT</th>' + opponentHistoryCoverage().map(team => '<th>' + esc(team.name.toUpperCase()) + '</th>').join("") + '</tr></thead><tbody>' +
          sharedOpponentRows().map(row => '<tr><td><strong>' + esc(row.opponent) + '</strong></td>' + row.appearances.map(item => '<td>' + opponentRecordHtml(item.matches) + '</td>').join("") + '</tr>').join("") +
          '</tbody></table></div>' : '') :
        noData("Opponent history not collected", "Run the manual, quota-capped opponent-history workflow when API quota is available.")) +
      '<div class="workspace-note">Coverage is partial and limited to teams selected by the collector. Unique-opponent counts show breadth, date coverage flags missing timestamps, and ranking-field coverage shows how often the provider supplied a ranking value; none proves opponent quality. Match counts, map counts and recent form are source records, not a strength rating. The 30-day half-life value weights only dated matches at or before the dataset collection timestamp; effective sample size reflects the resulting weights, not additional matches. Ranking fields in historical records are not treated as time-correct historical rankings.</div>' +
      '</section>' + sourceLine();
  }

  function renderTeams() {
    const host = $("#teamsWorkspace");
    if (!host) return;
    const query = state.teamQuery.trim().toLowerCase();
    const rows = data.teams.filter(team => (team.name + " " + team.id).toLowerCase().includes(query));
    const enrichedCount = data.teams.filter(team => teamStatsById[team.id]?.data_available).length;
    const hltv = window.CS2EDGE_HLTV_DATA || {};
    const hltvTeams = Array.isArray(hltv.teams) ? hltv.teams : [];
    const hltvPlayers = Array.isArray(hltv.players) ? hltv.players : [];
    const hltvTeamRows = hltvTeams.filter(team => (team.name + " " + (team.region || "")).toLowerCase().includes(query));
    host.innerHTML =
      '<div class="workspace-metric-grid">' +
      metric("Teams in matchup data", data.team_count, "Distinct teams from collected comparisons") +
      metric("Team profiles enriched", enrichedCount, "legacy Cito team map-stats records collected so far") +
      metric("World-ranked teams", data.teams.filter(team => worldRankById.has(team.id)).length, "Matched by provider team ID") +
      metric("Team stats refreshed", teamStatsPayload.collected_at ? fmtDate(teamStatsPayload.collected_at) : "Pending", "Latest collection batch") +
      '</div>' +
      '<div class="workspace-toolbar"><label class="workspace-search"><span>⌕</span><input id="workspaceTeamSearch" type="search" value="' + esc(state.teamQuery) + '" placeholder="Search collected teams" /></label><span class="workspace-muted">' + rows.length + ' of ' + data.team_count + ' teams</span></div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("Collected team profiles", "Map samples are deduplicated by team and map. CT/T and economy columns come from the separate legacy Cito team-stats endpoint and remain blank until collected.") +
      (rows.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>TEAM</th><th>WORLD RANK</th><th>MAPS PLAYED</th><th>MAP WIN RATE</th><th>CT WIN RATE</th><th>T WIN RATE</th><th>PISTOL WIN RATE</th><th>AVG ROUND DIFF / MAP</th><th>HISTORY</th><th></th></tr></thead><tbody>' +
      rows.map(team => {
        const profile = teamStatsById[team.id] || {};
        const economy = profile.side_economy || {};
        const world = worldRankById.get(team.id);
        return '<tr><td><strong>' + esc(team.name) + '</strong><small>' + esc(team.id) + '</small></td><td>' + (world ? '<strong>#' + world.rank + '</strong>' : '—') + '</td><td>' + team.maps_played + '</td><td><strong>' + fmtPct(team.win_rate_pct) + '</strong></td><td>' + fmtPct(economy.ct_win_percent) + '</td><td>' + fmtPct(economy.t_win_percent) + '</td><td>' + fmtPct(economy.pistol_win_percent) + '</td><td>' + signed(team.avg_round_diff) + '</td><td>' + (historyStats(team.id).matchCount ? historyStats(team.id).competitiveCount + " played · " + historyStats(team.id).wins + "–" + historyStats(team.id).losses + " · maps " + historyStats(team.id).mapWins + "–" + historyStats(team.id).mapLosses + (historyStats(team.id).forfeits ? " · " + historyStats(team.id).forfeits + " FF excl." : "") + '<small>Form: ' + (historyStats(team.id).form.join(" ") || "—") + " · last " + (historyStats(team.id).latestPlayed ? fmtDate(historyStats(team.id).latestPlayed) : "date n/a") + '</small>' : "—") + '</td><td>' + matchupButton(team.match_ids[0], "View") + '</td></tr>';
      }).join("") +
      '</tbody></table></div>' : noData("No matching teams", "Try another team name or clear the search.")) +
      '</section>' +
      '<section class="panel workspace-panel">' + sectionHeader("Team profile data coverage", "Each team profile keeps its own retrieval timestamp and source availability.") +
      '<div class="workspace-note">The team directory currently contains teams from collected upcoming-match comparisons, not every CS2 organisation. Opponent history is a separate partial 90-day dataset and is shown only where team IDs match exactly. CT/T, pistol and economy fields are populated progressively by the daily, quota-capped collector. Player roster and player ratings are separate datasets and are not inferred from team map statistics.</div></section>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("HLTV exported team and player database", "Owner-supplied HLTV export fields are displayed separately from provider-ID-linked matchup statistics. No identity matching is guessed.") +
      '<div class="workspace-metric-grid">' +
      metric("HLTV teams", hltvTeams.length, hltv.collected_at ? "Snapshot · " + fmtDate(hltv.collected_at) : "No imported snapshot") +
      metric("HLTV players", hltvPlayers.length, "Player profile exports") +
      metric("HLTV match records", Number(hltv.match_count || 0), "Recent match exports") +
      metric("Source status", hltv.data_status || "not_imported", "HLTV export snapshot") +
      '</div>' +
      (hltvTeamRows.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>TEAM</th><th>REGION</th><th>WORLD</th><th>VALVE</th><th>3M WIN RATE</th><th>WIN STREAK</th><th>AVG AGE</th><th>MAP WIN RATES</th><th>ROSTER LINKS</th></tr></thead><tbody>' +
      hltvTeamRows.map(team => '<tr><td><strong>' + esc(team.name) + '</strong></td><td>' + esc(team.region || "—") + '</td><td>' + esc(team.world_ranking ?? "—") + '</td><td>' + esc(team.valve_ranking ?? "—") + '</td><td>' + fmtPct(team.winrate) + '</td><td>' + esc(team.current_winstreak ?? "—") + '</td><td>' + esc(team.average_player_age ?? "—") + '</td><td>' + esc(Object.entries(team.map_winrates || {}).filter(([,v]) => v !== null).map(([k,v]) => k + " " + v + "%").join(" · ") || "—") + '</td><td>' + (Array.isArray(team.player_urls) ? team.player_urls.length : 0) + ' player links</td></tr>').join("") +
      '</tbody></table></div>' : noData("No HLTV team export loaded", "Import team_data.csv to populate this independent HLTV team directory.")) +
      (hltvPlayers.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>PLAYER</th><th>TEAM</th><th>COUNTRY</th><th>AGE</th><th>RATING</th><th>K/D</th><th>ADR</th><th>KAST</th><th>IMPACT</th><th>CT/T ROLE DATA</th></tr></thead><tbody>' +
      hltvPlayers.filter(player => (player.name + " " + (player.team || "")).toLowerCase().includes(query)).slice(0,100).map(player => {
        const overall = player.overall || {};
        const ct = player["ct-side"] || {};
        const t = player["t-side"] || {};
        return '<tr><td><strong>' + esc(player.name) + '</strong></td><td>' + esc(player.team || "—") + '</td><td>' + esc(player.country || "—") + '</td><td>' + esc(player.age ?? "—") + '</td><td>' + esc(overall.rating ?? "—") + '</td><td>' + esc(overall.kd ?? "—") + '</td><td>' + esc(overall.adr ?? "—") + '</td><td>' + esc(overall.kast ?? "—") + '</td><td>' + esc(overall.impact ?? "—") + '</td><td>CT: ' + esc(ct.firepower?.overall ?? "—") + ' · T: ' + esc(t.firepower?.overall ?? "—") + '</td></tr>';
      }).join("") +
      '</tbody></table></div>' : noData("No HLTV player export loaded", "Import player_data.csv to display overall, opening, round, weapon and CT/T role statistics.")) +
      '<div class="workspace-note">HLTV exports include map win rates, player overall/opening/round/weapon statistics and CT/T role breakdowns. Values are shown as exported. The upstream player script calculates a rolling three-month stats URL at run time; this snapshot is not a per-match player-stat feed. Only the first 100 player rows are shown here to keep the page responsive; the complete array remains in the data snapshot.</div>' +
      '</section>' +
      sourceLine();
  }

  const MAP_ASSET_SLUGS = {
    Ancient:"de_ancient", Anubis:"de_anubis", Cache:"de_cache",
    Dust2:"de_dust2", Inferno:"de_inferno", Mirage:"de_mirage",
    Nuke:"de_nuke", Overpass:"de_overpass", Train:"de_train", Vertigo:"de_vertigo"
  };
  const MAP_ASSET_BASE = "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/images/";

  function mapIconUrl(mapName) {
    const slug = MAP_ASSET_SLUGS[mapName];
    return slug ? MAP_ASSET_BASE + slug + ".png" : "";
  }

  function mapScreenshotUrl(mapName) {
    const slug = MAP_ASSET_SLUGS[mapName];
    return slug ? MAP_ASSET_BASE + "thumbs/" + slug + "_1_png.png" : "";
  }

  function renderMaps() {
    const host = $("#mapsWorkspace");
    if (!host) return;
    const selected = data.maps.find(map => map.name === state.selectedMap) || data.maps[0] || null;
    const hltv = window.CS2EDGE_HLTV_DATA || {};
    const hltvMatches = Array.isArray(hltv.matches) ? hltv.matches : [];
    const hltvMapStats = new Map();
    hltvMatches.forEach(match => (Array.isArray(match.maps) ? match.maps : []).forEach(map => {
      if (!map || !map.map) return;
      const key = String(map.map);
      if (!hltvMapStats.has(key)) hltvMapStats.set(key, { name: key, played: 0, team1Wins: 0, team2Wins: 0, picks: 0, bans: 0, scores: [] });
      const row = hltvMapStats.get(key);
      row.played++;
      if (map.winner === "team_1") row.team1Wins++;
      if (map.winner === "team_2") row.team2Wins++;
      if (map.picked_by === "team_1" || map.picked_by === "team_2") row.picks++;
      if (map.score) row.scores.push(String(map.score));
    }));
    const hltvMapRows = Array.from(hltvMapStats.values()).sort((a,b) => b.played-a.played || a.name.localeCompare(b.name));
    if (selected) state.selectedMap = selected.name;
    const cards = data.maps.map(map => {
      const screenshotUrl = mapScreenshotUrl(map.name);
      const iconUrl = mapIconUrl(map.name);
      const artUrl = screenshotUrl || iconUrl;
      return '<button class="workspace-map-card ' + (selected && selected.name === map.name ? "selected" : "") + '" data-map-select="' + esc(map.name) + '">' +
        (artUrl ? '<span class="workspace-map-art"><img src="' + artUrl + '" alt="' + esc(map.name) + ' in-game map view" loading="lazy"></span>' : '<span class="workspace-map-art workspace-map-art-fallback" aria-hidden="true">CS2</span>') +
        '<span class="workspace-map-card-name">' + esc(map.name) + '</span><strong>' + fmtPct(map.win_rate_pct) + '</strong><small>' + map.maps_played + ' maps · ' + map.teams_with_data + ' teams</small></button>';
    }).join("");
    const records = selected ? selected.records.filter(row => row.played > 0) : [];
    const selectedArt = selected ? (mapScreenshotUrl(selected.name) || mapIconUrl(selected.name)) : "";
    const visual = selected ? '<div class="workspace-map-feature">' +
      (selectedArt ? '<div class="workspace-map-feature-art"><img src="' + selectedArt + '" alt="' + esc(selected.name) + ' Counter-Strike 2 in-game map view"></div>' : '') +
      '<div class="workspace-map-feature-copy"><span class="workspace-tag">MAP REFERENCE</span><h3>' + esc(selected.name) + '</h3>' +
      '<p>Provider sample coverage: ' + selected.maps_played + ' maps across ' + selected.teams_with_data + ' teams. This is a partial sample, not a global map ranking.</p>' +
      '<a href="https://github.com/MurkyYT/cs2-map-icons" target="_blank" rel="noopener noreferrer">Map asset source and attribution ↗</a></div></div>' : "";
    host.innerHTML =
      '<section class="panel workspace-panel workspace-map-library">' +
      sectionHeader("Map reference library", "Select a map to inspect its collected team records. Map artwork is sourced from CS2 game assets; statistics remain from the connected provider.") +
      '<div class="workspace-map-grid">' + (cards || noData("No map samples", "No map-pool comparisons have been collected.")) + '</div>' +
      '</section>' +
      (visual ? '<section class="panel workspace-panel">' + visual + '</section>' : '') +
      '<section class="panel workspace-panel">' +
      sectionHeader(selected ? selected.name + " · team samples" : "Map detail", "Unique team records from the current provider lookback window. Sample size is shown beside every rate.") +
      (records.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>TEAM</th><th>MAPS</th><th>SAMPLE QUALITY</th><th>RECORD</th><th>WIN RATE</th><th>AVG ROUND DIFF</th><th>CT WIN RATE</th><th>T WIN RATE</th><th>PISTOL WIN RATE</th><th>PICK RATE</th><th>BAN RATE</th><th>LAST PLAYED</th><th></th></tr></thead><tbody>' +
      records.map(row => {
        const teamMap = (teamStatsById[row.team_id]?.maps || []).find(item => String(item.map || "").toLowerCase() === String(row.map || "").toLowerCase()) || {};
        const vetoAvailable = Number.isInteger(row.veto_sample_matches) && row.veto_sample_matches > 0;
        const pickRate = vetoAvailable && Number.isFinite(row.pick_rate_pct) ? fmtPct(row.pick_rate_pct) : "—";
        const banRate = vetoAvailable && Number.isFinite(row.ban_rate_pct) ? fmtPct(row.ban_rate_pct) : "—";
        const lastPlayed = row.freshness_days === null ? "Date unavailable" : row.freshness_days + "d ago";
        return '<tr><td><strong>' + esc(row.team_name) + '</strong><small>vs ' + esc(row.opponent_name || "multiple teams") + '</small></td><td>' + row.played + '</td><td>' + esc(row.sample_quality) + '</td><td>' + row.wins + '-' + row.losses + '</td><td><strong>' + fmtPct(row.win_rate_pct) + '</strong></td><td>' + signed(row.avg_round_diff) + '</td><td>' + fmtPct(teamMap.ct_win_percent) + '</td><td>' + fmtPct(teamMap.t_win_percent) + '</td><td>' + fmtPct(teamMap.pistol_win_percent) + '</td><td>' + pickRate + '<small>' + (vetoAvailable ? 'n=' + row.veto_sample_matches : 'no sample') + '</small></td><td>' + banRate + '<small>' + (vetoAvailable ? 'n=' + row.veto_sample_matches : 'no sample') + '</small></td><td>' + esc(lastPlayed) + '<small>' + esc(row.freshness_status) + '</small></td><td>' + matchupButton(row.match_id, "View") + '</td></tr>';
      }).join("") +
      '</tbody></table></div>' : noData("No played-map samples", "The selected map has no recorded map results in the collected comparison set.")) +
      '</section>' +
      '<div class="workspace-note">Sample quality is a volume label only: insufficient (&lt;5), limited (5–9), developing (10–19), strong (20+). It does not measure opponent quality or statistical certainty. Veto rates are hidden when the provider supplies no veto sample. Last-played freshness is measured against the dataset collection timestamp; unknown dates are never treated as recent. This remains a partial collected sample, not the complete global map pool. Map icons are Valve game assets served via the CS2 Map Icons repository; rights remain with Valve.</div>' +
      (hltvMapRows.length ? '<section class="panel workspace-panel">' +
      sectionHeader("HLTV match-map results", "Aggregated only from imported recent_match_data.csv map rows. Win counts include only rows with a recorded team_1/team_2 winner; no map strength is inferred from incomplete samples.") +
      '<div class="workspace-metric-grid">' +
      metric("HLTV matches imported", hltvMatches.length, "Recent result export") +
      metric("Map results", hltvMapRows.reduce((sum,row) => sum + row.played, 0), "Rows with a map name") +
      metric("Distinct maps", hltvMapRows.length, "Observed in imported matches") +
      metric("Map outcomes recorded", hltvMapRows.reduce((sum,row) => sum + row.team1Wins + row.team2Wins, 0), "Winner explicitly present") +
      '</div><div class="table-wrap"><table class="workspace-table"><thead><tr><th>MAP</th><th>PLAYED</th><th>TEAM 1 WINS</th><th>TEAM 2 WINS</th><th>WINNER KNOWN</th><th>MAP PICK KNOWN</th></tr></thead><tbody>' +
      hltvMapRows.map(row => '<tr><td><strong>' + esc(row.name) + '</strong></td><td>' + row.played + '</td><td>' + row.team1Wins + '</td><td>' + row.team2Wins + '</td><td>' + (row.team1Wins + row.team2Wins) + '</td><td>' + row.picks + '</td></tr>').join("") +
      '</tbody></table></div></section>' : '') +
      sourceLine();
  }

  function renderRankings() {
    const host = $("#rankingsWorkspace");
    if (!host) return;
    const ranked = data.ranked_teams;
    const query = state.rankQuery.trim().toLowerCase();
    const sourceRows = worldRankRows.filter(row => (row.team_name + " " + row.team_id + " " + (row.region || "")).toLowerCase().includes(query));
    const linkedTeams = data.teams.filter(team => worldRankById.has(team.id)).length;
    host.innerHTML =
      '<div class="workspace-metric-grid">' +
      metric("World ranking date", worldRanking.ranking_date || "Not collected", "legacy Cito source publication date") +
      metric("Teams in current snapshot", worldRanking.returned_teams || 0, "Top " + (worldRanking.requested_limit || 100) + " rows collected") +
      metric("Total source teams", worldRanking.total_teams || "—", "Provider-reported ranking size") +
      metric("Matchup teams found", linkedTeams, "Current collected matchup teams matched by team ID") +
      '</div>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("legacy Cito world team ranking", "Source ranking from legacy Cito. It is kept separate from CS2EDGE's experimental map-pool table and is not labelled as Valve VRS.", '<span class="workspace-tag">SOURCE RANKING</span>') +
      '<div class="workspace-toolbar"><label class="workspace-search"><span>⌕</span><input id="worldRankingSearch" type="search" value="' + esc(state.rankQuery) + '" placeholder="Search world ranking" /></label><span class="workspace-muted">' + sourceRows.length + ' of ' + worldRankRows.length + ' returned teams</span></div>' +
      (sourceRows.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>RANK</th><th>TEAM</th><th>POINTS</th><th>CHANGE</th><th>REGION</th><th>RANKING DATE</th><th></th></tr></thead><tbody>' +
      sourceRows.map(row => {
        const localTeam = teamById.get(row.team_id);
        const change = row.change === null || row.change === undefined ? "—" : (row.change > 0 ? "+" : "") + row.change;
        return '<tr><td><span class="workspace-rank">' + row.rank + '</span></td><td><strong>' + esc(row.team_name) + '</strong><small>' + esc(row.team_tag || row.team_id) + '</small></td><td>' + (row.points === null ? "—" : Number(row.points).toLocaleString()) + '</td><td>' + esc(change) + '</td><td>' + esc(row.region) + '</td><td>' + esc(row.ranking_date || worldRanking.ranking_date) + '</td><td>' + (localTeam ? matchupButton(localTeam.match_ids[0], "View") : '<span class="workspace-muted">—</span>') + '</td></tr>';
      }).join("") +
      '</tbody></table></div>' : noData(worldRankRows.length ? "No teams match this search" : "World ranking not collected yet", "The daily rankings collector saves up to 100 source rows and keeps dated snapshots for future historical comparisons.")) +
      '<div class="workspace-note">Source: legacy Cito API world ranking. Snapshot retrieved ' + esc(fmtDate(worldRanking.retrieved_at)) + '. This page currently stores the first 100 rows; pagination beyond the top 100 is not yet collected. Historical ranking snapshots are retained separately.</div>' +
      '</section>' +
      '<div class="workspace-two-col">' +
      '<section class="panel workspace-panel">' +
      sectionHeader("CS2EDGE map-pool table", "Descriptive ranking from unique 90-day team × map samples. This is not an Elo rating or a match prediction.", '<span class="workspace-tag">EXPERIMENTAL</span>') +
      (ranked.length ? '<div class="table-wrap"><table class="workspace-table"><thead><tr><th>RANK</th><th>TEAM</th><th>MAPS</th><th>W-L</th><th>WIN RATE</th><th>AVG RD / MAP</th></tr></thead><tbody>' +
      ranked.map(team => '<tr><td><span class="workspace-rank">' + team.rank + '</span></td><td><strong>' + esc(team.name) + '</strong></td><td>' + team.maps_played + '</td><td>' + team.wins + '-' + team.losses + '</td><td><strong>' + fmtPct(team.win_rate_pct) + '</strong></td><td>' + signed(team.avg_round_diff) + '</td></tr>').join("") +
      '</tbody></table></div>' : noData("Not enough collected map samples", "No team has reached the 10-map minimum in the current comparison set.")) +
      '</section>' +
      '<section class="panel workspace-panel">' +
      sectionHeader("Below map sample minimum", "Visible for transparency; no provisional map rank assigned.") +
      (data.unranked_teams.length ? '<div class="workspace-chip-list">' + data.unranked_teams.map(team => '<span>' + esc(team.name) + ' · ' + team.maps_played + ' maps</span>').join("") + '</div>' : '<p class="workspace-muted">None</p>') +
      '<div class="workspace-note">Map-pool ordering uses weighted map win rate, then average round differential and sample size. It does not account for opponent strength, roster quality, LAN status or match importance.</div>' +
      '</section></div>' +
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
    if (event.target && event.target.id === "worldRankingSearch") {
      state.rankQuery = event.target.value;
      const cursor = event.target.selectionStart;
      renderRankings();
      const next = $("#worldRankingSearch");
      if (next) { next.focus(); next.setSelectionRange(cursor, cursor); }
      return;
    }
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
