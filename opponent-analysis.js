(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.CS2EDGE_OPPONENT_ANALYSIS = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function isCompetitive(match) {
    return Boolean(match && !match.is_forfeit && match.result_type !== "forfeit" &&
      (match.team_result === "W" || match.team_result === "L"));
  }

  function summarize(matches, asOfValue, halfLifeDays) {
    const rows = Array.isArray(matches) ? matches : [];
    const competitive = rows.filter(isCompetitive);
    const asOf = asOfValue ? Date.parse(asOfValue) : NaN;
    const halfLife = Number.isFinite(halfLifeDays) && halfLifeDays > 0 ? halfLifeDays : 30;
    const dayMs = 86400000;
    let weightedWins = 0;
    let weightTotal = 0;
    let weightSquares = 0;
    const dated = [];
    const maps = competitive.flatMap(match => Array.isArray(match.maps) ? match.maps : []);
    const scoredMaps = maps.filter(map =>
      map && map.rounds_for !== null && map.rounds_for !== undefined && map.rounds_for !== "" &&
      map.rounds_against !== null && map.rounds_against !== undefined && map.rounds_against !== "" &&
      Number.isFinite(Number(map.rounds_for)) && Number.isFinite(Number(map.rounds_against)));
    let latest = null;

    if (Number.isFinite(asOf)) {
      competitive.forEach(match => {
        const playedAt = match.played_at ? Date.parse(match.played_at) : NaN;
        if (!Number.isFinite(playedAt) || playedAt > asOf) return;
        dated.push(match);
        if (latest === null || playedAt > latest) latest = playedAt;
        const ageDays = Math.max(0, (asOf - playedAt) / dayMs);
        const weight = Math.pow(2, -ageDays / halfLife);
        weightTotal += weight;
        weightSquares += weight * weight;
        if (match.team_result === "W") weightedWins += weight;
      });
    }

    const wins = competitive.filter(match => match.team_result === "W").length;
    const losses = competitive.filter(match => match.team_result === "L").length;
    const mapWins = maps.filter(map => map && map.result === "W").length;
    const mapLosses = maps.filter(map => map && map.result === "L").length;
    const roundsFor = scoredMaps.reduce((sum, map) => sum + Number(map.rounds_for), 0);
    const roundsAgainst = scoredMaps.reduce((sum, map) => sum + Number(map.rounds_against), 0);
    dated.sort((a, b) => Date.parse(b.played_at) - Date.parse(a.played_at));
    const recentForm = dated.slice(0, 5).map(match => match.team_result);
    const effectiveSample = weightSquares > 0 ? (weightTotal * weightTotal) / weightSquares : null;
    const ageDays = latest === null ? null : Math.max(0, (asOf - latest) / dayMs);

    return {
      matches: competitive.length,
      wins,
      losses,
      winRate: competitive.length ? wins / competitive.length * 100 : null,
      datedMatches: dated.length,
      dateCoveragePct: competitive.length ? dated.length / competitive.length * 100 : null,
      weightedWinRate: weightTotal > 0 ? weightedWins / weightTotal * 100 : null,
      effectiveSample,
      halfLifeDays: halfLife,
      latestPlayed: latest === null ? null : new Date(latest).toISOString(),
      recentForm,
      ageDays,
      freshness: ageDays === null ? "unknown" : ageDays <= 14 ? "fresh" : ageDays <= 30 ? "aging" : "stale",
      mapWins,
      mapLosses,
      roundDiff: scoredMaps.length ? roundsFor - roundsAgainst : null,
      scoredMaps: scoredMaps.length,
      forfeitsExcluded: rows.filter(match => match && (match.is_forfeit || match.result_type === "forfeit")).length
    };
  }

  function compareSharedOpponents(teamsById, asOfValue, halfLifeDays) {
    const entries = Object.entries(teamsById && typeof teamsById === "object" ? teamsById : {})
      .map(([id, team]) => ({
        id,
        name: team && team.team_name ? team.team_name : id,
        matches: team && Array.isArray(team.matches) ? team.matches : []
      }))
      .filter(team => team.matches.some(isCompetitive));

    if (entries.length < 2) return { commonOpponentCount: 0, teams: [], weightedWinRateDifference: null };

    const opponentSets = entries.map(team => new Set(
      team.matches.filter(isCompetitive).map(match => match.opponent_id).filter(Boolean)
    ));
    const commonIds = [...opponentSets[0]].filter(id => opponentSets.every(set => set.has(id)));
    const teams = entries.map(team => {
      const matches = team.matches.filter(match => isCompetitive(match) && commonIds.includes(match.opponent_id));
      return {
        id: team.id,
        name: team.name,
        sharedOpponentCount: commonIds.length,
        summary: summarize(matches, asOfValue, halfLifeDays)
      };
    });
    const first = teams[0] && teams[0].summary.weightedWinRate;
    const second = teams[1] && teams[1].summary.weightedWinRate;
    return {
      commonOpponentCount: commonIds.length,
      teams,
      weightedWinRateDifference: Number.isFinite(first) && Number.isFinite(second) ? first - second : null
    };
  }

  return { summarize, compareSharedOpponents };
});
