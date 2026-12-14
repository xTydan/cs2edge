(function () {
  const originalRenderDetailTab = window.renderDetailTab;
  const pool = window.CS2EDGE_MAP_POOL_DATA || null;
  const teamStatsPayload = window.CS2EDGE_TEAM_STATS_DATA || null;
  const teamStatsById = teamStatsPayload && teamStatsPayload.teams ? teamStatsPayload.teams : {};
  const comparisons = pool && Array.isArray(pool.matchups) ? pool.matchups : [];
  const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  }[char]));
  const numeric = value => value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
  const pct = value => numeric(value) ? Number(value).toFixed(1) + "%" : "—";
  const signed = value => numeric(value) ? (Number(value) > 0 ? "+" : "") + Number(value).toFixed(1) : "—";
  const val = value => value === null || value === undefined ? "—" : String(value);

  function findMatch() {
    const a = document.querySelector("#detailTeamA")?.textContent.trim();
    const b = document.querySelector("#detailTeamB")?.textContent.trim();
    const direct = comparisons.find(item => item.team_a === a && item.team_b === b);
    if (direct) return direct;
    const reversed = comparisons.find(item => item.team_a === b && item.team_b === a);
    if (!reversed) return null;
    return {
      ...reversed, team_a: reversed.team_b, team_b: reversed.team_a,
      team_a_id: reversed.team_b_id, team_b_id: reversed.team_a_id,
      maps: (reversed.maps || []).map(row => ({
        ...row, team: row.opponent, opponent: row.team,
        head_to_head: { ...row.head_to_head, team_wins: row.head_to_head?.opponent_wins, opponent_wins: row.head_to_head?.team_wins },
        provider_edge: {
          ...row.provider_edge,
          edge: row.provider_edge?.edge === "team" ? "opponent" : row.provider_edge?.edge === "opponent" ? "team" : row.provider_edge?.edge,
          win_rate_diff_pct_points: numeric(row.provider_edge?.win_rate_diff_pct_points) ? -Number(row.provider_edge.win_rate_diff_pct_points) : null,
          avg_round_diff_diff: numeric(row.provider_edge?.avg_round_diff_diff) ? -Number(row.provider_edge.avg_round_diff_diff) : null
        },
        cs2edge_assessment: {
          ...row.cs2edge_assessment,
          score: numeric(row.cs2edge_assessment?.score) ? -Number(row.cs2edge_assessment.score) : null,
          edge: row.cs2edge_assessment?.edge === "team" ? "opponent" : row.cs2edge_assessment?.edge === "opponent" ? "team" : row.cs2edge_assessment?.edge
        }
      }))
    };
  }

  const MAP_ART_SLUGS = {
    Ancient:"de_ancient", Anubis:"de_anubis", Cache:"de_cache",
    Dust2:"de_dust2", Inferno:"de_inferno", Mirage:"de_mirage",
    Nuke:"de_nuke", Overpass:"de_overpass", Train:"de_train", Vertigo:"de_vertigo"
  };
  const MAP_ART_BASE = "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/images/thumbs/";
  function mapArtwork(mapName) {
    const slug = MAP_ART_SLUGS[String(mapName || "")];
    return slug ? MAP_ART_BASE + slug + "_1_png.png" : "";
  }

  function edgeLabel(edge, teamA, teamB) {
    if (edge === "team") return teamA;
    if (edge === "opponent") return teamB;
    if (edge === "even") return "Even";
    return "Insufficient sample";
  }

  function renderOverviewInsights(match) {
    const cards = document.querySelectorAll("#detailContent .detail-top-grid .detail-card");
    if (!cards.length) return;
    if (!match) {
      cards[0].innerHTML = '<h3>Match outlook</h3><p class="card-sub">No legacy Cito comparison is available for this fixture yet.</p><div class="overview-insight-value">Data pending</div><div class="overview-insight-note">No series probability is generated without a validated model.</div>';
      cards[1].innerHTML = '<h3>Map advantage</h3><p class="card-sub">Experimental map-level comparison</p><div class="overview-insight-value">—</div><div class="overview-insight-note">No matchup map data available.</div>';
      cards[2].innerHTML = '<h3>Data coverage</h3><p class="card-sub">Completeness of the legacy Cito map-pool feed</p><div class="overview-insight-value">—</div><div class="overview-insight-note">No source records available for this fixture.</div>';
      return;
    }
    const rows = Array.isArray(match.maps) ? match.maps : [];
    const teamA = esc(match.team_a || "Team A"), teamB = esc(match.team_b || "Team B");
    const counts = { team: 0, opponent: 0, even: 0, insufficient: 0 };
    rows.forEach(row => {
      const edge = row.provider_edge?.edge;
      if (edge === "team" || edge === "opponent" || edge === "even") counts[edge]++;
      else counts.insufficient++;
    });
    const decided = counts.team + counts.opponent + counts.even;
    const leadingTeam = counts.team > counts.opponent ? teamA : counts.opponent > counts.team ? teamB : null;
    const outlookHeadline = leadingTeam ? leadingTeam + " leads the source map comparison" : "No clear source-side leader";
    const outlookDetail = decided
      ? counts.team + " map edge(s) for " + teamA + ", " + counts.opponent + " for " + teamB + ", " + counts.even + " rated even; " + counts.insufficient + " without a source edge."
      : "legacy Cito has not supplied enough comparable map samples to identify a source-side edge.";
    cards[0].innerHTML =
      '<h3>Match outlook</h3><p class="card-sub">legacy Cito map-pool snapshot · not a series prediction</p>' +
      '<div class="overview-insight-value overview-insight-text">' + outlookHeadline + '</div>' +
      '<div class="overview-insight-note">' + outlookDetail + '</div>' +
      '<div class="overview-insight-foot">Series win probabilities are intentionally not shown: the match model is not validated.</div>';

    const scored = rows.filter(row => numeric(row.cs2edge_assessment?.score))
      .sort((a, b) => Math.abs(Number(b.cs2edge_assessment.score)) - Math.abs(Number(a.cs2edge_assessment.score)));
    if (scored.length) {
      const best = scored[0], assessment = best.cs2edge_assessment;
      const advantageTeam = assessment.edge === "team" ? teamA : assessment.edge === "opponent" ? teamB : "Even";
      cards[1].innerHTML =
        '<h3>Map advantage</h3><p class="card-sub">Largest experimental map-level signal</p>' +
        '<div class="overview-insight-value">' + esc(best.map) + '</div>' +
        '<div class="overview-insight-team">' + advantageTeam + ' · index ' + (Number(assessment.score) > 0 ? "+" : "") + Number(assessment.score).toFixed(1) + '</div>' +
        '<div class="overview-insight-note">' + esc(assessment.confidence || "unknown") + ' confidence. ' + esc(assessment.reason || "Descriptive only; not a match prediction.") + '</div>';
    } else {
      cards[1].innerHTML =
        '<h3>Map advantage</h3><p class="card-sub">Experimental map-level comparison</p>' +
        '<div class="overview-insight-value">Not enough data</div>' +
        '<div class="overview-insight-note">At least five played maps per team are required for an index on a map.</div>';
    }

    const poolSize = Array.isArray(match.current_pool) && match.current_pool.length ? match.current_pool.length : rows.length;
    const complete = rows.filter(row => {
      const a = row.team || {}, b = row.opponent || {};
      return ["played", "wins", "losses"].every(key => numeric(a[key]) && numeric(b[key]));
    }).length;
    const usable = rows.filter(row => numeric(row.team?.played) && numeric(row.opponent?.played) &&
      Number(row.team.played) >= 5 && Number(row.opponent.played) >= 5).length;
    const coverage = poolSize ? Math.round((complete / poolSize) * 100) : null;
    cards[2].innerHTML =
      '<h3>Data coverage</h3><p class="card-sub">legacy Cito map-pool record completeness</p>' +
      '<div class="overview-insight-value">' + (coverage === null ? "—" : coverage + "%") + '</div>' +
      '<div class="overview-insight-note">' + complete + ' of ' + poolSize + ' map records contain results for both teams; ' + usable + ' map(s) meet the minimum five-map sample on both sides.</div>' +
      '<div class="overview-insight-foot">Coverage measures returned source fields, not prediction accuracy or lineup completeness.</div>';
  }

  function renderComparison() {
    const match = findMatch();
    const card = [...document.querySelectorAll("#detailContent .detail-card")].find(element =>
      /map pool comparison|map-by-map performance/i.test(element.querySelector("h3")?.textContent || "")
    );
    if (!card) return;
    if (!match) {
      card.innerHTML = '<h3>Map-by-map performance</h3><p class="card-sub">No legacy Cito map-pool comparison has been collected for this fixture yet.</p>';
      return;
    }
    const teamA = esc(match.team_a || "Team A"), teamB = esc(match.team_b || "Team B");
    const rows = (match.maps || []).map(row => {
      const a = row.team || {}, b = row.opponent || {}, h = row.head_to_head || {};
      const provider = row.provider_edge || {}, model = row.cs2edge_assessment || {};
      const source = edgeLabel(provider.edge, teamA, teamB), modelEdge = edgeLabel(model.edge, teamA, teamB);
      const score = numeric(model.score) ? (Number(model.score) > 0 ? "+" : "") + Number(model.score).toFixed(1) : "—";
      const ciA = model.components?.team_win_rate_wilson_95_pct;
      const ciB = model.components?.opponent_win_rate_wilson_95_pct;
      const intervalLabel = Array.isArray(ciA) && ciA.length === 2 && Array.isArray(ciB) && ciB.length === 2
        ? "95% win-rate intervals: " + teamA + " " + ciA[0] + "–" + ciA[1] + "% / " + teamB + " " + ciB[0] + "–" + ciB[1] + "%"
        : "";
      const h2h = h.played ? val(h.team_wins) + "-" + val(h.opponent_wins) + " (" + h.played + ")" : "No H2H";
      const providerBasis = provider.basis === "win_rate" ? "Win-rate comparison" :
        provider.basis === "insufficient_sample" ? "Insufficient sample" :
        provider.basis ? String(provider.basis).replace(/_/g, " ") : "Provider measurement";
      const winDiff = numeric(provider.win_rate_diff_pct_points)
        ? "Win rate: " + (Number(provider.win_rate_diff_pct_points) > 0 ? "+" : "") + Number(provider.win_rate_diff_pct_points).toFixed(1) + " pp"
        : "Win-rate difference unavailable";
      const roundDiff = numeric(provider.avg_round_diff_diff)
        ? "Round diff: " + (Number(provider.avg_round_diff_diff) > 0 ? "+" : "") + Number(provider.avg_round_diff_diff).toFixed(1) + " rds/map" : "";
      const art = mapArtwork(row.map);
      return '<tr><td><div class="match-map-cell">' +
        (art ? '<img src="' + art + '" alt="' + esc(row.map || "CS2 map") + ' map artwork" loading="lazy" onerror="this.hidden=true">' : '') +
        '<span class="map-badge">' + esc(row.map || "—") + '</span></div><small class="map-pool-sample">' + esc((a.sample || "unknown") + " / " + (b.sample || "unknown")) + ' sample</small></td>' +
        '<td><strong>' + pct(a.win_rate_pct) + '</strong><small class="map-pool-sample">' + val(a.wins) + '-' + val(a.losses) + ' · ' + val(a.played) + ' maps</small></td>' +
        '<td><strong>' + pct(b.win_rate_pct) + '</strong><small class="map-pool-sample">' + val(b.wins) + '-' + val(b.losses) + ' · ' + val(b.played) + ' maps</small></td>' +
        '<td>' + signed(a.avg_round_diff) + ' / ' + signed(b.avg_round_diff) + '</td>' +
        '<td><small>Pick ' + pct(a.pick_rate_pct) + ' / ' + pct(b.pick_rate_pct) + '<br>Ban ' + pct(a.ban_rate_pct) + ' / ' + pct(b.ban_rate_pct) + '</small></td>' +
        '<td>' + h2h + '</td><td><span class="map-edge-label ' + esc(provider.edge || "unknown") + '">' + esc(source) + '</span><small class="map-pool-sample">' + esc(providerBasis) + '<br>' + esc(winDiff) + (roundDiff ? '<br>' + esc(roundDiff) : '') + '</small></td>' +
        '<td><span class="map-score ' + esc(model.edge || "unknown") + '">' + score + '</span><small class="map-pool-sample">' + esc(modelEdge) + ' · ' + esc(model.confidence || "insufficient") + ' confidence' + (intervalLabel ? '<br>' + esc(intervalLabel) : '') + '</small></td></tr>';
    }).join("");

    const retrieved = match.retrieved_at ? new Date(match.retrieved_at).toLocaleString() : "—";
    const header = (label, tip) => '<th data-tooltip="' + esc(tip) + '" tabindex="0" aria-label="' + esc(tip) + '">' + label + ' <span class="table-help" aria-hidden="true">ⓘ</span></th>';
    card.innerHTML =
      '<h3>Map-by-map performance</h3><p class="card-sub">legacy Cito source measurements are separate from the experimental CS2EDGE index.</p>' +
      '<div class="map-index-note"><strong>Experimental Map Advantage Index v2</strong><span>Uses 70% sample-shrunk win-rate difference + 30% sample-shrunk round-differential difference when both are available; otherwise it falls back to win rates only. Requires at least 5 maps per team. Wilson 95% intervals inform confidence. Descriptive only: not opponent-adjusted and not a match prediction. Veto and H2H are context, not score inputs.</span></div>' +
      '<div class="table-wrap"><table class="map-table map-pool-table"><thead><tr>' +
      header("MAP / SAMPLE", "Map name and the provider sample-size label for each team's results on that map.") +
      header(teamA, "Team A: map win rate, record and number of maps played in the legacy Cito lookback window.") +
      header(teamB, "Team B: map win rate, record and number of maps played in the legacy Cito lookback window.") +
      header("AVG ROUND DIFF A/B", "Average rounds won minus rounds lost per map, shown for Team A / Team B. Positive is better; negative is worse.") +
      header("PICK / BAN A/B", "Percentage of recorded vetoes in which each team picked or banned this map. Historical tendencies, not a prediction of the next veto.") +
      header("H2H A-B", "Head-to-head map record: Team A wins – Team B wins, followed by the number of meetings.") +
      header("LEGACY CITO SOURCE EDGE", "legacy Cito's own comparison label based on its source measurements. It is not a CS2EDGE prediction.") +
      header("CS2EDGE INDEX", "Experimental descriptive index combining sample-shrunk map win rate and average round differential. It is not a match-win probability.") +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div class="map-pool-footnote">Source: legacy Cito API · ' + esc(match.window?.days || pool.lookback_days || "—") +
      '-day window · retrieved ' + esc(retrieved) + ' · team match samples: ' + esc(match.sample?.teamMatches ?? "—") +
      ' / ' + esc(match.sample?.opponentMatches ?? "—") + '. Missing values remain unavailable; small samples are not treated as strong evidence.</div>';
    // Render outside the horizontally scrolling table so the explanation is never clipped.
    let tooltip = document.getElementById("cs2edge-column-tooltip");
    if (!tooltip) {
      tooltip = document.createElement("div");
      tooltip.id = "cs2edge-column-tooltip";
      tooltip.className = "cs2edge-column-tooltip";
      tooltip.setAttribute("role", "tooltip");
      document.body.appendChild(tooltip);
    }
    card.querySelectorAll(".map-pool-table th[data-tooltip]").forEach(th => {
      const show = () => {
        tooltip.textContent = th.getAttribute("data-tooltip") || "";
        tooltip.classList.add("visible");
        const rect = th.getBoundingClientRect();
        const width = Math.min(320, window.innerWidth - 24);
        tooltip.style.width = width + "px";
        const left = Math.max(12, Math.min(rect.left + rect.width / 2 - width / 2, window.innerWidth - width - 12));
        tooltip.style.left = left + "px";
        tooltip.style.top = Math.max(12, rect.bottom + 9) + "px";
        if (rect.bottom + 9 + tooltip.offsetHeight > window.innerHeight) {
          tooltip.style.top = Math.max(12, rect.top - tooltip.offsetHeight - 9) + "px";
        }
      };
      const hide = () => tooltip.classList.remove("visible");
      th.onmouseenter = show;
      th.onmouseleave = hide;
      th.onfocus = show;
      th.onblur = hide;
    });
  }


  function teamSummary(rows, side) {
    const usable = rows.map(row => row[side] || {}).filter(s => numeric(s.played) && Number(s.played) > 0);
    const played = usable.reduce((sum, s) => sum + Number(s.played), 0);
    const wins = usable.reduce((sum, s) => sum + (numeric(s.wins) ? Number(s.wins) : 0), 0);
    const losses = usable.reduce((sum, s) => sum + (numeric(s.losses) ? Number(s.losses) : 0), 0);
    const roundTotal = usable.reduce((sum, s) => sum + (numeric(s.avg_round_diff) ? Number(s.avg_round_diff) * Number(s.played) : 0), 0);
    const roundCount = usable.filter(s => numeric(s.avg_round_diff)).reduce((sum, s) => sum + Number(s.played), 0);
    const pickRows = rows.filter(row => numeric(row[side]?.pick_rate_pct));
    const banRows = rows.filter(row => numeric(row[side]?.ban_rate_pct));
    const topPick = [...pickRows].sort((a,b) => Number(b[side].pick_rate_pct)-Number(a[side].pick_rate_pct))[0] || null;
    const topBan = [...banRows].sort((a,b) => Number(b[side].ban_rate_pct)-Number(a[side].ban_rate_pct))[0] || null;
    return {
      mapsWithData: usable.length, mapsInFeed: rows.length, played, wins, losses,
      winRate: played ? wins / played * 100 : null,
      avgRoundDiff: roundCount ? roundTotal / roundCount : null,
      topPick, topBan
    };
  }

  function metric(label, value, note) {
    return '<div class="cs2-metric"><span>' + esc(label) + '</span><strong>' + esc(value) + '</strong>' +
      (note ? '<small>' + esc(note) + '</small>' : '') + '</div>';
  }

  function dataNotice(text) {
    return '<div class="cs2-data-notice">' + esc(text) + '</div>';
  }

  function renderMapDetailStats(match) {
    const host = document.querySelector("#detailContent .stat-groups");
    if (!host) return;
    if (!match) {
      host.innerHTML = dataNotice("legacy Cito map-pool data has not been collected for this matchup.");
      return;
    }
    const rows = match.maps || [];
    const a = teamSummary(rows, "team"), b = teamSummary(rows, "opponent");
    const teamAName = esc(match.team_a), teamBName = esc(match.team_b);
    const teamAStats = teamStatsById[match.team_a_id] || null;
    const teamBStats = teamStatsById[match.team_b_id] || null;
    const sideA = teamAStats?.side_economy || {}, sideB = teamBStats?.side_economy || {};
    const poolRows = rows.filter(row => row.in_current_pool !== false);
    const roundA = a.avgRoundDiff === null ? "—" : signed(a.avgRoundDiff) + " rds/map";
    const roundB = b.avgRoundDiff === null ? "—" : signed(b.avgRoundDiff) + " rds/map";
    host.innerHTML =
      '<article class="stat-group"><h4>Map sample</h4>' +
      metric("Maps with results", a.mapsWithData + " / " + rows.length, teamAName) +
      metric("Maps with results", b.mapsWithData + " / " + rows.length, teamBName) +
      metric("Combined map results", a.played + " / " + b.played, "A / B across returned maps") +
      '</article>' +
      '<article class="stat-group"><h4>Round quality</h4>' +
      metric("Weighted avg round diff", roundA, teamAName) +
      metric("Weighted avg round diff", roundB, teamBName) +
      metric("CT round win rate A / B", pct(sideA.ct_win_percent) + " / " + pct(sideB.ct_win_percent), "CT rounds: " + val(sideA.ct_rounds) + " / " + val(sideB.ct_rounds) + " · 90-day team aggregate") +
      metric("T round win rate A / B", pct(sideA.t_win_percent) + " / " + pct(sideB.t_win_percent), "T rounds: " + val(sideA.t_rounds) + " / " + val(sideB.t_rounds) + " · 90-day team aggregate") +
      metric("Pistol win rate A / B", pct(sideA.pistol_win_percent) + " / " + pct(sideB.pistol_win_percent), "Pistol rounds: " + val(sideA.pistol_rounds) + " / " + val(sideB.pistol_rounds)) +
      '</article>' +
      '<article class="stat-group"><h4>Map context</h4>' +
      metric("Current pool maps", poolRows.length, "As identified by legacy Cito") +
      metric("Head-to-head maps", rows.filter(row => Number(row.head_to_head?.played || 0) > 0).length, "Maps with at least one recorded meeting") +
      metric("Veto sample", (match.sample?.teamMatchesWithVeto ?? "—") + " / " + (match.sample?.opponentMatchesWithVeto ?? "—"), "Team A / Team B matches with veto data") +
      '</article>';
  }

  function renderTeamStats(match) {
    const host = document.querySelector("#detailContent");
    if (!host) return;
    if (!match) {
      host.innerHTML = '<article class="detail-card"><h3>Team statistics</h3>' + dataNotice("No legacy Cito map-pool comparison is available for this matchup yet.") + '</article>';
      return;
    }
    const rows = match.maps || [], a = teamSummary(rows, "team"), b = teamSummary(rows, "opponent");
    const sourceA = teamStatsById[match.team_a_id] || null, sourceB = teamStatsById[match.team_b_id] || null;
    const economyA = sourceA?.side_economy || {}, economyB = sourceB?.side_economy || {};
    const teamCards = (name, s) => '<article class="detail-card"><h3>' + esc(name) + '</h3><p class="card-sub">legacy Cito map-pool aggregate · last ' + esc(match.window?.days || 90) + ' days</p><div class="cs2-metric-grid">' +
      metric("Map results", s.played, s.wins + " wins · " + s.losses + " losses") +
      metric("Weighted map win rate", pct(s.winRate), "Across returned map records") +
      metric("Avg round differential", signed(s.avgRoundDiff), "Weighted by maps played") +
      metric("Maps with data", s.mapsWithData + " / " + s.mapsInFeed, "Not an overall team rating") +
      '</div></article>';
    const tableRows = rows.map(row => {
      const x=row.team||{}, y=row.opponent||{};
      return '<tr><td><strong>' + esc(row.map) + '</strong></td><td>' + val(x.played) + '</td><td>' + val(x.wins) + '-' + val(x.losses) + '</td><td>' + pct(x.win_rate_pct) + '</td><td>' + signed(x.avg_round_diff) + '</td><td>' + val(x.sample) + '</td><td>' + val(y.played) + '</td><td>' + val(y.wins) + '-' + val(y.losses) + '</td><td>' + pct(y.win_rate_pct) + '</td><td>' + signed(y.avg_round_diff) + '</td></tr>';
    }).join("");
    host.innerHTML =
      '<div class="detail-top-grid">' + teamCards(match.team_a,a) + teamCards(match.team_b,b) +
      '<article class="detail-card"><h3>Round & economy profile</h3><p class="card-sub">legacy Cito team aggregates · last 90 days · Team A / Team B</p><div class="cs2-metric-grid">' +
      metric("CT win rate A / B", pct(economyA.ct_win_percent) + " / " + pct(economyB.ct_win_percent), "CT rounds: " + val(economyA.ct_rounds) + " / " + val(economyB.ct_rounds)) +
      metric("T win rate A / B", pct(economyA.t_win_percent) + " / " + pct(economyB.t_win_percent), "T rounds: " + val(economyA.t_rounds) + " / " + val(economyB.t_rounds)) +
      metric("Pistol win rate A / B", pct(economyA.pistol_win_percent) + " / " + pct(economyB.pistol_win_percent), "Pistol rounds: " + val(economyA.pistol_rounds) + " / " + val(economyB.pistol_rounds)) +
      metric("Eco win rate A / B", pct(economyA.eco_win_percent) + " / " + pct(economyB.eco_win_percent), "Eco rounds: " + val(economyA.eco_rounds) + " / " + val(economyB.eco_rounds)) +
      metric("Force-buy win rate A / B", pct(economyA.force_win_percent) + " / " + pct(economyB.force_win_percent), "Force rounds: " + val(economyA.force_rounds) + " / " + val(economyB.force_rounds)) +
      metric("Full-buy win rate A / B", pct(economyA.full_buy_win_percent) + " / " + pct(economyB.full_buy_win_percent), "Full-buy rounds: " + val(economyA.full_buy_rounds) + " / " + val(economyB.full_buy_rounds)) +
      '</div></article>' +
      '<article class="detail-card"><h3>Data coverage & limitations</h3><p class="card-sub">What this feed can and cannot support</p>' +
      '<div class="cs2-metric-grid">' +
      metric("Team match sample", match.sample?.teamMatches ?? "—", "A / B: " + (match.sample?.opponentMatches ?? "—")) +
      metric("Matches with veto", match.sample?.teamMatchesWithVeto ?? "—", "A / B: " + (match.sample?.opponentMatchesWithVeto ?? "—")) +
      metric("Overall Elo / ranking", "Unavailable", "Not included in this endpoint") +
      metric("Team side data", sourceA || sourceB ? "Collected" : "Not collected", "Run Actions → Collect CS2 team stats · max 10 teams") +
      metric("Player / utility detail", "Unavailable", "Only team-level CT/T and economy aggregates are collected") +
      '</div></article></div>' +
      '<article class="detail-card"><h3>Map-level team profile</h3><p class="card-sub">Source measurements, not a model rating. Missing fields remain unavailable.</p><div class="table-wrap"><table class="map-table map-pool-table"><thead><tr><th>MAP</th><th>' + esc(match.team_a) + ' PLAYED</th><th>RECORD</th><th>WIN RATE</th><th>AVG RD</th><th>SAMPLE</th><th>' + esc(match.team_b) + ' PLAYED</th><th>RECORD</th><th>WIN RATE</th><th>AVG RD</th></tr></thead><tbody>' + tableRows + '</tbody></table></div>' +
      '<div class="map-pool-footnote">Aggregates cover only the maps returned by legacy Cito for this matchup and lookback window. They are not a full team rating, player rating, or future win probability.</div></article>';
  }

  function renderVeto(match) {
    const host = document.querySelector("#detailContent");
    if (!host) return;
    if (!match) {
      host.innerHTML = '<article class="detail-card"><h3>Veto analysis</h3>' + dataNotice("No map-pool or veto comparison is available for this matchup.") + '</article>';
      return;
    }
    const rows=match.maps||[];
    const ranked=(side,field)=>rows.filter(r=>numeric(r[side]?.[field])).sort((a,b)=>Number(b[side][field])-Number(a[side][field]));
    const aPick=ranked("team","pick_rate_pct"), bPick=ranked("opponent","pick_rate_pct");
    const aBan=ranked("team","ban_rate_pct"), bBan=ranked("opponent","ban_rate_pct");
    const line=(row,side,field)=>'<tr><td>' + esc(row.map) + '</td><td><strong>' + pct(row[side]?.[field]) + '</strong></td><td>' + val(row[side]?.veto_sample_matches) + '</td></tr>';
    const block=(name,arr,side,field)=>'<article class="detail-card"><h3>' + esc(name) + '</h3><p class="card-sub">Historical frequency in provider-recorded vetoes</p><div class="table-wrap"><table class="map-table"><thead><tr><th>MAP</th><th>RATE</th><th>VETO SAMPLE</th></tr></thead><tbody>' + (arr.length?arr.map(r=>line(r,side,field)).join(""):'<tr><td colspan="3">No veto measurements available.</td></tr>') + '</tbody></table></div></article>';
    const aPickTop=aPick[0], bPickTop=bPick[0], aBanTop=aBan[0], bBanTop=bBan[0];
    host.innerHTML =
      '<div class="detail-top-grid">' +
      '<article class="detail-card"><h3>Veto snapshot</h3><p class="card-sub">Historical tendencies · not an official or sequence-aware veto prediction</p>' +
      '<div class="cs2-metric-grid">' +
      metric(match.team_a + " most picked", aPickTop ? aPickTop.map + " · " + pct(aPickTop.team.pick_rate_pct) : "—", "Highest recorded pick frequency") +
      metric(match.team_b + " most picked", bPickTop ? bPickTop.map + " · " + pct(bPickTop.opponent.pick_rate_pct) : "—", "Highest recorded pick frequency") +
      metric(match.team_a + " most banned", aBanTop ? aBanTop.map + " · " + pct(aBanTop.team.ban_rate_pct) : "—", "Highest recorded ban frequency") +
      metric(match.team_b + " most banned", bBanTop ? bBanTop.map + " · " + pct(bBanTop.opponent.ban_rate_pct) : "—", "Highest recorded ban frequency") +
      '</div></article>' +
      '<article class="detail-card"><h3>Veto data coverage</h3><p class="card-sub">Matches with recorded veto actions</p>' +
      '<div class="cs2-metric-grid">' +
      metric(match.team_a + " veto sample", match.sample?.teamMatchesWithVeto ?? "—", "Matches") +
      metric(match.team_b + " veto sample", match.sample?.opponentMatchesWithVeto ?? "—", "Matches") +
      metric("Current pool", Array.isArray(match.current_pool)?match.current_pool.length:"—", "Maps in provider's current pool") +
      metric("Official veto", "Not published", "No match-specific veto actions supplied") +
      '</div></article></div>' +
      '<div class="detail-top-grid">' + block(match.team_a + " · pick tendencies",aPick,"team","pick_rate_pct") +
      block(match.team_a + " · ban tendencies",aBan,"team","ban_rate_pct") +
      block(match.team_b + " · pick tendencies",bPick,"opponent","pick_rate_pct") +
      block(match.team_b + " · ban tendencies",bBan,"opponent","ban_rate_pct") + '</div>' +
      dataNotice("Frequencies describe past vetoes over the legacy Cito lookback window. They do not model pick/ban order, opponent interaction, map availability or the next official veto.");
  }

  function renderHeadToHead(match) {
    const host=document.querySelector("#detailContent");
    if (!host) return;
    if (!match) {
      host.innerHTML='<article class="detail-card"><h3>Head to head</h3>' + dataNotice("No H2H comparison is available for this matchup.") + '</article>';
      return;
    }
    const rows=match.maps||[];
    const meetings=rows.filter(r=>Number(r.head_to_head?.played||0)>0);
    const total=match.sample?.headToHeadMatches;
    const winsA=meetings.reduce((n,r)=>n+Number(r.head_to_head?.team_wins||0),0);
    const winsB=meetings.reduce((n,r)=>n+Number(r.head_to_head?.opponent_wins||0),0);
    const table=rows.map(r=>{
      const h=r.head_to_head||{};
      return '<tr><td><strong>' + esc(r.map) + '</strong></td><td>' + val(h.played) + '</td><td>' + val(h.team_wins) + '-' + val(h.opponent_wins) + '</td><td>' + esc(h.sample||"—") + '</td></tr>';
    }).join("");
    host.innerHTML =
      '<div class="detail-top-grid"><article class="detail-card"><h3>Series history</h3><p class="card-sub">Direct meetings in the provider lookback window</p><div class="cs2-metric-grid">' +
      metric("Recorded H2H matches", total ?? "—", "legacy Cito aggregate") +
      metric(match.team_a + " map wins", winsA, "Across map-level H2H rows") +
      metric(match.team_b + " map wins", winsB, "Across map-level H2H rows") +
      '</div></article><article class="detail-card"><h3>Roster relevance</h3><p class="card-sub">Current lineups are not part of this dataset</p>' +
      metric("Roster-adjusted H2H", "Unavailable", "No historical/current lineup IDs supplied") +
      metric("Meeting dates & scores", "Unavailable", "This endpoint provides aggregate counts only") +
      '</article></div>' +
      '<article class="detail-card"><h3>Head-to-head by map</h3><p class="card-sub">Team A wins – Team B wins; meetings counted per map</p><div class="table-wrap"><table class="map-table"><thead><tr><th>MAP</th><th>MEETINGS</th><th>MAP WINS A-B</th><th>SAMPLE</th></tr></thead><tbody>' + table + '</tbody></table></div></article>' +
      dataNotice(meetings.length ? "H2H counts are aggregate source data. Individual match dates, series scores and roster context are not available in this feed." : "legacy Cito reports no direct map meetings in the returned lookback window. This does not prove the teams have never played.");
  }

  window.renderDetailTab = function (tab) {
    originalRenderDetailTab(tab);
    const match = findMatch();
    if (tab === "overview") {
      renderOverviewInsights(match);
      renderComparison();
    }
    if (tab === "maps") {
      renderComparison();
      renderMapDetailStats(match);
    }
    if (tab === "teams") renderTeamStats(match);
    if (tab === "veto") renderVeto(match);
    if (tab === "h2h") renderHeadToHead(match);
  };
})();