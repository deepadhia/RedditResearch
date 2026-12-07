// Reddit Intelligence Opportunity Radar - Frontend Application Logic

const state = {
  tier: 'ALL',
  action: 'ALL',
  track: 'ALL',
  compLevel: 'ALL',
  subreddit: 'ALL',
  search: '',
  page: 1,
  limit: 24,
  view: 'grid',
  activeDetailId: null,
  stats: null
};

// DOM elements
const els = {
  kpiDmNow: document.getElementById('kpi-dm-now'),
  kpiP1: document.getElementById('kpi-p1'),
  kpiP2: document.getElementById('kpi-p2'),
  kpiP3: document.getElementById('kpi-p3'),
  kpiLowComp: document.getElementById('kpi-low-comp'),
  kpiCareerIntel: document.getElementById('kpi-career-intel'),
  kpiTotal: document.getElementById('kpi-total'),
  badgeCareerIntel: document.getElementById('badge-career-intel'),
  
  searchInput: document.getElementById('search-input'),
  subSelect: document.getElementById('sub-select'),
  compSelect: document.getElementById('comp-select'),
  
  oppGrid: document.getElementById('opp-grid'),
  tableContainer: document.getElementById('table-container'),
  tableBody: document.getElementById('table-body'),
  
  pageInfo: document.getElementById('page-info'),
  btnPrevPage: document.getElementById('btn-prev-page'),
  btnNextPage: document.getElementById('btn-next-page'),
  
  modalOverlay: document.getElementById('modal-overlay'),
  drawer: document.getElementById('drawer'),
  drawerBody: document.getElementById('drawer-body'),
  drawerClose: document.getElementById('drawer-close'),
  
  viewCardsBtn: document.getElementById('view-cards-btn'),
  viewTableBtn: document.getElementById('view-table-btn')
};

// Initialize Application
document.addEventListener('DOMContentLoaded', () => {
  initEventListeners();
  loadStats();
  loadOpportunities();
});

function initEventListeners() {
  // Search input debounced
  let debounceTimer;
  els.searchInput.addEventListener('input', (e) => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      state.search = e.target.value;
      state.page = 1;
      loadOpportunities();
    }, 250);
  });

  // Select dropdowns
  els.subSelect.addEventListener('change', (e) => {
    state.subreddit = e.target.value;
    state.page = 1;
    loadOpportunities();
  });

  els.compSelect.addEventListener('change', (e) => {
    state.compLevel = e.target.value;
    state.page = 1;
    loadOpportunities();
  });

  // Filter pills
  document.querySelectorAll('.filter-btn[data-tier]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn[data-tier]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.tier = btn.dataset.tier;
      
      // Auto-clear conflicting competition dropdown
      if (state.tier === 'P3' && state.compLevel === 'LOW_APPARENT') {
        state.compLevel = 'ALL';
        els.compSelect.value = 'ALL';
      } else if (state.tier === 'P1' && state.compLevel === 'HIGH_APPARENT') {
        state.compLevel = 'ALL';
        els.compSelect.value = 'ALL';
      }

      state.page = 1;
      loadOpportunities();
    });
  });

  document.querySelectorAll('.filter-btn[data-action]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn[data-action]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.action = btn.dataset.action;
      state.page = 1;
      loadOpportunities();
    });
  });

  document.querySelectorAll('.filter-btn[data-track]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.filter-btn[data-track]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.track = btn.dataset.track;

      // When switching to Career Intelligence, clear any conflicting DM_NOW/tier filters
      if (state.track === 'CAREER_INTELLIGENCE' && (state.action === 'DM_NOW' || state.tier !== 'ALL')) {
        state.action = 'ALL';
        state.tier = 'ALL';
        syncFilterPills();
      }

      state.page = 1;
      loadOpportunities();
    });
  });

  // KPI card clicks as dedicated 1-click focus filters
  document.querySelectorAll('.kpi-card[data-filter-action]').forEach(card => {
    card.addEventListener('click', () => {
      applyKpiFilter('action', card.dataset.filterAction);
    });
  });

  document.querySelectorAll('.kpi-card[data-filter-tier]').forEach(card => {
    card.addEventListener('click', () => {
      applyKpiFilter('tier', card.dataset.filterTier);
    });
  });

  document.querySelectorAll('.kpi-card[data-filter-comp]').forEach(card => {
    card.addEventListener('click', () => {
      applyKpiFilter('comp', card.dataset.filterComp);
    });
  });

  document.querySelectorAll('.kpi-card[data-filter-track]').forEach(card => {
    card.addEventListener('click', () => {
      applyKpiFilter('track', card.dataset.filterTrack);
    });
  });

  // Pagination
  els.btnPrevPage.addEventListener('click', () => {
    if (state.page > 1) {
      state.page--;
      loadOpportunities();
      window.scrollTo({ top: 400, behavior: 'smooth' });
    }
  });

  els.btnNextPage.addEventListener('click', () => {
    state.page++;
    loadOpportunities();
    window.scrollTo({ top: 400, behavior: 'smooth' });
  });

  // View toggle
  els.viewCardsBtn.addEventListener('click', () => {
    state.view = 'grid';
    els.viewCardsBtn.classList.add('active');
    els.viewTableBtn.classList.remove('active');
    els.oppGrid.style.display = 'grid';
    els.tableContainer.classList.remove('active');
  });

  els.viewTableBtn.addEventListener('click', () => {
    state.view = 'table';
    els.viewTableBtn.classList.add('active');
    els.viewCardsBtn.classList.remove('active');
    els.oppGrid.style.display = 'none';
    els.tableContainer.classList.add('active');
  });

  // Drawer close
  els.drawerClose.addEventListener('click', closeDetail);
  els.modalOverlay.addEventListener('click', closeDetail);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeDetail();
  });

  // Reset all filters button
  const btnResetAll = document.getElementById('btn-reset-all');
  if (btnResetAll) {
    btnResetAll.addEventListener('click', resetAllFilters);
  }
}

