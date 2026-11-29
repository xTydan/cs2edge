(function () {
  const originalRenderDetailTab = window.renderDetailTab;
  const pool = window.CS2EDGE_MAP_POOL_DATA || null;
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
      cards[0].innerHTML = '<h3>Match outlook</h3><p class="card-sub">No Cito comparison is available for this fixture yet.</p><div class="overview-insight-value">Data pending</div><div class="overview-insight-note">No series probability is generated without a validated model.</div>';
      cards[1].innerHTML = '<h3>Map advantage</h3><p class="card-sub">Experimental map-level comparison</p><div class="overview-insight-value">—</div><div class="overview-insight-note">No matchup map data available.</div>';
      cards[2].innerHTML = '<h3>Data coverage</h3><p class="card-sub">Completeness of the Cito map-pool feed</p><div class="overview-insight-value">—</div><div class="overview-insight-note">No source records available for this fixture.</div>';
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
      : "Cito has not supplied enough comparable map samples to identify a source-side edge.";
    cards[0].innerHTML =
      '<h3>Match outlook</h3><p class="card-sub">Cito map-pool snapshot · not a series prediction</p>' +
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
      '<h3>Data coverage</h3><p class="card-sub">Cito map-pool record completeness</p>' +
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
      card.innerHTML = '<h3>Map-by-map performance</h3><p class="card-sub">No Cito map-pool comparison has been collected for this fixture yet.</p>';
      return;
    }
    const teamA = esc(match.team_a || "Team A"), teamB = esc(match.team_b || "Team B");
    const rows = (match.maps || []).map(row => {
      const a = row.team || {}, b = row.opponent || {}, h = row.head_to_head || {};
      const provider = row.provider_edge || {}, model = row.cs2edge_assessment || {};
      const source = edgeLabel(provider.edge, teamA, teamB), modelEdge = edgeLabel(model.edge, teamA, teamB);
      const score = numeric(model.score) ? (Number(model.score) > 0 ? "+" : "") + Number(model.score).toFixed(1) : "—";
      const h2h = h.played ? val(h.team_wins) + "-" + val(h.opponent_wins) + " (" + h.played + ")" : "No H2H";
      const providerBasis = provider.basis === "win_rate" ? "Win-rate comparison" :
        provider.basis === "insufficient_sample" ? "Insufficient sample" :
        provider.basis ? String(provider.basis).replace(/_/g, " ") : "Provider measurement";
      const winDiff = numeric(provider.win_rate_diff_pct_points)
        ? "Win rate: " + (Number(provider.win_rate_diff_pct_points) > 0 ? "+" : "") + Number(provider.win_rate_diff_pct_points).toFixed(1) + " pp"
        : "Win-rate difference unavailable";
      const roundDiff = numeric(provider.avg_round_diff_diff)
        ? "Round diff: " + (Number(provider.avg_round_diff_diff) > 0 ? "+" : "") + Number(provider.avg_round_diff_diff).toFixed(1) + " rds/map" : "";
      return '<tr><td><span class="map-badge">' + esc(row.map || "—") + '</span><small class="map-pool-sample">' + esc((a.sample || "unknown") + " / " + (b.sample || "unknown")) + ' sample</small></td>' +
        '<td><strong>' + pct(a.win_rate_pct) + '</strong><small class="map-pool-sample">' + val(a.wins) + '-' + val(a.losses) + ' · ' + val(a.played) + ' maps</small></td>' +
        '<td><strong>' + pct(b.win_rate_pct) + '</strong><small class="map-pool-sample">' + val(b.wins) + '-' + val(b.losses) + ' · ' + val(b.played) + ' maps</small></td>' +
        '<td>' + signed(a.avg_round_diff) + ' / ' + signed(b.avg_round_diff) + '</td>' +
        '<td><small>Pick ' + pct(a.pick_rate_pct) + ' / ' + pct(b.pick_rate_pct) + '<br>Ban ' + pct(a.ban_rate_pct) + ' / ' + pct(b.ban_rate_pct) + '</small></td>' +
        '<td>' + h2h + '</td><td><span class="map-edge-label ' + esc(provider.edge || "unknown") + '">' + esc(source) + '</span><small class="map-pool-sample">' + esc(providerBasis) + '<br>' + esc(winDiff) + (roundDiff ? '<br>' + esc(roundDiff) : '') + '</small></td>' +
        '<td><span class="map-score ' + esc(model.edge || "unknown") + '">' + score + '</span><small class="map-pool-sample">' + esc(modelEdge) + ' · ' + esc(model.confidence || "insufficient") + ' confidence</small></td></tr>';
    }).join("");

    const retrieved = match.retrieved_at ? new Date(match.retrieved_at).toLocaleString() : "—";
    const header = (label, tip) => '<th data-tooltip="' + esc(tip) + '" tabindex="0" aria-label="' + esc(tip) + '">' + label + ' <span class="table-help" aria-hidden="true">ⓘ</span></th>';
    card.innerHTML =
      '<h3>Map-by-map performance</h3><p class="card-sub">Cito source measurements are separate from the experimental CS2EDGE index.</p>' +
      '<div class="map-index-note"><strong>Experimental Map Advantage Index v1</strong><span>70% sample-shrunk map win-rate difference + 30% sample-shrunk average round-differential difference. Minimum 5 maps per team. Descriptive only: not opponent-adjusted and not a match prediction. Veto and H2H are context, not score inputs.</span></div>' +
      '<div class="table-wrap"><table class="map-table map-pool-table"><thead><tr>' +
      header("MAP / SAMPLE", "Map name and the provider sample-size label for each team's results on that map.") +
      header(teamA, "Team A: map win rate, record and number of maps played in the Cito lookback window.") +
      header(teamB, "Team B: map win rate, record and number of maps played in the Cito lookback window.") +
      header("AVG ROUND DIFF A/B", "Average rounds won minus rounds lost per map, shown for Team A / Team B. Positive is better; negative is worse.") +
      header("PICK / BAN A/B", "Percentage of recorded vetoes in which each team picked or banned this map. Historical tendencies, not a prediction of the next veto.") +
      header("H2H A-B", "Head-to-head map record: Team A wins – Team B wins, followed by the number of meetings.") +
      header("CITO SOURCE EDGE", "Cito's own comparison label based on its source measurements. It is not a CS2EDGE prediction.") +
      header("CS2EDGE INDEX", "Experimental descriptive index combining sample-shrunk map win rate and average round differential. It is not a match-win probability.") +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div class="map-pool-footnote">Source: Cito API · ' + esc(match.window?.days || pool.lookback_days || "—") +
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

  window.renderDetailTab = function (tab) {
    originalRenderDetailTab(tab);
    const match = findMatch();
    if (tab === "overview") renderOverviewInsights(match);
    if (tab === "overview" || tab === "maps") renderComparison();
  };
})();