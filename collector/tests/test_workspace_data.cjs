const assert = require("node:assert/strict");
const { buildWorkspaceData } = require("../../workspace-data.js");

const sample = {
  source: "Cito API",
  collected_at: "2026-11-29T12:00:00Z",
  lookback_days: 90,
  eligible_matchups: 2,
  collected_matchups: 2,
  requested_matchups: 2,
  matchups: [
    {
      match_id: "m1", team_a_id: "a", team_b_id: "b", team_a: "Alpha", team_b: "Bravo",
      retrieved_at: "2026-11-29T10:00:00Z",
      maps: [
        { map: "Mirage", team: { played: 12, wins: 8, losses: 4, win_rate_pct: 66.7, round_diff: 12, avg_round_diff: 1, pick_rate_pct: 20, ban_rate_pct: 10, veto_sample_matches: 10 }, opponent: { played: 11, wins: 5, losses: 6, win_rate_pct: 45.5, round_diff: -5, avg_round_diff: -0.5, veto_sample_matches: 9 }, cs2edge_assessment: { status: "calculated", score: 12, edge: "team", confidence: "medium" } },
        { map: "Nuke", team: { played: 3, wins: 1, losses: 2, win_rate_pct: 33.3, round_diff: -4 }, opponent: { played: 4, wins: 2, losses: 2, win_rate_pct: 50, round_diff: 0 }, cs2edge_assessment: { status: "insufficient_sample", score: null } }
      ]
    },
    {
      match_id: "m2", team_a_id: "a", team_b_id: "c", team_a: "Alpha", team_b: "Charlie",
      retrieved_at: "2026-11-29T11:00:00Z",
      maps: [
        { map: "Mirage", team: { played: 12, wins: 8, losses: 4, win_rate_pct: 66.7, round_diff: 12, avg_round_diff: 1, pick_rate_pct: 20, ban_rate_pct: 10, veto_sample_matches: 10 }, opponent: { played: 9, wins: 4, losses: 5, win_rate_pct: 44.4, round_diff: -3, avg_round_diff: -0.3 }, cs2edge_assessment: { status: "calculated", score: 10, edge: "team", confidence: "medium" } }
      ]
    }
  ]
};

const data = buildWorkspaceData(sample);
assert.equal(data.team_count, 3);
assert.equal(data.map_count, 2);
assert.equal(data.collected_matchups, 2);
const alpha = data.teams.find(team => team.id === "a");
assert.equal(alpha.maps_played, 15);
assert.equal(alpha.wins, 9);
assert.equal(alpha.map_records, 2);
assert.equal(alpha.win_rate_pct, 60);
assert.equal(data.maps.find(map => map.name === "Mirage").teams_with_data, 3);
assert.equal(data.map_signals.length, 2);
assert.equal(data.ranked_teams.length, 1);
assert.equal(data.ranked_teams[0].id, "a");
assert.equal(data.unranked_teams.length, 2);

const empty = buildWorkspaceData({ matchups: [] });
assert.equal(empty.team_count, 0);
assert.equal(empty.map_count, 0);
assert.equal(empty.ranked_teams.length, 0);

console.log("workspace-data: all tests passed");