function applyKpiFilter(type, val) {
  // Highlight active KPI card
  document.querySelectorAll('.kpi-card').forEach(c => c.classList.remove('active'));

  // Reset secondary filters to guarantee the count matches the KPI number
  state.search = '';
  state.subreddit = 'ALL';
  state.track = 'ALL';
  state.page = 1;
  els.searchInput.value = '';
  els.subSelect.value = 'ALL';

  if (type === 'action') {
    state.action = val;
    state.tier = 'ALL';
    state.compLevel = 'ALL';
    const card = document.querySelector(`.kpi-card[data-filter-action="${val}"]`);
    if (card) card.classList.add('active');
  } else if (type === 'tier') {
    state.tier = val;
    state.action = 'ALL';
    state.compLevel = 'ALL';
    const card = document.querySelector(`.kpi-card[data-filter-tier="${val}"]`);
    if (card) card.classList.add('active');
  } else if (type === 'comp') {
    state.compLevel = val;
    state.tier = 'ALL';
    state.action = 'ALL';
    const card = document.querySelector(`.kpi-card[data-filter-comp="${val}"]`);
    if (card) card.classList.add('active');
  } else if (type === 'track') {
    state.track = val;
    state.tier = 'ALL';
    state.action = 'ALL';
    state.compLevel = 'ALL';
    const card = document.querySelector(`.kpi-card[data-filter-track="${val}"]`);
    if (card) card.classList.add('active');
  } else if (type === 'all') {
    state.tier = 'ALL';
    state.action = 'ALL';
    state.compLevel = 'ALL';
    const card = document.querySelector('.kpi-card.total');
    if (card) card.classList.add('active');
  }

  els.compSelect.value = state.compLevel;
  syncFilterPills();
  loadOpportunities();
}

function resetAllFilters() {
  applyKpiFilter('all', 'ALL');
}

function syncFilterPills() {
  document.querySelectorAll('.filter-btn[data-tier]').forEach(b => {
    b.classList.toggle('active', b.dataset.tier === state.tier);
  });
  document.querySelectorAll('.filter-btn[data-action]').forEach(b => {
    b.classList.toggle('active', b.dataset.action === state.action);
  });
  document.querySelectorAll('.filter-btn[data-track]').forEach(b => {
    b.classList.toggle('active', b.dataset.track === state.track);
  });
}

