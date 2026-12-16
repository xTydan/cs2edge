/* CS2EDGE original map illustrations (simple SVG scenes in each map's mood; not Valve artwork). */
(function () {
  'use strict';
  const T = {
    Dust2: { sky: ['#f6d9a8', '#e9b872'], ground: '#c98f4e', accent: '#8a5a2b', shapes:
      '<rect x="18" y="38" width="44" height="34" fill="#d9a466"/><path d="M28 72v-18a12 12 0 0 1 24 0v18z" fill="#8a5a2b"/>' +
      '<rect x="92" y="30" width="52" height="42" fill="#e0b073"/><rect x="100" y="40" width="10" height="10" fill="#9b6632"/><rect x="122" y="40" width="10" height="10" fill="#9b6632"/>' +
      '<circle cx="132" cy="16" r="8" fill="#fff4d6" opacity=".9"/>' },
    Mirage: { sky: ['#fbe0c3', '#f1a985'], ground: '#c77b56', accent: '#7c3f2c', shapes:
      '<rect x="20" y="42" width="56" height="30" fill="#e3a07b"/><path d="M30 42a18 18 0 0 1 36 0z" fill="#b9623f"/><rect x="46" y="18" width="4" height="10" fill="#7c3f2c"/>' +
      '<rect x="94" y="28" width="12" height="44" fill="#d48a64"/><path d="M94 28l6-12 6 12z" fill="#7c3f2c"/><rect x="112" y="48" width="34" height="24" fill="#e7ad8a"/><path d="M118 72v-12a6 6 0 0 1 12 0v12z" fill="#7c3f2c"/>' },
    Inferno: { sky: ['#ffd9b0', '#f2895a'], ground: '#a9542f', accent: '#5f2a17', shapes:
      '<rect x="14" y="40" width="40" height="32" fill="#e9b48b"/><path d="M10 40l24-14 24 14z" fill="#b5482a"/>' +
      '<rect x="64" y="22" width="16" height="50" fill="#f0c49c"/><path d="M62 22l10-10 10 10z" fill="#b5482a"/><rect x="69" y="30" width="6" height="8" fill="#5f2a17"/>' +
      '<rect x="92" y="44" width="56" height="28" fill="#e2a77e"/><path d="M88 44l32-16 32 16z" fill="#c25a35"/><rect x="104" y="54" width="8" height="10" fill="#5f2a17"/><rect x="128" y="54" width="8" height="10" fill="#5f2a17"/>' },
    Nuke: { sky: ['#cfe6ef', '#8fbfd2'], ground: '#5b7f8c', accent: '#24414c', shapes:
      '<path d="M22 72c6-20 6-36 0-50h32c-6 14-6 30 0 50z" fill="#d9e5ea"/><path d="M26 24h24" stroke="#8fb3c2" stroke-width="3"/>' +
      '<rect x="74" y="36" width="70" height="36" fill="#9cb9c4"/><rect x="74" y="30" width="70" height="8" fill="#24414c"/>' +
      '<g fill="#f2c94c"><rect x="82" y="48" width="10" height="4"/><rect x="100" y="48" width="10" height="4"/><rect x="118" y="48" width="10" height="4"/></g>' +
      '<circle cx="38" cy="12" r="5" fill="#fff" opacity=".7"/><circle cx="46" cy="8" r="6" fill="#fff" opacity=".6"/>' },
    Ancient: { sky: ['#cfe9cf', '#7fbf8f'], ground: '#3f7a4f', accent: '#1f4a2e', shapes:
      '<path d="M40 72h80v-8h-8v-10h-8v-10h-8v-10h-32v10h-8v10h-8v10h-8z" fill="#a7b88f"/><rect x="72" y="22" width="16" height="12" fill="#6f8461"/>' +
      '<rect x="76" y="58" width="8" height="14" fill="#1f4a2e"/>' +
      '<path d="M10 72c4-26 18-30 22-8M140 72c2-24 14-28 16-6" stroke="#2f6b3d" stroke-width="6" fill="none"/>' +
      '<circle cx="22" cy="40" r="10" fill="#4f9a5e"/><circle cx="148" cy="40" r="11" fill="#4f9a5e"/>' },
    Anubis: { sky: ['#cfe3f5', '#9cc3e4'], ground: '#d6b56e', accent: '#2c4f7a', shapes:
      '<path d="M90 72l30-44 30 44z" fill="#e6c983"/><path d="M120 28l30 44h-30z" fill="#caa65f"/>' +
      '<rect x="14" y="34" width="12" height="38" fill="#e9d6a6"/><rect x="40" y="34" width="12" height="38" fill="#e9d6a6"/><rect x="10" y="28" width="46" height="8" fill="#2c4f7a"/>' +
      '<path d="M60 72c10-4 20-4 30 0" stroke="#4f8fc9" stroke-width="5" fill="none"/>' },
    Cache: { sky: ['#dfe4ea', '#b3bdc8'], ground: '#6c7580', accent: '#2f363d', shapes:
      '<rect x="12" y="50" width="44" height="22" fill="#e1a93a"/><rect x="12" y="50" width="44" height="22" fill="none" stroke="#a87821" stroke-width="2"/>' +
      '<rect x="60" y="50" width="44" height="22" fill="#4f88b8"/><rect x="34" y="30" width="44" height="20" fill="#c95b4a"/>' +
      '<path d="M120 72V14h6v58M126 16h28v5h-28M150 21v14" stroke="#2f363d" stroke-width="4" fill="none"/><rect x="144" y="34" width="12" height="8" fill="#e1a93a"/>' },
    Overpass: { sky: ['#d8ecf6', '#a6d0e6'], ground: '#6f8f6a', accent: '#3d4b55', shapes:
      '<path d="M0 34h160v10H0z" fill="#8a99a4"/><rect x="30" y="44" width="10" height="28" fill="#8a99a4"/><rect x="120" y="44" width="10" height="28" fill="#8a99a4"/>' +
      '<path d="M50 72c10-12 50-12 60 0" fill="#4f9bd1"/><circle cx="80" cy="58" r="3" fill="#fff"/>' },
    Train: { sky: ['#e3e6ea', '#b9c1c9'], ground: '#5d6168', accent: '#2a2e33', shapes:
      '<rect x="14" y="38" width="70" height="26" rx="3" fill="#3f6f8f"/><rect x="20" y="44" width="12" height="8" fill="#cfe2ee"/><rect x="38" y="44" width="12" height="8" fill="#cfe2ee"/>' +
      '<rect x="92" y="42" width="58" height="22" rx="3" fill="#9b4c3b"/><path d="M0 70h160" stroke="#2a2e33" stroke-width="4"/>' },
    Vertigo: { sky: ['#dbe9f7', '#9fc0e3'], ground: '#7a8695', accent: '#323b46', shapes:
      '<rect x="40" y="14" width="80" height="58" fill="#c7ced6"/><g fill="#7f8d9c"><rect x="48" y="22" width="14" height="10"/><rect x="72" y="22" width="14" height="10"/><rect x="96" y="22" width="14" height="10"/>' +
      '<rect x="48" y="40" width="14" height="10"/><rect x="96" y="40" width="14" height="10"/></g><path d="M126 72V8M126 10h30" stroke="#e1a93a" stroke-width="4"/>' },
  };
  const FALLBACK = { sky: ['#e3ecf7', '#bcd1ea'], ground: '#7d93ad', accent: '#2c4566', shapes: '<rect x="50" y="34" width="60" height="38" fill="#cdd9e8"/>' };

  function svg(name, opts) {
    const t = T[name] || FALLBACK;
    const id = 'g' + String(name || 'x').replace(/[^a-z0-9]/gi, '') + Math.random().toString(36).slice(2, 7);
    return '<svg class="map-art' + (opts && opts.cls ? ' ' + opts.cls : '') + '" viewBox="0 0 160 90" preserveAspectRatio="xMidYMid slice" role="img" aria-label="' +
      String(name || 'Map').replace(/[<>"&]/g, '') + '"><defs><linearGradient id="' + id + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + t.sky[0] +
      '"/><stop offset="1" stop-color="' + t.sky[1] + '"/></linearGradient></defs><rect width="160" height="90" fill="url(#' + id + ')"/>' + t.shapes +
      '<rect y="72" width="160" height="18" fill="' + t.ground + '"/><rect y="72" width="160" height="2" fill="' + t.accent + '" opacity=".35"/></svg>';
  }
  window.CS2EDGE_MAP_ART = { svg, has: name => Boolean(T[name]) };
})();
