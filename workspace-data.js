(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.CS2EDGE_WORKSPACE = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function finite(value) {
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  function count(value) {
    return Number.isInteger(value) && value >= 0 ? value : 0;
  }
  function dateValue(value) {
    const parsed = value ? Date.parse(value) : NaN;
    return Number.isFinite(parsed) ? parsed : 0;
  }
  function latestRecord(previous, candidate) {
    if (!previous) return candidate;
    const latest = dateValue(candidate.retrieved_at) > dateValue(previous.retrieved_at) ? candidate : previous;
    const earlier = latest === candidate ? previous : candidate;
    // Keep a known last-played date when a newer provider snapshot omits that optional field.
    return latest.last_played_at || !earlier.last_played_at
      ? latest
      : { ...latest, last_played_at: earlier.last_played_at };
  }

  function buildWorkspaceData(payload) {
    const matchups = payload && Array.isArray(payload.matchups) ? payload.matchups : [];
    const teamsById = new Map();
    const mapsByName = new Map();
    const mapSignals = [];

    function ensureTeam(id, name) {
      if (!id) return null;
      if (!teamsById.has(id)) teamsById.set(id, {
        id, name: name || id, mapsByName: new Map(), matchups: new Set()
      });
      const team = teamsById.get(id);
      if (name && (!team.name || team.name === team.id)) team.name = name;
      return team;
    }

    matchups.forEach(match => {
      const teamA = ensureTeam(match.team_a_id, match.team_a);
      const teamB = ensureTeam(match.team_b_id, match.team_b);
      if (teamA) teamA.matchups.add(match.match_id || (match.team_a_id + ":" + match.team_b_id));
      if (teamB) teamB.matchups.add(match.match_id || (match.team_a_id + ":" + match.team_b_id));
      (Array.isArray(match.maps) ? match.maps : []).forEach(row => {
        if (!row || !row.map) return;
        const mapName = String(row.map);
        if (!mapsByName.has(mapName)) mapsByName.set(mapName, { name: mapName, records: new Map() });
        const mapBucket = mapsByName.get(mapName);
        if (teamA) {
          const record = {
            team_id: teamA.id, team_name: teamA.name, map: mapName,
            played: count(row.team && row.team.played),
            wins: count(row.team && row.team.wins),
            losses: count(row.team && row.team.losses),
            win_rate_pct: finite(row.team && row.team.win_rate_pct),
            round_diff: finite(row.team && row.team.round_diff),
            avg_round_diff: finite(row.team && row.team.avg_round_diff),
            pick_rate_pct: finite(row.team && row.team.pick_rate_pct),
            ban_rate_pct: finite(row.team && row.team.ban_rate_pct),
            veto_sample_matches: count(row.team && row.team.veto_sample_matches),
            last_played_at: row.team && row.team.last_played_at || null,
            retrieved_at: match.retrieved_at || payload.collected_at || null,
            match_id: match.match_id || null,
            opponent_name: match.team_b || null,
            opponent_id: match.team_b_id || null
          };
          const old = teamA.mapsByName.get(mapName);
          teamA.mapsByName.set(mapName, latestRecord(old, record));
          mapBucket.records.set(teamA.id, latestRecord(mapBucket.records.get(teamA.id), record));
        }
        if (teamB) {
          const record = {
            team_id: teamB.id, team_name: teamB.name, map: mapName,
            played: count(row.opponent && row.opponent.played),
            wins: count(row.opponent && row.opponent.wins),
            losses: count(row.opponent && row.opponent.losses),
            win_rate_pct: finite(row.opponent && row.opponent.win_rate_pct),
            round_diff: finite(row.opponent && row.opponent.round_diff),
            avg_round_diff: finite(row.opponent && row.opponent.avg_round_diff),
            pick_rate_pct: finite(row.opponent && row.opponent.pick_rate_pct),
            ban_rate_pct: finite(row.opponent && row.opponent.ban_rate_pct),
            veto_sample_matches: count(row.opponent && row.opponent.veto_sample_matches),
            last_played_at: row.opponent && row.opponent.last_played_at || null,
            retrieved_at: match.retrieved_at || payload.collected_at || null,
            match_id: match.match_id || null,
            opponent_name: match.team_a || null,
            opponent_id: match.team_a_id || null
          };
          const old = teamB.mapsByName.get(mapName);
          teamB.mapsByName.set(mapName, latestRecord(old, record));
          mapBucket.records.set(teamB.id, latestRecord(mapBucket.records.get(teamB.id), record));
        }
        if (row.cs2edge_assessment && row.cs2edge_assessment.status === "calculated" &&
            finite(row.cs2edge_assessment.score) !== null) {
          mapSignals.push({
            match_id: match.match_id || null,
            team_a: match.team_a || "Team A",
            team_b: match.team_b || "Team B",
            map: mapName,
            score: row.cs2edge_assessment.score,
            edge: row.cs2edge_assessment.edge || "even",
            confidence: row.cs2edge_assessment.confidence || "unknown",
            sample_a: count(row.team && row.team.played),
            sample_b: count(row.opponent && row.opponent.played),
            reason: row.cs2edge_assessment.reason || null
          });
        }
      });
    });

    const collectedAtMs = dateValue(payload && payload.collected_at);
    function sampleQuality(played) {
      if (!Number.isInteger(played) || played < 5) return "insufficient";
      if (played < 10) return "limited";
      if (played < 20) return "developing";
      return "strong";
    }
    function vetoCoverage(sample) {
      if (!Number.isInteger(sample) || sample <= 0) return "unavailable";
      if (sample < 5) return "thin";
      if (sample < 10) return "limited";
      return "usable";
    }
    function mapFreshness(lastPlayedAt) {
      const last = dateValue(lastPlayedAt);
      if (!last || !collectedAtMs || last > collectedAtMs) return { days: null, status: "unknown" };
      const days = Math.floor((collectedAtMs - last) / 86400000);
      return { days, status: days <= 14 ? "recent" : days <= 30 ? "aging" : "stale" };
    }

    const teams = Array.from(teamsById.values()).map(team => {
      const maps = Array.from(team.mapsByName.values()).map(row => {
        const freshness = mapFreshness(row.last_played_at);
        return { ...row, sample_quality: sampleQuality(row.played), veto_coverage: vetoCoverage(row.veto_sample_matches),
          freshness_days: freshness.days, freshness_status: freshness.status };
      }).sort((a,b) => a.map.localeCompare(b.map));
      const played = maps.reduce((sum,row) => sum + row.played, 0);
      const wins = maps.reduce((sum,row) => sum + row.wins, 0);
      const losses = maps.reduce((sum,row) => sum + row.losses, 0);
      const roundDiff = maps.reduce((sum,row) => sum + (row.round_diff === null ? 0 : row.round_diff), 0);
      const mapsWithResults = maps.filter(row => row.played > 0);
      return {
        id: team.id, name: team.name, maps,
        matchup_count: team.matchups.size,
        match_ids: Array.from(team.matchups),
        map_records: maps.length,
        maps_played: played, wins, losses,
        win_rate_pct: played > 0 ? wins / played * 100 : null,
        avg_round_diff: played > 0 ? roundDiff / played : null,
        rated_maps: maps.filter(row => row.played >= 5).length,
        maps_with_results: mapsWithResults.length
      };
    }).sort((a,b) => (b.win_rate_pct ?? -1) - (a.win_rate_pct ?? -1) || b.maps_played - a.maps_played);

    const maps = Array.from(mapsByName.values()).map(bucket => {
      const records = Array.from(bucket.records.values());
      const played = records.reduce((sum,row) => sum + row.played, 0);
      const wins = records.reduce((sum,row) => sum + row.wins, 0);
      const losses = records.reduce((sum,row) => sum + row.losses, 0);
      const usable = records.filter(row => row.played > 0);
      return {
        name: bucket.name, teams_with_data: usable.length,
        map_records: records.length, maps_played: played, wins, losses,
        win_rate_pct: played > 0 ? wins / played * 100 : null,
        records: records.map(row => {
          const freshness = mapFreshness(row.last_played_at);
          return { ...row, sample_quality: sampleQuality(row.played), veto_coverage: vetoCoverage(row.veto_sample_matches),
            freshness_days: freshness.days, freshness_status: freshness.status };
        }).sort((a,b) => (b.win_rate_pct ?? -1) - (a.win_rate_pct ?? -1))
      };
    }).sort((a,b) => a.name.localeCompare(b.name));

    const rankedTeams = teams.filter(team => team.maps_played >= 10 && team.win_rate_pct !== null)
      .sort((a,b) => b.win_rate_pct - a.win_rate_pct || (b.avg_round_diff ?? -999) - (a.avg_round_diff ?? -999) || b.maps_played - a.maps_played)
      .map((team,index) => ({...team, rank:index+1}));
    const unrankedTeams = teams.filter(team => team.maps_played < 10 || team.win_rate_pct === null);
    const calculatedSignals = mapSignals.slice().sort((a,b) => Math.abs(b.score) - Math.abs(a.score));
    const eligibleMatchups = count(payload && payload.eligible_matchups);
    const collectedMatchups = count(payload && payload.collected_matchups) || matchups.length;
    const allRecords = teams.reduce((sum,team) => sum + team.map_records, 0);
    const totalMapsPlayed = teams.reduce((sum,team) => sum + team.maps_played, 0);
    return {
      source: payload && payload.source ? (/cito/i.test(payload.source) ? "Legacy snapshot · " + payload.source : payload.source) : "Unknown source",
      collected_at: payload && payload.collected_at || null,
      lookback_days: count(payload && payload.lookback_days) || null,
      requested_matchups: count(payload && payload.requested_matchups),
      eligible_matchups: eligibleMatchups,
      collected_matchups: collectedMatchups,
      teams, ranked_teams: rankedTeams, unranked_teams: unrankedTeams,
      maps, map_signals: calculatedSignals,
      team_count: teams.length, map_count: maps.length,
      map_records: allRecords, maps_played: totalMapsPlayed,
      rated_map_records: teams.reduce((sum,team) => sum + team.rated_maps, 0),
      source_notes: payload && Array.isArray(payload.notes) ? payload.notes : []
    };
  }

  return { buildWorkspaceData };
});