async function loadStats() {
  try {
    const res = await fetch('/api/stats');
    const data = await res.json();
    state.stats = data;

    els.kpiDmNow.textContent = data.actions.DM_NOW.toLocaleString();
    els.kpiP1.textContent = data.tiers.P1.toLocaleString();
    els.kpiP2.textContent = data.tiers.P2.toLocaleString();
    els.kpiP3.textContent = data.tiers.P3.toLocaleString();
    els.kpiLowComp.textContent = data.competition.LOW_APPARENT.toLocaleString();
    els.kpiTotal.textContent = data.total_opportunities.toLocaleString();

    if (els.kpiCareerIntel && data.career_intelligence) {
      els.kpiCareerIntel.textContent = data.career_intelligence.observed.toLocaleString();
    }
    if (els.badgeCareerIntel && data.career_intelligence) {
      els.badgeCareerIntel.textContent = `(${data.career_intelligence.observed.toLocaleString()})`;
    }

    // Populate subreddits dropdown
    els.subSelect.innerHTML = '<option value="ALL">All Monitored Subreddits</option>';
    data.subreddits.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s.name;
      opt.textContent = `r/${s.name} (${s.count.toLocaleString()})`;
      els.subSelect.appendChild(opt);
    });

  } catch (err) {
    console.error('Failed to load stats:', err);
  }
}

async function loadOpportunities() {
  try {
    const params = new URLSearchParams({
      page: state.page,
      limit: state.limit
    });

    if (state.tier !== 'ALL') params.append('tier', state.tier);
    if (state.action !== 'ALL') params.append('action', state.action);
    if (state.compLevel !== 'ALL') params.append('comp_level', state.compLevel);
    if (state.subreddit !== 'ALL') params.append('subreddit', state.subreddit);
    if (state.track !== 'ALL') params.append('track', state.track);
    if (state.search.trim()) params.append('search', state.search.trim());

    els.oppGrid.innerHTML = `
      <div style="grid-column: 1/-1; text-align: center; padding: 4rem; color: var(--text-muted)">
        <div class="pulse-dot" style="margin: 0 auto 1rem; width: 14px; height: 14px;"></div>
        Scanning Reddit Opportunity Radar...
      </div>
    `;

    const res = await fetch(`/api/opportunities?${params.toString()}`);
    const data = await res.json();

    renderOpportunities(data.items);
    renderTable(data.items);

    // Update pagination controls
    const totalPages = data.pages || 1;
    els.pageInfo.textContent = `Showing page ${data.page} of ${totalPages} (${data.total.toLocaleString()} opportunities)`;
    els.btnPrevPage.disabled = data.page <= 1;
    els.btnNextPage.disabled = data.page >= totalPages;

  } catch (err) {
    console.error('Failed to load opportunities:', err);
    els.oppGrid.innerHTML = `<div style="grid-column: 1/-1; color: var(--accent-rose); padding: 2rem;">Error loading data: ${err.message}</div>`;
  }
}

