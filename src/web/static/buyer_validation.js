/**
 * Buyer Validation Lab Frontend Logic
 * Manages candidate filtering, diagnostic drawer teardown, 1-click outreach draft copy,
 * and live SQLite outcome tracking.
 */

let candidates = [];
let clusters = [];
let currentCandidate = null;
let currentView = 'cards';

// DOM Elements
const candGrid = document.getElementById('cand-grid');
const tableContainer = document.getElementById('table-container');
const tableBody = document.getElementById('table-body');
const searchInput = document.getElementById('search-input');
const signalSelect = document.getElementById('signal-select');
const disruptionSelect = document.getElementById('disruption-select');
const fitSelect = document.getElementById('fit-select');
const viewCardsBtn = document.getElementById('view-cards-btn');
const viewTableBtn = document.getElementById('view-table-btn');
const clustersContainer = document.getElementById('clusters-container');
const drawer = document.getElementById('drawer');
const drawerBody = document.getElementById('drawer-body');
const drawerClose = document.getElementById('drawer-close');
const modalOverlay = document.getElementById('modal-overlay');

// Initialization
document.addEventListener('DOMContentLoaded', () => {
  loadCandidates();
  loadClusters();
  setupEventListeners();
});

function setupEventListeners() {
  searchInput.addEventListener('input', render);
  signalSelect.addEventListener('change', render);
  disruptionSelect.addEventListener('change', render);
  fitSelect.addEventListener('change', render);

  viewCardsBtn.addEventListener('click', () => setView('cards'));
  viewTableBtn.addEventListener('click', () => setView('table'));

  drawerClose.addEventListener('click', closeDrawer);
  modalOverlay.addEventListener('click', closeDrawer);
}

function setView(view) {
  currentView = view;
  if (view === 'cards') {
    viewCardsBtn.classList.add('active');
    viewTableBtn.classList.remove('active');
    candGrid.style.display = 'grid';
    tableContainer.style.display = 'none';
  } else {
    viewCardsBtn.classList.remove('active');
    viewTableBtn.classList.add('active');
    candGrid.style.display = 'none';
    tableContainer.style.display = 'block';
  }
  render();
}

async function loadCandidates() {
  try {
    const res = await fetch('/api/buyer-validation/candidates');
    candidates = await res.json();
    render();
  } catch (err) {
    console.error('Failed to load candidates:', err);
  }
}

async function loadClusters() {
  try {
    const res = await fetch('/api/buyer-validation/clusters');
    clusters = await res.json();
    renderClusters();
  } catch (err) {
    console.error('Failed to load clusters:', err);
  }
}

function filterCandidates() {
  const query = searchInput.value.toLowerCase().trim();
  const signal = signalSelect.value;
  const disruption = disruptionSelect.value;
  const fit = fitSelect.value;

  return candidates.filter(c => {
    // Search
    if (query) {
      const match = c.title.toLowerCase().includes(query) ||
                    c.author.toLowerCase().includes(query) ||
                    c.sub.toLowerCase().includes(query) ||
                    c.process.toLowerCase().includes(query) ||
                    (c.body && c.body.toLowerCase().includes(query));
      if (!match) return false;
    }

    // Signal Type
    if (signal !== 'ALL' && c.signal_type !== signal) {
      return false;
    }

    // Disruption Risk
    if (disruption === 'LOW') {
      if (!c.disruption_risk.includes('LOW')) return false;
    } else if (disruption === 'HIGH') {
      if (c.disruption_risk.includes('LOW')) return false;
    }

    // Offer Fit
    if (fit === 'STRONG') {
      if (!c.offer_fit.includes('STRONG')) return false;
    } else if (fit === 'POOR') {
      if (c.offer_fit.includes('STRONG')) return false;
    }

    return true;
  });
}

function render() {
  const filtered = filterCandidates();

  if (currentView === 'cards') {
    renderCards(filtered);
  } else {
    renderTable(filtered);
  }
}

