(function () {
  const originalRenderDetailTab = window.renderDetailTab;
  const pool = window.CS2EDGE_MAP_POOL_DATA || null;
  const comparisons = pool && Array.isArray(pool.matchups) ? pool.matchups : [];

  function pct(value) {
    return value === null || value === undefined ? "—" : Number(value).toFixed(1) + "%";
  }
  function signed(value) {
    if (value === null || value === undefined) return "—";
    const n = Number(value);
    return (n > 0 ? "+" : "") + n.toFixed(1);
  }
  function findComparison() {
    const a = document.querySelector("#detailTeamA")?.textContent.trim();
    const b = document.querySelector("#detailTeamB")?.textContent.trim();
    return comparisons.find(x => x.team_a === a && x.team_b === b) ||
      comparisons.find(x => x.team_a === b && x.team_b === a) || null;
  }
  function renderComparison(tab) {
    const match = findComparison();
    const card = [...document.querySelectorAll("#detailContent .detail-card")]
      .find(el => /map pool comparison|map-by-map performance/i.test(el.querySelector("h3")?.textContent || ""));
    if (!card) return;
    if (!match) {
      card.innerHTML = '<h3>Map-by-map performance</h3><p class="card-sub">No Cito map-pool comparison has been collected for this fixture yet.</p>';
      return;
    }
    const aName = match.team_a || "Team A";
    const bName = match.team_b || "Team B";
    const rows = (match.maps || []).map(row => {
      const a = row.team || {};
      const b = row.opponent || {};
      const h = row.head_to_head || {};
      const edge = row.provider_edge || {};
      const edgeName = edge.edge === "team" ? aName : edge.edge === "opponent" ? bName : edge.edge === "even" ? "Even" : "Insufficient sample";
      const sample = (a.sample || "none") + " / " + (b.sample || "none");
      return '<tr>' +
        '<td><span class="map-badge">' + (row.map || "—") + '</span><small class="map-pool-sample">' + sample + ' sample</small></td>' +
        '<td><strong>' + pct(a.win_rate_pct) + '</strong><small class="map-pool-sample">' + (a.wins ?? "—") + '-' + (a.losses ?? "—") + ' · ' + (a.played ?? "—") + ' maps</small></td>' +
        '<td><strong>' + pct(b.win_rate_pct) + '</strong><small class="map-pool-sample">' + (b.wins ?? "—") + '-' + (b.losses ?? "—") + ' · ' + (b.played ?? "—") + ' maps</small></td>' +
        '<td>' + signed(a.avg_round_diff) + ' / ' + signed(b.avg_round_diff) + '</td>' +
        '<td><small>Pick ' + pct(a.pick_rate_pct) + ' / ' + pct(b.pick_rate_pct) + '<br>Ban ' + pct(a.ban_rate_pct) + ' / ' + pct(b.ban_rate_pct) + '</small></td>' +
        '<td>' + (h.played ? (h.team_wins ?? 0) + '-' + (h.opponent_wins ?? 0) + ' (' + h.played + ')' : 'No H2H') + '</td>' +
        '<td><span class="map-edge-label ' + (edge.edge || "unknown") + '">' + edgeName + '</span><small class="map-pool-sample">' + (edge.basis === "insufficient_sample" ? "Insufficient sample" : (edge.basis || "Source data")) + '</small></td>' +
        '</tr>';
    }).join("");
    const retrieved = match.retrieved_at ? new Date(match.retrieved_at).toLocaleString() : "—";
    card.innerHTML = '<h3>Map-by-map performance</h3>' +
      '<p class="card-sub">Cito source comparison · values are provider measurements, not CS2EDGE predictions.</p>' +
      '<div class="table-wrap"><table class="map-table map-pool-table"><thead><tr>' +
      '<th>MAP</th><th>' + aName + '</th><th>' + bName + '</th><th>AVG ROUND DIFF A/B</th>' +
      '<th>PICK / BAN A/B</th><th>H2H A-B</th><th>SOURCE EDGE</th></tr></thead><tbody>' + rows +
      '</tbody></table></div>' +
      '<div class="map-pool-footnote">Source: Cito API · ' + (match.window?.days || pool.lookback_days || "—") +
      '-day window · retrieved ' + retrieved + ' · team match samples: ' +
      (match.sample?.teamMatches ?? "—") + ' / ' + (match.sample?.opponentMatches ?? "—") +
      '. Missing values remain unavailable; small samples are not treated as strong evidence.</div>';
  }

  window.renderDetailTab = function (tab) {
    originalRenderDetailTab(tab);
    if (tab === "overview" || tab === "maps") renderComparison(tab);
  };
})();