function renderOpportunities(items) {
  if (!items.length) {
    const activeFilters = [];
    if (state.tier !== 'ALL') activeFilters.push(`Priority: ${state.tier}`);
    if (state.action !== 'ALL') activeFilters.push(`Action: ${state.action}`);
    if (state.compLevel !== 'ALL') activeFilters.push(`Competition: ${state.compLevel.replace('_APPARENT', '')}`);
    if (state.subreddit !== 'ALL') activeFilters.push(`Subreddit: r/${state.subreddit}`);
    if (state.track !== 'ALL') activeFilters.push(`Track: ${state.track}`);
    if (state.search.trim()) activeFilters.push(`Search: "${state.search}"`);

    const filterMsg = activeFilters.join(' + ') || 'None';
    const isP3LowConflict = (state.tier === 'P3' && state.compLevel === 'LOW_APPARENT');

    els.oppGrid.innerHTML = `
      <div style="grid-column: 1/-1; text-align: center; padding: 3.5rem 1.5rem; color: var(--text-muted)">
        <div style="font-size: 2.2rem; margin-bottom: 0.5rem;">🔍</div>
        <h4 style="font-size: 1.15rem; color: var(--text-main); margin-bottom: 0.4rem;">0 Opportunities Found For Active Criteria</h4>
        <p style="font-size: 0.85rem; color: var(--text-muted); margin-bottom: 0.75rem;">
          Current criteria: <strong style="color: var(--accent-cyan);">${escapeHtml(filterMsg)}</strong>
        </p>
        ${isP3LowConflict ? `
          <div style="margin: 0.75rem auto 1.25rem; padding: 0.75rem 1rem; background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 8px; max-width: 580px; font-size: 0.82rem; color: #fde68a; line-height: 1.5; text-align: left;">
            ⚡ <strong>Why this combination returned 0:</strong><br>
            • <strong>P3 Selective</strong> is specifically for <em>High or Medium competition</em> threads where you have a technical differentiation angle.<br>
            • Posts with <em>Low Apparent Competition</em> are automatically prioritized into <strong>P1 (Attack Now)</strong>.<br>
            • Therefore, no opportunity can be both <em>P3</em> and <em>Low Competition</em> at the same time.
          </div>
        ` : ''}
        <div style="display: flex; gap: 0.75rem; justify-content: center; margin-top: 1rem;">
          ${state.tier === 'P3' ? `
            <button class="btn-primary" onclick="applyKpiFilter('tier', 'P3')">
              View All 41 P3 Leads
            </button>
          ` : ''}
          <button class="btn-outline" onclick="resetAllFilters()">
            ↺ Clear All Filters
          </button>
        </div>
      </div>
    `;
    return;
  }

  els.oppGrid.innerHTML = '';
  items.forEach(item => {
    const card = document.createElement('div');
    card.className = 'opp-card';

    // Velocity color formatting
    const vel = Number(item.engagement_velocity || 0).toFixed(1);
    let velBadge = `${vel}/hr`;
    if (vel > 2.0) velBadge = `🔥 ${vel}/hr (crowded)`;

    // Budget display
    const budget = extractBudgetSnippet(item.commercial_evidence) || 'Budget negotiable';

    // Differentiation angle
    const diffHtml = item.differentiation_angle ? `
      <div class="diff-angle-box">
        ⚡ <strong>Differentiation:</strong> ${escapeHtml(item.differentiation_angle)}
      </div>
    ` : '';

    // Relative post age
    const ageHours = Math.max(1, Math.round((Date.now() / 1000 - item.created_utc) / 3600));
    const ageStr = ageHours < 24 ? `${ageHours}h ago` : `${(ageHours / 24).toFixed(1)}d ago`;

    // URLs
    const permalinkUrl = `https://reddit.com${item.permalink}`;
    const oldRedditUrl = `https://old.reddit.com${item.permalink}`;
    const composeDmUrl = `https://www.reddit.com/message/compose/?to=${encodeURIComponent(item.author)}&subject=${encodeURIComponent(item.title.substring(0, 50))}`;
    const authorUrl = `https://reddit.com/user/${item.author}`;

    // Outcome badge if logged
    const outcomeHtml = item.outcome_status ? `
      <span class="action-badge" style="background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4);">
        Logged: ${item.outcome_status}
      </span>
    ` : '';

    // Career intelligence badge
    const isCareerIntel = item.opportunity_type === 'CAREER_INTELLIGENCE';
    const careerIntelHtml = isCareerIntel ? `
      <span class="action-badge" style="background: rgba(56, 189, 248, 0.15); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35);">
        🧠 Market Intel
      </span>
    ` : '';

    // Skills pills
    const skillsList = (item.technical_match || '')
      .split(',')
      .map(s => s.trim())
      .filter(s => s.length > 0 && s.length < 25)
      .slice(0, 4);
    const skillsHtml = skillsList.length ? `
      <div class="skills-row">
        ${skillsList.map(s => `<span class="skill-pill">${escapeHtml(s)}</span>`).join('')}
      </div>
    ` : '';

    // Problem or match summary snippet
    const snippet = item.why_matched || item.problem_summary || '';
    const snippetHtml = snippet ? `
      <p class="problem-snippet" title="${escapeHtml(snippet)}">${escapeHtml(snippet)}</p>
    ` : '';

    card.innerHTML = `
      <div>
        <div class="card-header">
          <div class="badges-group">
            <span class="tier-badge ${item.priority_tier}">${item.priority_tier}</span>
            <span class="action-badge ${item.action}">${item.action.replace('_', ' ')}</span>
            ${careerIntelHtml}
            ${outcomeHtml}
          </div>
          <div style="display: flex; gap: 0.5rem; align-items: center;">
            <a href="${authorUrl}" target="_blank" rel="noopener noreferrer" class="author-link" title="View Reddit author profile">u/${escapeHtml(item.author)}</a>
            <span class="sub-tag">r/${item.subreddit} • ${ageStr}</span>
          </div>
        </div>

        <h3 class="card-title">
          <a href="${permalinkUrl}" target="_blank" rel="noopener noreferrer" class="card-title-link" title="Open on Reddit: ${escapeHtml(item.title)}">
            ${escapeHtml(item.title)}
          </a>
        </h3>

        ${snippetHtml}

        <div class="comp-box">
          <div class="comp-metric-row">
            <span style="color: var(--text-subtle);">Competition:</span>
            <span class="comp-level-pill ${item.competition_level}">
              ${item.competition_level.replace('_APPARENT', '')} (${item.competition_confidence})
            </span>
          </div>
          <div class="comp-metric-row">
            <span style="color: var(--text-subtle);">Engagement:</span>
            <span class="velocity-text">${item.num_comments} comments (${velBadge})</span>
          </div>
        </div>

        ${diffHtml}
        ${skillsHtml}
      </div>

      <div class="card-footer">
        <span class="budget-tag" title="${escapeHtml(budget)}">
          💵 ${escapeHtml(budget.length > 20 ? budget.substring(0, 20) + '...' : budget)}
        </span>
        <div class="card-actions">
          <a href="${permalinkUrl}" target="_blank" rel="noopener noreferrer" class="btn-reddit" title="Open modern Reddit post">
            Reddit ↗
          </a>
          <a href="${oldRedditUrl}" target="_blank" rel="noopener noreferrer" class="btn-old-reddit" title="Fallback: Open on Old Reddit (bypasses network block)">
            Old ↗
          </a>
          <a href="${composeDmUrl}" target="_blank" rel="noopener noreferrer" class="btn-dm" title="Compose direct DM to author on Reddit">
            ✉️ DM
          </a>
          <button class="btn-inspect" onclick="openDetail('${item.id}')" title="Open full dossier and outreach tracker">Dossier →</button>
        </div>
      </div>
    `;

    els.oppGrid.appendChild(card);
  });
}