function renderCards(list) {
  if (!list.length) {
    candGrid.innerHTML = `
      <div style="grid-column: 1/-1; text-align: center; padding: 60px; color: var(--text-muted);">
        <p style="font-size: 1.1rem; margin-bottom: 8px;">No candidates match your filter criteria.</p>
        <button class="filter-btn" onclick="resetFilters()">Reset Filters</button>
      </div>
    `;
    return;
  }

  candGrid.innerHTML = list.map((c, idx) => {
    const signalBadge = getSignalBadge(c.signal_type);
    const disruptionBadge = getDisruptionBadge(c.disruption_risk);
    const fitBadge = getFitBadge(c.offer_fit);
    const statusPill = getStatusPill(c.outcome_status);

    return `
      <div class="cand-card" onclick="openDrawer('${c.id}')">
        <div class="cand-header">
          <div>
            <div style="display: flex; gap: 8px; align-items: center; margin-bottom: 6px;">
              <span class="cand-rank">#${idx + 1}</span>
              ${signalBadge}
              ${statusPill}
            </div>
            <h3 class="cand-title">${escapeHtml(c.title)}</h3>
          </div>
        </div>

        <div class="cand-meta">
          <span>r/${c.sub}</span>
          <span>•</span>
          <span>u/${c.author}</span>
          <span>•</span>
          <a href="https://reddit.com${c.permalink}" target="_blank" onclick="event.stopPropagation()">View Post ↗</a>
        </div>

        <div class="cand-process">
          <div style="font-size: 0.72rem; font-weight: 700; color: var(--text-subtle); text-transform: uppercase; margin-bottom: 4px;">
            Current Process & Bottleneck:
          </div>
          ${escapeHtml(c.process)}
        </div>

        <div style="display: flex; gap: 8px; flex-wrap: wrap;">
          ${disruptionBadge}
          ${fitBadge}
        </div>

        <div class="cand-wtp-row">
          <span style="color: var(--text-muted);">Reported spend / price hypothesis:</span>
          <span class="cand-wtp-val">${escapeHtml(c.wtp)}</span>
        </div>

        <div style="margin-top: 4px;">
          <button class="nav-tab-btn" style="width: 100%; justify-content: center; background: rgba(99, 102, 241, 0.1); border-color: rgba(99, 102, 241, 0.3); color: #818cf8;">
            Inspect Diagnostic & Outreach Draft →
          </button>
        </div>
      </div>
    `;
  }).join('');
}

