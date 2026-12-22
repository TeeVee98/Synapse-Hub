// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

'use strict';

function editDistance(a, b) {
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
      // Optimal String Alignment (Damerau-Levenshtein transposition cost = 1)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        dp[i][j] = Math.min(dp[i][j], dp[i - 2][j - 2] + 1);
      }
    }
  }
  return dp[m][n];
}

function suggestSubcommands(input, allowlist, limit = 3) {
  const query = String(input || '').toLowerCase();
  if (!query) return [];
  const maxDist = Math.min(2, Math.max(1, Math.floor(query.length / 2)));
  const scored = [];
  for (const candidate of allowlist) {
    const cand = candidate.toLowerCase();
    const dist = editDistance(query, cand);
    const sameFirst = cand[0] === query[0] ? -0.35 : 0;
    const prefixBonus = query.length >= 2 && cand.startsWith(query.slice(0, 2)) ? -0.25 : 0;
    const subBonus = query.length >= 3 && (cand.includes(query) || query.includes(cand)) ? -0.25 : 0;
    if (dist <= maxDist || (query.length >= 3 && cand.includes(query))) {
      scored.push({ name: candidate, score: dist + sameFirst + prefixBonus + subBonus });
    }
  }
  scored.sort((x, y) => x.score - y.score || x.name.localeCompare(y.name));
  return scored.slice(0, limit).map((item) => item.name);
}

module.exports = { suggestSubcommands };