function renderTable(items) {
  els.tableBody.innerHTML = '';
  if (!items.length) {
    els.tableBody.innerHTML = `
      <tr>
        <td colspan="9" style="text-align: center; padding: 3rem; color: var(--text-muted)">
          No matching opportunities found for active filter combination. 
          <button class="btn-primary" style="margin-left: 1rem; padding: 4px 10px; font-size: 0.75rem;" onclick="resetAllFilters()">↺ Reset Filters</button>
        </td>
      </tr>
    `;
    return;
  }
  items.forEach(item => {
    const tr = document.createElement('tr');
    const budget = extractBudgetSnippet(item.commercial_evidence) || '—';
    const vel = Number(item.engagement_velocity || 0).toFixed(1);
    const permalinkUrl = `https://reddit.com${item.permalink}`;
    const oldRedditUrl = `https://old.reddit.com${item.permalink}`;
    const careerIntelTag = item.opportunity_type === 'CAREER_INTELLIGENCE' ? `
      <span style="display: block; font-size: 0.68rem; color: #38bdf8; margin-top: 3px; font-weight: 500;">🧠 Market Intel</span>
    ` : '';

    tr.innerHTML = `
      <td><span class="tier-badge ${item.priority_tier}">${item.priority_tier}</span></td>
      <td>
        <span class="action-badge ${item.action}">${item.action}</span>
        ${careerIntelTag}
      </td>
      <td><span class="sub-tag">r/${item.subreddit}</span></td>
      <td style="max-width: 320px; font-weight: 600;" title="${escapeHtml(item.title)}">
        <a href="${permalinkUrl}" target="_blank" rel="noopener noreferrer" class="card-title-link">
          ${escapeHtml(item.title)}
        </a>
      </td>
      <td style="color: var(--accent-emerald); font-weight: 600;">${escapeHtml(budget)}</td>
      <td><span class="comp-level-pill ${item.competition_level}">${item.competition_level.replace('_APPARENT', '')}</span></td>
      <td style="font-family: 'JetBrains Mono', monospace;">${item.num_comments} (${vel}/hr)</td>
      <td>${item.cv_match.replace('CV_MATCH_', '')}</td>
      <td>
        <div style="display: flex; gap: 4px;">
          <a href="${permalinkUrl}" target="_blank" rel="noopener noreferrer" class="btn-reddit" style="padding: 2px 6px; font-size: 0.72rem;" title="Open Reddit post">Reddit ↗</a>
          <a href="${oldRedditUrl}" target="_blank" rel="noopener noreferrer" class="btn-old-reddit" style="padding: 2px 6px; font-size: 0.72rem;" title="Fallback Old Reddit (unblocked)">Old ↗</a>
          <button class="btn-inspect" style="padding: 2px 6px; font-size: 0.72rem;" onclick="openDetail('${item.id}')">Dossier</button>
        </div>
      </td>
    `;
    els.tableBody.appendChild(tr);
  });
}