function renderTable(list) {
  if (!list.length) {
    tableBody.innerHTML = `
      <tr>
        <td colspan="8" style="text-align: center; padding: 40px; color: var(--text-muted);">
          No candidates match the specified filters.
        </td>
      </tr>
    `;
    return;
  }

  tableBody.innerHTML = list.map((c, idx) => {
    return `
      <tr onclick="openDrawer('${c.id}')" style="cursor: pointer;">
        <td><strong>#${idx + 1}</strong></td>
        <td>
          <a href="https://reddit.com${c.permalink}" target="_blank" onclick="event.stopPropagation()" style="color: var(--accent-cyan); text-decoration: none;">
            ${c.id} ↗
          </a>
        </td>
        <td>${getSignalBadge(c.signal_type)}</td>
        <td style="max-width: 320px; font-weight: 500;">
          <div style="font-weight: 600; color: var(--text-main); margin-bottom: 4px;">${escapeHtml(c.title)}</div>
          <div style="font-size: 0.78rem; color: var(--text-muted);">${escapeHtml(c.process)}</div>
        </td>
        <td><strong style="color: #34d399; font-family: monospace;">${escapeHtml(c.wtp)}</strong></td>
        <td>${getDisruptionBadge(c.disruption_risk)}</td>
        <td>${getFitBadge(c.offer_fit)}</td>
        <td>
          <button class="nav-tab-btn" style="padding: 4px 8px; font-size: 0.75rem;">
            Inspect
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function renderClusters() {
  if (!clusters.length) return;

  clustersContainer.innerHTML = clusters.map(cl => {
    return `
      <div class="reality-box" style="display: flex; flex-direction: column; justify-content: space-between;">
        <div>
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;">
            <span style="font-size: 0.75rem; font-weight: 700; color: var(--accent-cyan); text-transform: uppercase;">
              ${cl.cluster_id.replace('CLUSTER_', 'PROBLEM_')}
            </span>
            <span style="font-size: 0.8rem; font-weight: 700; background: rgba(99, 102, 241, 0.2); padding: 2px 8px; border-radius: 999px; color: #818cf8;">
              ${cl.post_count} cases
            </span>
          </div>
          <h4 style="font-size: 0.95rem; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">
            ${cl.title}
          </h4>
          <p style="font-size: 0.82rem; color: var(--text-muted); line-height: 1.4; margin-bottom: 12px;">
            ${cl.description}
          </p>
        </div>
        <div style="border-top: 1px solid var(--border-subtle); padding-top: 10px; font-size: 0.78rem; color: var(--text-subtle);">
          <strong>Typical Buyers:</strong> ${cl.typical_buyer}
        </div>
      </div>
    `;
  }).join('');
}

function openDrawer(id) {
  const c = candidates.find(item => item.id === id);
  if (!c) return;
  currentCandidate = c;

  drawerBody.innerHTML = `
    <!-- Top Metadata -->
    <div style="margin-bottom: 20px;">
      <div style="display: flex; gap: 8px; margin-bottom: 8px; align-items: center;">
        ${getSignalBadge(c.signal_type)}
        ${getDisruptionBadge(c.disruption_risk)}
        ${getStatusPill(c.outcome_status)}
      </div>
      <h2 style="font-size: 1.25rem; font-weight: 800; color: var(--text-main); line-height: 1.3; margin-bottom: 8px;">
        ${escapeHtml(c.title)}
      </h2>
      <div style="font-size: 0.85rem; color: var(--text-subtle); display: flex; gap: 12px;">
        <span>Author: <strong>u/${c.author}</strong></span>
        <span>Subreddit: <strong>r/${c.sub}</strong></span>
        <a href="https://reddit.com${c.permalink}" target="_blank" style="color: var(--accent-cyan); text-decoration: none;">View Original on Reddit ↗</a>
      </div>
    </div>

    <!-- Current Process & WTP Summary -->
    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 20px;">
      <div style="background: rgba(7, 10, 18, 0.6); padding: 12px; border-radius: var(--radius-md); border: 1px solid var(--border-subtle);">
        <div style="font-size: 0.72rem; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Observed Current Process</div>
        <div style="font-size: 0.85rem; color: var(--text-main); margin-top: 4px;">${escapeHtml(c.process)}</div>
      </div>
      <div style="background: rgba(7, 10, 18, 0.6); padding: 12px; border-radius: var(--radius-md); border: 1px solid var(--border-subtle);">
        <div style="font-size: 0.72rem; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Explicit Budget / Spend</div>
        <div style="font-size: 0.88rem; font-weight: 700; color: #34d399; font-family: monospace; margin-top: 4px;">${escapeHtml(c.wtp)}</div>
      </div>
    </div>

    <!-- Diagnostic Teardown -->
    <div style="margin-bottom: 24px;">
      <h3 style="font-size: 0.95rem; font-weight: 800; color: var(--text-main); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
        <span>🛠️</span> Engineering Diagnostic Teardown
      </h3>
      <div style="background: var(--bg-surface); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 16px; display: flex; flex-direction: column; gap: 10px; font-size: 0.85rem;">
        <div>
          <strong style="color: #fb7185;">Root Failure:</strong>
          <span style="color: var(--text-muted);">${c.diagnostic ? escapeHtml(c.diagnostic.root_failure) : 'Lead response latency.'}</span>
        </div>
        <div>
          <strong style="color: #38bdf8;">Technical Solution:</strong>
          <span style="color: var(--text-muted);">${c.diagnostic ? escapeHtml(c.diagnostic.technical_solution) : 'Deterministic webhook intake with instant SMS routing.'}</span>
        </div>
        <div>
          <strong style="color: #34d399;">Disruption Protection:</strong>
          <span style="color: var(--text-muted);">${c.diagnostic ? escapeHtml(c.diagnostic.disruption_protection) : 'Asynchronous queue prevents daytime emergencies.'}</span>
        </div>
      </div>
    </div>

    <!-- Tailored Outreach Draft -->
    <div style="margin-bottom: 24px;">
      <h3 style="font-size: 0.95rem; font-weight: 800; color: var(--text-main); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
        <span>✉️</span> Tailored Validation Outreach Draft ($1,200 + $350/mo Pilot)
      </h3>
      <div class="outreach-box">
        <button class="copy-btn" onclick="copyOutreachDraft()">📋 Copy Draft</button>
        <span id="outreach-text">${escapeHtml(c.outreach_draft || '')}</span>
      </div>
    </div>

    <!-- Live Outcome Tracker Form -->
    <div style="margin-bottom: 24px;">
      <h3 style="font-size: 0.95rem; font-weight: 800; color: var(--text-main); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
        <span>📝</span> Record Buyer Validation Feedback (Saves to Database)
      </h3>
      <div class="outcome-form">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div>
            <label style="font-size: 0.75rem; font-weight: 700; color: var(--text-subtle); display: block; margin-bottom: 4px;">Outreach Status</label>
            <select id="form-status" class="select-custom" style="width: 100%;">
              <option value="DISCOVERED" ${c.outcome_status === 'DISCOVERED' ? 'selected' : ''}>DISCOVERED (Not Contacted)</option>
              <option value="CONTACTED" ${c.outcome_status === 'CONTACTED' ? 'selected' : ''}>CONTACTED (Message Sent)</option>
              <option value="REPLIED" ${c.outcome_status === 'REPLIED' ? 'selected' : ''}>REPLIED (Interest or Objection)</option>
              <option value="OFFER_RECEIVED" ${c.outcome_status === 'OFFER_RECEIVED' ? 'selected' : ''}>OFFER RECEIVED (Terms Proposed)</option>
              <option value="NOT_RELEVANT" ${c.outcome_status === 'NOT_RELEVANT' ? 'selected' : ''}>NOT RELEVANT (Wrong Buyer or Scope)</option>
              <option value="PAID" ${c.outcome_status === 'PAID' ? 'selected' : ''}>PAID (Money Received)</option>
              <option value="REJECTED" ${c.outcome_status === 'REJECTED' ? 'selected' : ''}>REJECTED / NO INTEREST</option>
            </select>
          </div>
          <div>
            <label style="font-size: 0.75rem; font-weight: 700; color: var(--text-subtle); display: block; margin-bottom: 4px;">Quoted / Offered / Paid Amount ($ USD; explain in notes)</label>
            <input type="number" id="form-amount" class="search-input" style="padding: 8px 12px;" placeholder="e.g. 1200" value="${c.outcome_amount || ''}" />
          </div>
        </div>

        <div>
          <label style="font-size: 0.75rem; font-weight: 700; color: var(--text-subtle); display: block; margin-bottom: 4px;">Notes & Feedback (Exact client words / objections)</label>
          <textarea id="form-notes" class="search-input" style="width: 100%; min-height: 80px; font-family: inherit; font-size: 0.85rem;" placeholder="Record client feedback, pricing willingness, integration requirements...">${escapeHtml(c.outcome_notes || '')}</textarea>
        </div>

        <button id="btn-save-outcome" class="nav-tab-btn active" style="align-self: flex-start; justify-content: center; padding: 10px 20px;" onclick="saveValidationOutcome('${c.id}')">
          💾 Save Outcome to SQLite
        </button>
        <div id="save-feedback" style="font-size: 0.8rem; font-weight: 600; display: none;"></div>
      </div>
    </div>

    <!-- Original Post Body -->
    <div>
      <h3 style="font-size: 0.95rem; font-weight: 800; color: var(--text-main); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 10px;">
        Original Reddit Post Body
      </h3>
      <div style="background: rgba(7, 10, 18, 0.4); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); padding: 14px; font-size: 0.85rem; line-height: 1.6; color: var(--text-muted); max-height: 350px; overflow-y: auto;">
        ${escapeHtml(c.body || 'No post body content.')}
      </div>
    </div>
  `;

  drawer.classList.add('open');
  modalOverlay.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function closeDrawer() {
  drawer.classList.remove('open');
  modalOverlay.classList.remove('open');
  document.body.style.overflow = '';
}

function copyOutreachDraft() {
  const text = document.getElementById('outreach-text').innerText;
  navigator.clipboard.writeText(text).then(() => {
    const btn = document.querySelector('.copy-btn');
    btn.innerText = '✓ Copied!';
    setTimeout(() => { btn.innerText = '📋 Copy Draft'; }, 2000);
  });
}

async function saveValidationOutcome(id) {
  const status = document.getElementById('form-status').value;
  const amount = document.getElementById('form-amount').value;
  const notes = document.getElementById('form-notes').value;
  const feedback = document.getElementById('save-feedback');
  const btn = document.getElementById('btn-save-outcome');

  btn.disabled = true;
  btn.innerText = 'Saving...';

  try {
    const res = await fetch('/api/buyer-validation/outcome', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        candidate_id: id,
        status: status,
        amount: amount,
        notes: notes
      })
    });
    const data = await res.json();
    if (data.status === 'SUCCESS') {
      feedback.style.display = 'block';
      feedback.style.color = '#34d399';
      feedback.innerText = '✓ Outcome successfully saved to SQLite!';
      
      // Update local candidate state
      if (currentCandidate) {
        currentCandidate.outcome_status = status;
        currentCandidate.outcome_amount = amount;
        currentCandidate.outcome_notes = notes;
      }
      render();
    } else {
      throw new Error(data.error || 'Failed to save');
    }
  } catch (err) {
    feedback.style.display = 'block';
    feedback.style.color = '#fb7185';
    feedback.innerText = `Error saving: ${err.message}`;
  } finally {
    btn.disabled = false;
    btn.innerText = '💾 Save Outcome to SQLite';
  }
}

function resetFilters() {
  searchInput.value = '';
  signalSelect.value = 'ALL';
  disruptionSelect.value = 'ALL';
  fitSelect.value = 'ALL';
  render();
}

// Helpers
function getSignalBadge(type) {
  if (type === 'DIRECT_BUYER_HIRING') {
    return `<span class="validation-header-badge badge-buyer">💼 Direct Buyer Hiring</span>`;
  } else if (type === 'BUSINESS_OWNER_PAIN') {
    return `<span class="validation-header-badge badge-pain">🔥 Business Owner Pain</span>`;
  } else if (type === 'BUILDER_TECHNICAL_AUDIT') {
    return `<span class="validation-header-badge badge-audit">🛠️ Builder Case Study</span>`;
  }
  return `<span class="validation-header-badge">Community Meta</span>`;
}

function getDisruptionBadge(risk) {
  if (risk.includes('LOW')) {
    return `<span class="validation-header-badge badge-disruption-low">🛡️ Day-Job Safe</span>`;
  }
  return `<span class="validation-header-badge badge-disruption-high">⚠️ High Disruption Risk</span>`;
}

function getFitBadge(fit) {
  if (fit.includes('STRONG')) {
    return `<span class="validation-header-badge badge-fit-strong">★ Strong Pilot Fit</span>`;
  } else if (fit.includes('POOR')) {
    return `<span class="validation-header-badge badge-fit-poor">Poor Fit / SaaS</span>`;
  }
  return `<span class="validation-header-badge">Medium Fit</span>`;
}

function getStatusPill(status) {
  const map = {
    'DISCOVERED': { text: 'Discovered', color: '#94a3b8', bg: 'rgba(148, 163, 184, 0.1)' },
    'CONTACTED': { text: 'Contacted', color: '#38bdf8', bg: 'rgba(56, 189, 248, 0.15)' },
    'REPLIED': { text: 'Replied', color: '#34d399', bg: 'rgba(16, 185, 129, 0.2)' },
    'OFFER_RECEIVED': { text: 'Offer Received', color: '#fbbf24', bg: 'rgba(251, 191, 36, 0.2)' },
    'NOT_RELEVANT': { text: 'Not Relevant', color: '#fb7185', bg: 'rgba(244, 63, 94, 0.15)' },
    'PAID': { text: 'Paid', color: '#34d399', bg: 'rgba(16, 185, 129, 0.2)' },
    'REJECTED': { text: 'Declined', color: '#64748b', bg: 'rgba(100, 116, 139, 0.1)' }
  };
  const s = map[status] || map['DISCOVERED'];
  return `<span style="font-size: 0.72rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: ${s.bg}; color: ${s.color}; border: 1px solid ${s.color}40;">${s.text}</span>`;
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
