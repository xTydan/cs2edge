(function () {
  const originalRenderDetailTab = window.renderDetailTab;
  const pool = window.CS2EDGE_MAP_POOL_DATA || null;
  const comparisons = pool && Array.isArray(pool.matchups) ? pool.matchups : [];
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const pct = v => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toFixed(1)+"%";
  const signed = v => v == null || !Number.isFinite(Number(v)) ? "—" : (Number(v)>0?"+":"")+Number(v).toFixed(1);
  const val = v => v == null ? "—" : String(v);
  function findMatch() {
    const a=document.querySelector("#detailTeamA")?.textContent.trim(), b=document.querySelector("#detailTeamB")?.textContent.trim();
    return comparisons.find(x=>x.team_a===a&&x.team_b===b)||comparisons.find(x=>x.team_a===b&&x.team_b===a)||null;
  }
  function renderComparison() {
    const match=findMatch();
    const card=[...document.querySelectorAll("#detailContent .detail-card")].find(el=>/map pool comparison|map-by-map performance/i.test(el.querySelector("h3")?.textContent||""));
    if(!card)return;
    if(!match){card.innerHTML='<h3>Map-by-map performance</h3><p class="card-sub">No Cito map-pool comparison has been collected for this fixture yet.</p>';return;}
    const an=esc(match.team_a||"Team A"), bn=esc(match.team_b||"Team B");
    const rows=(match.maps||[]).map(row=>{
      const a=row.team||{},b=row.opponent||{},h=row.head_to_head||{},p=row.provider_edge||{},m=row.cs2edge_assessment||{};
      const source=p.edge==="team"?an:p.edge==="opponent"?bn:p.edge==="even"?"Even":"Insufficient sample";
      const model=m.edge==="team"?an:m.edge==="opponent"?bn:m.edge==="even"?"Even":"No score";
      const score=m.score==null?"—":(Number(m.score)>0?"+":"")+Number(m.score).toFixed(1);
      const h2h=h.played?val(h.team_wins)+"-"+val(h.opponent_wins)+" ("+h.played+")":"No H2H";
      return '<tr><td><span class="map-badge">'+esc(row.map||"—")+'</span><small class="map-pool-sample">'+esc((a.sample||"unknown")+" / "+(b.sample||"unknown"))+' sample</small></td>'+
      '<td><strong>'+pct(a.win_rate_pct)+'</strong><small class="map-pool-sample">'+val(a.wins)+'-'+val(a.losses)+' · '+val(a.played)+' maps</small></td>'+
      '<td><strong>'+pct(b.win_rate_pct)+'</strong><small class="map-pool-sample">'+val(b.wins)+'-'+val(b.losses)+' · '+val(b.played)+' maps</small></td>'+
      '<td>'+signed(a.avg_round_diff)+' / '+signed(b.avg_round_diff)+'</td>'+
      '<td><small>Pick '+pct(a.pick_rate_pct)+' / '+pct(b.pick_rate_pct)+'<br>Ban '+pct(a.ban_rate_pct)+' / '+pct(b.ban_rate_pct)+'</small></td>'+
      '<td>'+h2h+'</td><td><span class="map-edge-label '+esc(p.edge||"unknown")+'">'+source+'</span><small class="map-pool-sample">'+esc(p.basis==="insufficient_sample"?"Insufficient sample":(p.basis||"Provider measurement"))+'</small></td>'+
      '<td><span class="map-score '+esc(m.edge||"unknown")+'">'+score+'</span><small class="map-pool-sample">'+esc(model)+' · '+esc(m.confidence||"insufficient")+' confidence</small></td></tr>';
    }).join("");
    const retrieved=match.retrieved_at?new Date(match.retrieved_at).toLocaleString():"—";
    card.innerHTML='<h3>Map-by-map performance</h3><p class="card-sub">Cito source measurements are separate from the experimental CS2EDGE index.</p>'+
      '<div class="map-index-note"><strong>Experimental Map Advantage Index v1</strong><span>70% sample-shrunk map win-rate difference + 30% sample-shrunk average round-differential difference. Minimum 5 maps per team. Descriptive only: not opponent-adjusted and not a match prediction. Veto and H2H are context, not score inputs.</span></div>'+
      '<div class="table-wrap"><table class="map-table map-pool-table"><thead><tr><th>MAP / SAMPLE</th><th>'+an+'</th><th>'+bn+'</th><th>AVG ROUND DIFF A/B</th><th>PICK / BAN A/B</th><th>H2H A-B</th><th>CITO SOURCE EDGE</th><th>CS2EDGE INDEX</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
      '<div class="map-pool-footnote">Source: Cito API · '+esc(match.window?.days||pool.lookback_days||"—")+'-day window · retrieved '+esc(retrieved)+' · team match samples: '+esc(match.sample?.teamMatches??"—")+' / '+esc(match.sample?.opponentMatches??"—")+'. Missing values remain unavailable; small samples are not treated as strong evidence.</div>';
  }
  window.renderDetailTab=function(tab){originalRenderDetailTab(tab);if(tab==="overview"||tab==="maps")renderComparison();};
})();