async function openDetail(oppId) {
  state.activeDetailId = oppId;
  els.drawerBody.innerHTML = `
    <div style="text-align: center; padding: 4rem; color: var(--text-muted)">
      Loading opportunity intelligence...
    </div>
  `;
  els.modalOverlay.classList.add('open');
  els.drawer.classList.add('open');

  try {
    const res = await fetch(`/api/opportunity/${oppId}`);
    const data = await res.json();
    renderDrawerContent(data);
  } catch (err) {
    console.error('Failed to load detail:', err);
    els.drawerBody.innerHTML = `<div style="color: var(--accent-rose)">Failed to load: ${err.message}</div>`;
  }
}

function closeDetail() {
  els.modalOverlay.classList.remove('open');
  els.drawer.classList.remove('open');
  state.activeDetailId = null;
}

function renderDrawerContent(d) {
  const vel = Number(d.engagement_velocity || 0).toFixed(2);
  const permalinkUrl = `https://reddit.com${d.permalink}`;
  const oldRedditUrl = `https://old.reddit.com${d.permalink}`;
  const composeDmUrl = `https://www.reddit.com/message/compose/?to=${encodeURIComponent(d.author)}&subject=${encodeURIComponent(d.title.substring(0, 50))}`;

  // Competition evidence items
  const evidenceItems = (d.competition_evidence || []).map(e => `
    <li>
      <span class="evidence-bullet">▸</span>
      <span>${escapeHtml(e)}</span>
    </li>
  `).join('');

  // Observed facts items
  const factsItems = (d.observed_facts || []).map(f => `
    <li>
      <span class="evidence-bullet">✓</span>
      <span>${escapeHtml(f)}</span>
    </li>
  `).join('');

  // Outcome history items
  const historyHtml = (d.history || []).map(h => `
    <div style="font-size: 0.78rem; padding: 4px 0; border-bottom: 1px solid var(--border-subtle); color: var(--text-muted)">
      <strong>${h.new_status}</strong> (${h.created_at}) ${h.notes ? `— <em>${escapeHtml(h.notes)}</em>` : ''}
    </div>
  `).join('');

  els.drawerBody.innerHTML = `
    <!-- Top Metadata -->
    <div style="display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: center;">
      <span class="tier-badge ${d.priority_tier}">${d.priority_tier}</span>
      <span class="action-badge ${d.action}">${d.action.replace('_', ' ')}</span>
      <span class="comp-level-pill ${d.competition_level}">${d.competition_level} (${d.competition_confidence} Conf)</span>
      <span class="sub-tag">r/${d.subreddit} • u/${d.author}</span>
    </div>

    <!-- Title & Links -->
    <div>
      <h2 style="font-size: 1.25rem; font-weight: 800; line-height: 1.3; margin-bottom: 0.75rem;">
        ${escapeHtml(d.title)}
      </h2>
      <div style="display: flex; gap: 0.5rem; flex-wrap: wrap; margin-bottom: 0.85rem;">
        <a href="${permalinkUrl}" target="_blank" rel="noopener noreferrer" class="btn-reddit" style="padding: 0.45rem 0.85rem;" title="Open standard Reddit thread">
          Reddit ↗
        </a>
        <a href="${oldRedditUrl}" target="_blank" rel="noopener noreferrer" class="btn-old-reddit" style="padding: 0.45rem 0.85rem;" title="Bypasses Reddit's network security block screen">
          Old Reddit ↗ (Unblocked)
        </a>
        <a href="${composeDmUrl}" target="_blank" rel="noopener noreferrer" class="btn-dm" style="padding: 0.45rem 0.85rem;" title="Send direct private message to author">
          ✉️ Send DM (u/${escapeHtml(d.author)})
        </a>
        <button class="btn-outline" onclick="navigator.clipboard.writeText('u/${escapeHtml(d.author)}').then(()=>alert('Copied author username: u/${escapeHtml(d.author)}'))" title="Copy author handle to clipboard">
          📋 Copy u/${escapeHtml(d.author)}
        </button>
        <button class="btn-outline" onclick="copyPitch('${d.id}')" title="Copy pitch angle">
          📋 Copy Pitch
        </button>
      </div>

      <!-- Network Block Bypass Notice -->
      <div style="background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 8px; padding: 0.65rem 0.85rem; font-size: 0.78rem; color: #bae6fd; display: flex; align-items: center; gap: 8px; margin-bottom: 0.75rem;">
        <span style="font-size: 1rem;">🛡️</span>
        <span><strong>Network Block Workaround:</strong> If Reddit shows <em>"blocked by network security"</em>, use <strong>Old Reddit ↗</strong> or <strong>Send DM ✉️</strong>. The full unedited post text is already saved locally below.</span>
      </div>
    </div>

    <!-- Recommended Pitch & Next Step -->
    <div class="detail-box" style="background: rgba(139, 92, 246, 0.06); border-color: rgba(139, 92, 246, 0.3);">
      <div class="section-title" style="color: var(--accent-purple);">
        🎯 Tactical Pitch Strategy & Angle
      </div>
      <div style="font-size: 0.88rem; color: #ede9fe; font-weight: 600; margin-bottom: 0.5rem;">
        ${escapeHtml(d.recommended_next_step || 'Analyze problem and send targeted technical proposal.')}
      </div>
      ${d.differentiation_angle ? `
        <div style="font-size: 0.82rem; color: var(--text-muted); background: rgba(0, 0, 0, 0.25); padding: 0.5rem 0.75rem; border-radius: 6px;">
          <strong>Technical Moat / Angle:</strong> ${escapeHtml(d.differentiation_angle)}
        </div>
      ` : ''}
    </div>

    <!-- Competition Evidence -->
    <div class="detail-box">
      <div class="section-title">
        🔍 Observable Competition Evidence
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; margin-bottom: 0.75rem;">
        <div style="font-size: 0.8rem; color: var(--text-subtle);">
          Total Comments: <strong style="color: var(--text-main); font-family: monospace;">${d.num_comments}</strong>
        </div>
        <div style="font-size: 0.8rem; color: var(--text-subtle);">
          Engagement Velocity: <strong style="color: var(--text-main); font-family: monospace;">${vel} / hr</strong>
        </div>
        <div style="font-size: 0.8rem; color: var(--text-subtle);">
          Stated Applicants: <strong style="color: var(--text-main); font-family: monospace;">${d.applicant_count !== null ? d.applicant_count : 'Not Stated'}</strong>
        </div>
        <div style="font-size: 0.8rem; color: var(--text-subtle);">
          Verification: <strong style="color: var(--accent-emerald); font-family: monospace;">${d.verification_status}</strong>
        </div>
      </div>
      <ul class="evidence-list">
        ${evidenceItems || '<li><span class="evidence-bullet">▸</span> No explicit competition phrases detected.</li>'}
      </ul>
    </div>

    <!-- Technical & Commercial Fit -->
    <div class="detail-box">
      <div class="section-title">
        🛠️ Technical & Commercial Audit
      </div>
      <p style="font-size: 0.84rem; margin-bottom: 0.5rem; color: var(--text-muted)">
        <strong>Stack Match:</strong> ${escapeHtml(d.why_matched || d.technical_match || 'Adjacent technical alignment')}
      </p>
      <p style="font-size: 0.84rem; margin-bottom: 0.5rem; color: var(--text-muted)">
        <strong>Commercial Terms:</strong> ${escapeHtml(d.commercial_evidence || 'No budget stated')}
      </p>
      <p style="font-size: 0.84rem; color: var(--text-muted)">
        <strong>Delivery Feasibility:</strong> ${d.delivery_fit} (${d.weekend_fit})
      </p>
    </div>

    <!-- Original Post Content -->
    <div class="detail-box">
      <div class="section-title">
        📄 Original Reddit Post Body
      </div>
      <div style="font-size: 0.84rem; color: var(--text-muted); white-space: pre-wrap; max-height: 240px; overflow-y: auto; background: rgba(0,0,0,0.25); padding: 0.75rem; border-radius: 6px; font-family: inherit;">
        ${escapeHtml(d.body || '(No selftext body provided)')}
      </div>
    </div>

    <!-- Outreach & Real-World Outcome Logging -->
    <div class="outreach-panel">
      <div class="section-title" style="color: var(--accent-emerald);">
        📈 Real-World Conversion Tracker
      </div>
      <form id="outcome-form" onsubmit="handleSaveOutcome(event, '${d.id}')">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; margin-bottom: 0.75rem;">
          <div class="form-group">
            <label class="form-label">Outreach Status</label>
            <select id="outcome-status" class="form-input">
              <option value="DISCOVERED" ${d.outcome_status === 'DISCOVERED' ? 'selected' : ''}>DISCOVERED (Queue)</option>
              <option value="CONTACTED" ${d.outcome_status === 'CONTACTED' ? 'selected' : ''}>CONTACTED (DM Sent)</option>
              <option value="REPLIED" ${d.outcome_status === 'REPLIED' ? 'selected' : ''}>REPLIED (First Response)</option>
              <option value="CONVERSATION" ${d.outcome_status === 'CONVERSATION' ? 'selected' : ''}>CONVERSATION (Technical Chat)</option>
              <option value="CALL_SCHEDULED" ${d.outcome_status === 'CALL_SCHEDULED' ? 'selected' : ''}>CALL_SCHEDULED (Discovery)</option>
              <option value="PROPOSAL_SENT" ${d.outcome_status === 'PROPOSAL_SENT' ? 'selected' : ''}>PROPOSAL_SENT (Terms Sent)</option>
              <option value="PAID" ${d.outcome_status === 'PAID' ? 'selected' : ''}>PAID (Deal Won 🎉)</option>
              <option value="NO_RESPONSE" ${d.outcome_status === 'NO_RESPONSE' ? 'selected' : ''}>NO_RESPONSE (Ghosted)</option>
              <option value="REJECTED" ${d.outcome_status === 'REJECTED' ? 'selected' : ''}>REJECTED (Declined)</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Revenue Amount ($/₹)</label>
            <input type="number" id="outcome-amount" class="form-input" placeholder="e.g. 1000" value="${d.outcome_amount || ''}" />
          </div>
        </div>
        <div class="form-group" style="margin-bottom: 0.75rem;">
          <label class="form-label">Notes & Time Spent</label>
          <textarea id="outcome-notes" class="form-textarea" rows="2" placeholder="e.g. Spent 15 mins drafting technical outline on Document AI pipeline...">${escapeHtml(d.outcome_notes || '')}</textarea>
        </div>
        <button type="submit" class="btn-primary" style="width: 100%;">
          💾 Save Outcome to Database
        </button>
      </form>

      ${historyHtml ? `
        <div style="margin-top: 0.75rem; padding-top: 0.75rem; border-top: 1px solid var(--border-subtle);">
          <div style="font-size: 0.72rem; text-transform: uppercase; color: var(--text-subtle); margin-bottom: 4px;">Status Audit Trail</div>
          ${historyHtml}
        </div>
      ` : ''}
    </div>
  `;
}

