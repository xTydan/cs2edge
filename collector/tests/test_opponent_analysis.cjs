const assert = require("node:assert/strict");
const { summarize, compareSharedOpponents } = require("../../opponent-analysis.js");

const asOf = "2026-11-30T00:00:00.000Z";
const sample = [
  { team_result: "L", result_type: "played", played_at: "2026-10-31T00:00:00.000Z", maps: [{ result: "L", rounds_for: 8, rounds_against: 13 }] },
  { team_result: "W", result_type: "played", played_at: "2026-11-30T00:00:00.000Z", maps: [{ result: "W", rounds_for: 13, rounds_against: 9 }] },
  { team_result: "W", result_type: "played", played_at: null, maps: [] },
  { team_result: "W", result_type: "forfeit", is_forfeit: true, played_at: "2026-11-30T00:00:00.000Z", maps: [] },
  { team_result: "W", result_type: "played", played_at: "2026-12-01T00:00:00.000Z", maps: [] }
];

const result = summarize(sample, asOf, 30);
assert.equal(result.matches, 4);
assert.equal(result.wins, 3);
assert.equal(result.losses, 1);
assert.equal(result.datedMatches, 2);
assert.equal(result.dateCoveragePct, 50);
assert.ok(Math.abs(result.weightedWinRate - (2 / 3 * 100)) < 1e-9);
assert.ok(Math.abs(result.effectiveSample - 1.8) < 1e-9);
assert.equal(result.freshness, "fresh");
assert.deepEqual(result.recentForm, ["W", "L"]);
assert.equal(result.mapWins, 1);
assert.equal(result.mapLosses, 1);
assert.equal(result.scoredMaps, 2);
assert.equal(result.roundDiff, -1);
assert.equal(result.forfeitsExcluded, 1);

const noDates = summarize([{ team_result: "W", result_type: "played" }], asOf, 30);
assert.equal(noDates.weightedWinRate, null);
assert.equal(noDates.effectiveSample, null);
assert.equal(noDates.freshness, "unknown");

const noAnchor = summarize([{ team_result: "W", result_type: "played", played_at: "2026-11-30T00:00:00Z" }], null, 30);
assert.equal(noAnchor.weightedWinRate, null);

const invalidScores = summarize([{
  team_result: "W", result_type: "played", played_at: asOf,
  maps: [{ result: "W", rounds_for: "", rounds_against: null }]
}], asOf, 30);
assert.equal(invalidScores.roundDiff, null);
assert.equal(invalidScores.scoredMaps, 0);

const history = require("../../data/opponent-history.json");
const actualTeams = Object.values(history.teams || {});
assert.ok(actualTeams.length > 0);
for (const team of actualTeams) {
  const summary = summarize(team.matches, history.collected_at, 30);
  assert.ok(summary.matches <= team.matches.length);
  assert.ok(summary.dateCoveragePct === null || (summary.dateCoveragePct >= 0 && summary.dateCoveragePct <= 100));
  assert.ok(summary.weightedWinRate === null || (summary.weightedWinRate >= 0 && summary.weightedWinRate <= 100));
}

const shared = compareSharedOpponents({
  alpha: { team_name: "Alpha", matches: [
    { opponent_id: "shared-1", team_result: "W", result_type: "played", played_at: "2026-11-30T00:00:00Z" },
    { opponent_id: "shared-2", team_result: "L", result_type: "played", played_at: "2026-11-29T00:00:00Z" },
    { opponent_id: "alpha-only", team_result: "W", result_type: "played", played_at: "2026-11-29T00:00:00Z" },
    { opponent_id: "shared-1", team_result: "W", result_type: "forfeit", is_forfeit: true, played_at: "2026-11-30T00:00:00Z" }
  ] },
  beta: { team_name: "Beta", matches: [
    { opponent_id: "shared-1", team_result: "L", result_type: "played", played_at: "2026-11-30T00:00:00Z" },
    { opponent_id: "shared-2", team_result: "W", result_type: "played", played_at: "2026-11-29T00:00:00Z" },
    { opponent_id: "beta-only", team_result: "W", result_type: "played", played_at: "2026-11-29T00:00:00Z" }
  ] }
}, asOf, 30);
assert.equal(shared.commonOpponentCount, 2);
assert.equal(shared.teams[0].summary.matches, 2);
assert.equal(shared.teams[1].summary.matches, 2);
assert.equal(shared.teams[0].summary.wins, 1);
assert.equal(shared.teams[1].summary.wins, 1);
const oneDayWeight = Math.pow(2, -1 / 30);
assert.ok(Math.abs(shared.weightedWinRateDifference - ((1 - oneDayWeight) / (1 + oneDayWeight) * 100)) < 1e-9);

const noShared = compareSharedOpponents({
  alpha: { matches: [{ opponent_id: "a", team_result: "W", result_type: "played" }] },
  beta: { matches: [{ opponent_id: "b", team_result: "W", result_type: "played" }] }
}, asOf, 30);
assert.equal(noShared.commonOpponentCount, 0);
assert.equal(noShared.weightedWinRateDifference, null);

console.log("opponent-analysis: all tests passed");