async function handleSaveOutcome(e, oppId) {
  e.preventDefault();
  const status = document.getElementById('outcome-status').value;
  const amountVal = document.getElementById('outcome-amount').value;
  const notes = document.getElementById('outcome-notes').value;

  const payload = {
    opportunity_id: oppId,
    status: status,
    amount: amountVal ? parseFloat(amountVal) : null,
    notes: notes,
    currency: 'USD'
  };

  try {
    const res = await fetch('/api/outcome', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const result = await res.json();
    alert(`Success: Status updated to ${status} for ${oppId}`);
    loadStats();
    loadOpportunities();
    openDetail(oppId); // refresh detail view
  } catch (err) {
    alert('Failed to save outcome: ' + err.message);
  }
}

function copyPitch(oppId) {
  const d = state.activeDetailId;
  const text = `Opportunity: ${oppId}\nTarget URL: https://reddit.com\nStrategy: Use differentiation angle with portfolio links.`;
  navigator.clipboard.writeText(text).then(() => {
    alert('Copied pitch strategy to clipboard!');
  });
}

function extractBudgetSnippet(evidence) {
  if (!evidence) return null;
  const match = evidence.match(/(\$\d[\d,]*(?:\/\w+)?|\d+\s*(?:USD|k|EUR|GBP))/i);
  return match ? match[0] : evidence.substring(0, 30);
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
