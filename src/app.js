/* ===== KR Backtest Frontend ===== */
(() => {
  'use strict';

  const API_BASE = '';

  // ===== API Layer =====
  const API = {
    getScanRuns: () => apiFetch('/api/scan-runs'),
    getScanStatus: () => apiFetch('/api/scan/status'),
    getSignalEvents: (params) => apiFetch('/api/signal-events?' + new URLSearchParams(params)),
    getSignalStats: (period) => apiFetch('/api/analysis/signal-stats?period=' + (period || 'all')),
    getSignalScorecard: (signal, period) => apiFetch(`/api/analysis/signal-scorecard?signal=${encodeURIComponent(signal)}&period=${period || 'all'}`),
    getPricePath: (signal, period) => apiFetch(`/api/analysis/price-path?signal=${encodeURIComponent(signal)}&period=${period || 'all'}`),
    getSimilarNow: (signals, date) => apiFetch('/api/analysis/similar-now?signals=' + encodeURIComponent(signals) + '&date=' + date),
    getSignalReturns: (signal, period) => apiFetch(`/api/signal-returns?signal=${encodeURIComponent(signal)}&period=${period}`),
    getStockHistory: (symbol) => apiFetch(`/api/stock-history?symbol=${encodeURIComponent(symbol)}`),
  };

  async function apiFetch(path, opts = {}) {
    try {
      const res = await fetch(API_BASE + path, opts);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(err.error || err.message || `HTTP ${res.status}`);
      }
      return res.json();
    } catch (e) {
      if (e.name === 'TypeError' && e.message.includes('fetch')) {
        throw new Error('서버에 연결할 수 없습니다');
      }
      throw e;
    }
  }

  // ===== Toast =====
  function showToast(msg, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = msg;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
  }

  // ===== Theme =====
  const themeBtn = document.getElementById('theme-toggle');
  function applyTheme(theme) {
    document.body.className = theme;
    themeBtn.textContent = theme === 'dark' ? '🌙' : '☀️';
    localStorage.setItem('kr_backtest_theme', theme);
  }

  themeBtn.addEventListener('click', () => {
    applyTheme(document.body.classList.contains('dark') ? 'light' : 'dark');
  });

  // Init theme
  const savedTheme = localStorage.getItem('kr_backtest_theme') || 'dark';
  applyTheme(savedTheme);

  // ===== Tab Navigation =====
  const tabNav = document.getElementById('tab-nav');
  const tabButtons = tabNav.querySelectorAll('button');

  tabNav.addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    activateTab(btn.dataset.tab);
  });

  function activateTab(tab) {
    tabButtons.forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    document.querySelectorAll('.tab-content').forEach(el => {
      el.classList.toggle('active', el.id === `tab-${tab}`);
    });
    if (tab === 'scan')     loadScanStatus();
    if (tab === 'analysis') loadSignalStats();
    if (tab === 'events')   loadEvents();
    if (tab === 'patterns') initPatternDate();
    // guide tab is static, no load needed
  }

  // ===== Tab 1: Scan Status =====
  async function loadScanStatus() {
    try {
      const [status, runs] = await Promise.all([
        API.getScanStatus().catch(() => null),
        API.getScanRuns().catch(() => [])
      ]);

      if (status) {
        const lastScan = status.last_scan;
        document.getElementById('last-scan-time').textContent =
          lastScan ? (lastScan.scan_date || '-') + ' (' + (lastScan.total_scanned || 0) + '종목)' : '-';
        document.getElementById('tracked-symbols-count').textContent = formatNumber(status.tracked_symbols || 0);
        document.getElementById('total-events-count').textContent = formatNumber(status.total_events || 0);
        document.getElementById('total-history-count').textContent = formatNumber(status.total_history_rows || 0);

        const dot = document.getElementById('header-scan-dot');
        const text = document.getElementById('header-scan-text');
        if (lastScan) {
          dot.className = 'dot';
          text.textContent = '최근: ' + (lastScan.scan_date || '-');
        } else {
          dot.className = 'dot idle';
          text.textContent = '데이터 없음';
        }
      }

      renderScanHistory(Array.isArray(runs) ? runs : []);
    } catch (e) {
      showToast('스캔 현황 로딩 실패: ' + e.message, 'error');
    }
  }

  function renderScanHistory(runs) {
    const tbody = document.getElementById('scan-history-body');
    if (!runs.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="empty-state"><p>KR Stock Scanner에서 스캔을 실행하면 이력이 쌓입니다</p></td></tr>';
      return;
    }
    tbody.innerHTML = runs.map(r => `<tr>
      <td>${r.scan_date || '-'}</td>
      <td>${formatNumber(r.total_scanned || 0)}</td>
      <td>${formatNumber(r.signals_found || 0)}</td>
      <td>${r.duration_seconds ? r.duration_seconds.toFixed(1) + 's' : '-'}</td>
      <td><span class="status-badge ${r.status === 'completed' ? 'status-success' : 'status-fail'}">${r.status || '-'}</span></td>
    </tr>`).join('');
  }

  // ===== Tab 3: Signal Analysis =====
  let currentSignalStats = [];
  let returnChart = null;

  const analysisPeriod = document.getElementById('analysis-period');
  analysisPeriod.addEventListener('change', () => loadSignalStats());

  async function loadSignalStats() {
    const period = analysisPeriod.value;
    try {
      const data = await API.getSignalStats(period);
      currentSignalStats = Array.isArray(data) ? data : (data.data || []);
      renderSignalStatsTable(currentSignalStats);
      renderComboCheckboxes(currentSignalStats);
    } catch (e) {
      showToast('신호 분석 로딩 실패: ' + e.message, 'error');
    }
  }

  function renderSignalStatsTable(stats) {
    const tbody = document.getElementById('signal-stats-body');
    if (!stats.length) {
      tbody.innerHTML = '<tr><td colspan="12" class="empty-state"><p>분석할 데이터가 없습니다. 먼저 스캔을 실행하세요.</p></td></tr>';
      return;
    }
    tbody.innerHTML = stats.map(s => {
      const name = s.signal_name || s.name || '';
      const evalCount = s.evaluated_count || 0;
      const isLowData = evalCount < 10;
      return `<tr class="clickable signal-row ${isLowData ? 'low-data' : ''}" data-signal="${esc(name)}" title="${isLowData ? '데이터 부족 (10건 미만)' : '클릭하면 상세 스코어카드가 표시됩니다'}">
        <td><span class="badge ${getBadgeClass(name)}">${esc(name)}</span></td>
        <td>${formatNumber(s.event_count || 0)}${isLowData ? ' <span class="low-data-mark" title="데이터 부족">⚠</span>' : ''}</td>
        <td class="${returnClass(s.avg_return_3d)}">${formatPercent(s.avg_return_3d)}</td>
        <td>${s.win_rate_3d  != null ? s.win_rate_3d  + '%' : '-'}</td>
        <td class="${returnClass(s.avg_return_5d)}">${formatPercent(s.avg_return_5d)}</td>
        <td>${s.win_rate_5d  != null ? s.win_rate_5d  + '%' : '-'}</td>
        <td class="${returnClass(s.avg_return_10d)}">${formatPercent(s.avg_return_10d)}</td>
        <td>${s.win_rate_10d != null ? s.win_rate_10d + '%' : '-'}</td>
        <td class="${returnClass(s.avg_return_20d)}">${formatPercent(s.avg_return_20d)}</td>
        <td>${s.win_rate_20d != null ? s.win_rate_20d + '%' : '-'}</td>
        <td class="${returnClass(s.avg_return_60d)}">${formatPercent(s.avg_return_60d)}</td>
        <td>${s.win_rate_60d != null ? s.win_rate_60d + '%' : '-'}</td>
      </tr>`;
    }).join('');

    // Click handler: show scorecard
    tbody.querySelectorAll('.signal-row').forEach(row => {
      row.addEventListener('click', () => {
        tbody.querySelectorAll('.signal-row').forEach(r => r.classList.remove('selected'));
        row.classList.add('selected');
        loadScorecard(row.dataset.signal);
      });
    });
  }

  async function loadScorecard(signalName) {
    const period = analysisPeriod.value;
    const panel = document.getElementById('scorecard-panel');
    const body  = document.getElementById('scorecard-body');
    const title = document.getElementById('scorecard-signal-name');

    title.innerHTML = `<span class="badge ${getBadgeClass(signalName)}">${esc(signalName)}</span> 신호 상세 분석`;
    body.innerHTML = '<div class="loading-spinner"></div>';
    panel.style.display = 'block';

    try {
      const [scorecard, pricePath] = await Promise.all([
        API.getSignalScorecard(signalName, period),
        API.getPricePath(signalName, period),
      ]);
      renderScorecard(scorecard);
      renderDistributionFromBuckets(scorecard.distribution_20d, signalName);
      renderPricePath(pricePath);
    } catch (e) {
      body.innerHTML = `<p class="error-msg">로딩 실패: ${esc(e.message)}</p>`;
    }
  }

  function renderScorecard(d) {
    const body = document.getElementById('scorecard-body');
    const evalCount = d.evaluated_count || 0;
    const totalCount = d.total_count || 0;
    const dataWarning = evalCount < 30
      ? `<div class="scorecard-warning">⚠️ 수익률 계산 완료 ${evalCount}건 — 30건 이상 쌓여야 통계적으로 신뢰할 수 있습니다.</div>`
      : '';

    function statBox(label, ret, winRate, maxGain, maxLoss) {
      const rr = (ret != null && maxLoss != null && maxLoss < 0)
        ? Math.abs(ret / maxLoss).toFixed(2) : null;
      return `<div class="sc-stat-box">
        <div class="sc-period">${label}</div>
        <div class="sc-metrics">
          <div class="sc-metric">
            <div class="sc-metric-label">평균수익</div>
            <div class="sc-metric-value ${returnClass(ret)}">${formatPercent(ret)}</div>
          </div>
          <div class="sc-metric">
            <div class="sc-metric-label">승률</div>
            <div class="sc-metric-value ${winRate >= 60 ? 'positive' : winRate >= 50 ? '' : 'negative'}">${winRate != null ? winRate + '%' : '-'}</div>
          </div>
          <div class="sc-metric">
            <div class="sc-metric-label">평균최대이익</div>
            <div class="sc-metric-value positive">${formatPercent(maxGain)}</div>
          </div>
          <div class="sc-metric">
            <div class="sc-metric-label">평균최대손실(MDD)</div>
            <div class="sc-metric-value negative">${formatPercent(maxLoss)}</div>
          </div>
          ${rr ? `<div class="sc-metric">
            <div class="sc-metric-label">손익비</div>
            <div class="sc-metric-value ${rr >= 2 ? 'positive' : rr >= 1 ? '' : 'negative'}">${rr}:1</div>
          </div>` : ''}
        </div>
      </div>`;
    }

    const s3  = d.stats_3d  || {};
    const s5  = d.stats_5d  || {};
    const s10 = d.stats_10d || {};
    const s20 = d.stats_20d || {};
    const s60 = d.stats_60d || {};

    // Recent events table
    const recent = (d.recent_events || []).slice(0, 5);
    const recentHtml = recent.length ? `
      <div class="sc-recent">
        <div class="sc-section-title">최근 발생 이력</div>
        <table class="sc-table">
          <thead><tr><th>날짜</th><th>종목</th><th>종가</th><th>20일후</th></tr></thead>
          <tbody>${recent.map(e => `<tr>
            <td>${e.scan_date || '-'}</td>
            <td>${esc(e.name || e.symbol || '-')}</td>
            <td>${formatNumber(e.price_close || 0)}</td>
            <td class="${returnClass(e.return_20d)}">${formatPercent(e.return_20d)}</td>
          </tr>`).join('')}</tbody>
        </table>
      </div>` : '';

    body.innerHTML = `
      ${dataWarning}
      <div class="sc-summary">총 ${totalCount}회 발생 / 수익률 계산 완료: ${evalCount}건</div>
      <div class="sc-stat-row">
        ${statBox('3일',  s3.avg_return,  s3.win_rate,  s3.avg_max_gain,  s3.avg_max_loss)}
        ${statBox('5일',  s5.avg_return,  s5.win_rate,  s5.avg_max_gain,  s5.avg_max_loss)}
        ${statBox('10일', s10.avg_return, s10.win_rate, s10.avg_max_gain, s10.avg_max_loss)}
        ${statBox('20일', s20.avg_return, s20.win_rate, s20.avg_max_gain, s20.avg_max_loss)}
        ${statBox('60일', s60.avg_return, s60.win_rate, s60.avg_max_gain, s60.avg_max_loss)}
      </div>
      ${recentHtml}
    `;
  }

  function renderDistributionFromBuckets(buckets, label) {
    if (!buckets || !buckets.length) return;
    document.getElementById('chart-placeholder').style.display = 'none';
    document.getElementById('return-chart-container').style.display = 'block';
    if (returnChart) returnChart.destroy();

    const isDark = document.body.classList.contains('dark');
    const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    const textColor = isDark ? '#94a3b8' : '#64748b';

    const ctx = document.getElementById('return-chart').getContext('2d');
    returnChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: buckets.map(b => b.label),
        datasets: [{
          label: `${label} 20일 수익률 분포`,
          data: buckets.map(b => b.count),
          backgroundColor: buckets.map(b =>
            b.label.startsWith('-') || b.label.startsWith('<')
              ? 'rgba(239,68,68,0.6)' : 'rgba(16,185,129,0.6)'
          ),
          borderRadius: 3,
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: i => `${i.raw}건` } } },
        scales: {
          x: { ticks: { color: textColor }, grid: { color: gridColor } },
          y: { ticks: { color: textColor }, grid: { color: gridColor } }
        }
      }
    });
  }

  let pricePathChart = null;
  let modalPriceChart = null;

  function renderPricePath(data) {
    const section = document.getElementById('price-path-section');
    const meta    = document.getElementById('price-path-meta');

    if (!data || !data.path_count || data.path_count < 2) {
      section.style.display = 'none';
      return;
    }

    section.style.display = 'block';
    meta.textContent = `${data.path_count}개 발생 사례의 평균 가격 흐름 (0% = 신호 발생일)`;

    const points  = data.data || [];
    const labels  = points.map(p => (p.day >= 0 ? '+' : '') + p.day + '일');
    const avgLine = points.map(p => p.avg);
    const q25     = points.map(p => p.q25);
    const q75     = points.map(p => p.q75);
    const zeroIdx = points.findIndex(p => p.day === 0);

    if (pricePathChart) pricePathChart.destroy();

    const isDark   = document.body.classList.contains('dark');
    const gridClr  = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    const textClr  = isDark ? '#94a3b8' : '#64748b';
    const ctx = document.getElementById('price-path-chart').getContext('2d');

    pricePathChart = new Chart(ctx, {
      data: {
        labels,
        datasets: [
          {
            type: 'line',
            label: '75% 구간 상단',
            data: q75,
            borderColor: 'transparent',
            backgroundColor: 'rgba(59,130,246,0.12)',
            fill: '+1',
            pointRadius: 0,
            tension: 0.3,
          },
          {
            type: 'line',
            label: '25% 구간 하단',
            data: q25,
            borderColor: 'transparent',
            backgroundColor: 'rgba(59,130,246,0.12)',
            fill: false,
            pointRadius: 0,
            tension: 0.3,
          },
          {
            type: 'line',
            label: '평균 수익률',
            data: avgLine,
            borderColor: 'rgba(59,130,246,0.9)',
            backgroundColor: 'transparent',
            borderWidth: 2,
            pointRadius: (ctx) => ctx.dataIndex === zeroIdx ? 5 : 3,
            pointBackgroundColor: avgLine.map((v, i) =>
              i === zeroIdx ? '#f59e0b' : (v >= 0 ? '#10b981' : '#ef4444')
            ),
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (item) => {
                if (item.datasetIndex !== 2) return null;
                const v = item.raw;
                return v != null ? (v >= 0 ? '+' : '') + v.toFixed(2) + '%' : '-';
              },
              afterBody: (items) => {
                const pt = points[items[0]?.dataIndex];
                if (!pt) return [];
                const lines = [`샘플 수: ${pt.count}건`];
                if (pt.q25 != null) lines.push(`하위 25%: ${pt.q25 >= 0 ? '+' : ''}${pt.q25.toFixed(2)}%`);
                if (pt.q75 != null) lines.push(`상위 75%: ${pt.q75 >= 0 ? '+' : ''}${pt.q75.toFixed(2)}%`);
                return lines;
              }
            }
          },
          annotation: undefined,
        },
        scales: {
          x: { ticks: { color: textClr, font: { size: 11 } }, grid: { color: gridClr } },
          y: {
            ticks: {
              color: textClr,
              callback: (v) => (v >= 0 ? '+' : '') + v.toFixed(1) + '%'
            },
            grid: { color: gridClr },
          }
        }
      }
    });

    // 0% 기준선 플러그인으로 수동 표시
    Chart.register({
      id: 'zeroLine',
      afterDraw(chart) {
        const yScale = chart.scales.y;
        if (!yScale) return;
        const y = yScale.getPixelForValue(0);
        const ctx2 = chart.ctx;
        ctx2.save();
        ctx2.beginPath();
        ctx2.moveTo(chart.chartArea.left, y);
        ctx2.lineTo(chart.chartArea.right, y);
        ctx2.strokeStyle = isDark ? 'rgba(255,255,255,0.3)' : 'rgba(0,0,0,0.2)';
        ctx2.lineWidth = 1;
        ctx2.setLineDash([4, 4]);
        ctx2.stroke();
        ctx2.restore();
      }
    });
  }

  function renderModalPriceChart(history, scanDate, title) {
    const section = document.getElementById('modal-chart-section');
    const titleEl = document.getElementById('modal-chart-title');

    if (!history || history.length < 3) {
      section.style.display = 'none';
      return;
    }

    // 신호 발생일 전후 ±25 거래일 데이터
    const entryIdx = history.findIndex(r => r.date >= scanDate);
    if (entryIdx < 0) { section.style.display = 'none'; return; }
    const entryClose = history[entryIdx]?.close;
    if (!entryClose) { section.style.display = 'none'; return; }

    const start = Math.max(0, entryIdx - 20);
    const end   = Math.min(history.length - 1, entryIdx + 60);
    const slice = history.slice(start, end + 1);
    const signalRelIdx = entryIdx - start;

    const labels = slice.map(r => r.date.slice(5));  // MM-DD
    const prices = slice.map(r => r.close);
    const returns = slice.map(r => r.close ? parseFloat(((r.close / entryClose - 1) * 100).toFixed(2)) : null);

    section.style.display = 'block';
    titleEl.textContent = title;

    if (modalPriceChart) modalPriceChart.destroy();

    const isDark  = document.body.classList.contains('dark');
    const gridClr = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    const textClr = isDark ? '#94a3b8' : '#64748b';
    const ctx = document.getElementById('modal-price-chart').getContext('2d');

    modalPriceChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: '종가',
          data: prices,
          borderColor: slice.map((_, i) =>
            i < signalRelIdx ? 'rgba(148,163,184,0.7)' : (prices[i] >= entryClose ? '#10b981' : '#ef4444')
          ),
          borderWidth: 1.5,
          pointRadius: (ctx) => ctx.dataIndex === signalRelIdx ? 6 : 0,
          pointBackgroundColor: '#f59e0b',
          segment: {
            borderColor: (ctx) =>
              ctx.p0DataIndex < signalRelIdx ? 'rgba(148,163,184,0.6)' :
              (prices[ctx.p1DataIndex] >= entryClose ? '#10b981' : '#ef4444'),
          },
          tension: 0.2,
          fill: false,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (item) => {
                const ret = returns[item.dataIndex];
                return `${formatNumber(item.raw)} (${ret >= 0 ? '+' : ''}${ret}%)`;
              }
            }
          }
        },
        scales: {
          x: { ticks: { color: textClr, maxTicksLimit: 10, font: { size: 10 } }, grid: { color: gridClr } },
          y: { ticks: { color: textClr, callback: (v) => formatNumber(v) }, grid: { color: gridClr } }
        }
      }
    });
  }

  // Scorecard close button
  document.getElementById('scorecard-close').addEventListener('click', () => {
    document.getElementById('scorecard-panel').style.display = 'none';
    document.getElementById('price-path-section').style.display = 'none';
    if (pricePathChart) { pricePathChart.destroy(); pricePathChart = null; }
    document.querySelectorAll('.signal-row.selected').forEach(r => r.classList.remove('selected'));
  });

  async function loadReturnDistribution(signalName) {
    const period = analysisPeriod.value;
    try {
      const data = await API.getSignalReturns(signalName, period);
      const returns = Array.isArray(data) ? data : (data.data || data.returns || []);
      renderReturnChart(returns, signalName);
    } catch (e) {
      showToast('수익률 분포 로딩 실패: ' + e.message, 'error');
    }
  }

  function renderReturnChart(returns, label) {
    document.getElementById('chart-placeholder').style.display = 'none';
    document.getElementById('return-chart-container').style.display = 'block';

    if (returnChart) returnChart.destroy();

    // Build histogram bins
    const vals = returns.map(r => typeof r === 'number' ? r : (r.return_5d || r.ret || 0));
    if (!vals.length) {
      document.getElementById('chart-placeholder').style.display = 'block';
      document.getElementById('return-chart-container').style.display = 'none';
      return;
    }

    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const binCount = 20;
    const binSize = (max - min) / binCount || 1;
    const bins = Array(binCount).fill(0);
    const labels = [];

    for (let i = 0; i < binCount; i++) {
      const lo = min + i * binSize;
      labels.push((lo * 100).toFixed(1) + '%');
    }
    vals.forEach(v => {
      let idx = Math.floor((v - min) / binSize);
      if (idx >= binCount) idx = binCount - 1;
      if (idx < 0) idx = 0;
      bins[idx]++;
    });

    const isDark = document.body.classList.contains('dark');
    const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)';
    const textColor = isDark ? '#94a3b8' : '#64748b';

    const ctx = document.getElementById('return-chart').getContext('2d');
    returnChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          label: `${label} 수익률 분포`,
          data: bins,
          backgroundColor: bins.map((_, i) => {
            const lo = min + i * binSize;
            return lo >= 0 ? 'rgba(16, 185, 129, 0.6)' : 'rgba(239, 68, 68, 0.6)';
          }),
          borderRadius: 3,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              title: (items) => items[0].label,
              label: (item) => `${item.raw}건`
            }
          }
        },
        scales: {
          x: { ticks: { color: textColor, maxRotation: 45 }, grid: { color: gridColor } },
          y: { ticks: { color: textColor }, grid: { color: gridColor } }
        }
      }
    });
  }

  // Combo Analysis
  function renderComboCheckboxes(stats) {
    const container = document.getElementById('combo-checkboxes');
    const signals = stats.map(s => s.signal_name || s.name).filter(Boolean);
    container.innerHTML = signals.map(s => `<label data-signal="${esc(s)}">
      <input type="checkbox" value="${esc(s)}"> ${esc(s)}
    </label>`).join('');

    container.querySelectorAll('label').forEach(lbl => {
      lbl.addEventListener('click', () => {
        setTimeout(() => {
          lbl.classList.toggle('checked', lbl.querySelector('input').checked);
        }, 0);
      });
    });
  }

  document.getElementById('btn-combo-analyze').addEventListener('click', async () => {
    const checked = [...document.querySelectorAll('#combo-checkboxes input:checked')].map(c => c.value);
    if (!checked.length) {
      showToast('분석할 신호를 선택하세요', 'error');
      return;
    }
    try {
      const data = await API.getSimilarNow(checked.join(','), analysisPeriod.value);
      const result = data.data || data;
      const el = document.getElementById('combo-result');
      el.style.display = 'block';
      el.innerHTML = `
        <div class="stat"><span class="stat-label">선택 신호:</span><span class="stat-value">${checked.join(', ')}</span></div>
        <div class="stat"><span class="stat-label">발생 횟수:</span><span class="stat-value">${formatNumber(result.count || 0)}회</span></div>
        <div class="stat"><span class="stat-label">5일 평균수익률:</span><span class="stat-value ${returnClass(result.avg_ret_5d)}">${formatPercent(result.avg_ret_5d)}</span></div>
        <div class="stat"><span class="stat-label">5일 승률:</span><span class="stat-value">${formatPercent(result.win_5d)}</span></div>
        <div class="stat"><span class="stat-label">20일 평균수익률:</span><span class="stat-value ${returnClass(result.avg_ret_20d)}">${formatPercent(result.avg_ret_20d)}</span></div>
        <div class="stat"><span class="stat-label">20일 승률:</span><span class="stat-value">${formatPercent(result.win_20d)}</span></div>
      `;
    } catch (e) {
      showToast('조합 분석 실패: ' + e.message, 'error');
    }
  });

  // ===== Tab 4: Events =====
  let eventsPage = 1;
  const eventsPerPage = 30;

  document.getElementById('btn-filter-apply').addEventListener('click', () => {
    eventsPage = 1;
    loadEvents();
  });

  async function loadEvents() {
    const params = {};
    const from = document.getElementById('filter-date-from').value;
    const to = document.getElementById('filter-date-to').value;
    const signal = document.getElementById('filter-signal').value;
    const stock = document.getElementById('filter-stock').value.trim();
    const market = document.getElementById('filter-market').value;

    if (from) params.date_from = from;
    if (to) params.date_to = to;
    if (signal) params.signal = signal;
    if (stock) params.stock = stock;
    if (market) params.market = market;
    params.page = eventsPage;
    params.limit = eventsPerPage;

    try {
      const data = await API.getSignalEvents(params);
      const events = Array.isArray(data) ? data : (data.data || []);
      const total = data.total || events.length;
      renderEventsTable(events);
      renderPagination(total);
      populateSignalFilter(events);
    } catch (e) {
      showToast('이벤트 목록 로딩 실패: ' + e.message, 'error');
    }
  }

  function renderEventsTable(events) {
    const tbody = document.getElementById('events-body');
    if (!events.length) {
      tbody.innerHTML = '<tr><td colspan="11" class="empty-state"><p>해당 조건의 이벤트가 없습니다</p></td></tr>';
      return;
    }
    tbody.innerHTML = events.map(ev => `<tr>
      <td>${formatDate(ev.scan_date)}</td>
      <td><button class="stock-link" data-symbol="${esc(ev.symbol)}" data-name="${esc(ev.name || '')}">${esc(ev.name || '-')}</button></td>
      <td>${esc(ev.market || '-')}</td>
      <td>${(ev.signals || []).map(s => `<span class="badge ${getBadgeClass(s)}">${esc(s)}</span>`).join(' ')}</td>
      <td>${formatNumber(ev.price_close || 0)}</td>
      <td>${ev.rsi14 != null ? ev.rsi14.toFixed(0) : '-'}</td>
      <td>${ev.trend_score != null ? ev.trend_score.toFixed(0) : '-'}</td>
      <td>${ev.momentum_score != null ? ev.momentum_score.toFixed(0) : '-'}</td>
      <td class="${returnClass(ev.return_5d)}">${formatPercent(ev.return_5d)}</td>
      <td class="${returnClass(ev.return_20d)}">${formatPercent(ev.return_20d)}</td>
      <td class="${returnClass(ev.return_60d)}">${formatPercent(ev.return_60d)}</td>
    </tr>`).join('');

    // Stock name click → show stock history
    tbody.querySelectorAll('.stock-link').forEach(btn => {
      btn.addEventListener('click', () => loadStockHistory(btn.dataset.symbol, btn.dataset.name));
    });
  }

  function renderPagination(total) {
    const container = document.getElementById('events-pagination');
    const totalPages = Math.ceil(total / eventsPerPage) || 1;
    if (totalPages <= 1) { container.innerHTML = ''; return; }

    let html = `<button ${eventsPage <= 1 ? 'disabled' : ''} data-page="${eventsPage - 1}">&laquo; 이전</button>`;
    html += `<span class="page-info">${eventsPage} / ${totalPages}</span>`;
    html += `<button ${eventsPage >= totalPages ? 'disabled' : ''} data-page="${eventsPage + 1}">다음 &raquo;</button>`;
    container.innerHTML = html;

    container.querySelectorAll('button').forEach(btn => {
      btn.addEventListener('click', () => {
        eventsPage = parseInt(btn.dataset.page);
        loadEvents();
      });
    });
  }

  function populateSignalFilter(events) {
    const select = document.getElementById('filter-signal');
    if (select.options.length > 1) return; // already populated
    const signals = new Set();
    events.forEach(ev => (ev.signals || []).forEach(s => signals.add(s)));
    signals.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s;
      opt.textContent = s;
      select.appendChild(opt);
    });
  }

  // ===== Tab 5: Pattern Match =====
  function initPatternDate() {
    const input = document.getElementById('pattern-date');
    if (!input.value) {
      input.value = new Date().toISOString().slice(0, 10);
    }
  }

  document.getElementById('btn-load-patterns').addEventListener('click', loadPatterns);

  async function loadPatterns() {
    const date = document.getElementById('pattern-date').value;
    if (!date) { showToast('날짜를 선택하세요', 'error'); return; }

    const grid = document.getElementById('pattern-grid');
    grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;"><div class="spinner"></div><p style="margin-top:12px;">로딩 중...</p></div>';

    try {
      const data = await API.getSignalEvents({ date_from: date, date_to: date, limit: 100 });
      const events = Array.isArray(data) ? data : (data.data || []);
      renderPatternCards(events);
    } catch (e) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;"><p>데이터를 불러올 수 없습니다</p></div>';
      showToast('패턴 로딩 실패: ' + e.message, 'error');
    }
  }

  function renderPatternCards(events) {
    const grid = document.getElementById('pattern-grid');
    if (!events.length) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;"><div class="icon">&#128270;</div><h3>해당 날짜에 신호가 없습니다</h3><p>다른 날짜를 선택해 보세요</p></div>';
      return;
    }

    grid.innerHTML = events.map(ev => `<div class="pattern-card">
      <div class="pattern-card-header">
        <button class="stock-link" data-symbol="${esc(ev.symbol)}" data-name="${esc(ev.name || '')}">${esc(ev.name || '-')}</button>
        <span class="stock-market-badge">${esc(ev.market || '-')}</span>
      </div>
      <div class="badges">${(ev.signals || []).map(s => `<span class="badge ${getBadgeClass(s)}">${esc(s)}</span>`).join('')}</div>
      <div class="metrics">
        <div><div class="metric-label">RSI</div><div class="metric-value">${ev.rsi14 != null ? ev.rsi14.toFixed(0) : '-'}</div></div>
        <div><div class="metric-label">추세점수</div><div class="metric-value">${ev.trend_score != null ? ev.trend_score.toFixed(0) : '-'}</div></div>
        <div><div class="metric-label">모멘텀</div><div class="metric-value">${ev.momentum_score != null ? ev.momentum_score.toFixed(0) : '-'}</div></div>
        <div><div class="metric-label">종가</div><div class="metric-value">${formatNumber(ev.price_close)}</div></div>
      </div>
      <div class="pattern-card-actions">
        <button class="btn btn-stock-history" data-symbol="${esc(ev.symbol)}" data-name="${esc(ev.name || '')}">이 종목 신호 이력</button>
        <button class="btn btn-similar" data-signals="${esc((ev.signals || []).join(','))}" data-date="${esc(ev.scan_date || '')}">유사패턴 보기</button>
      </div>
    </div>`).join('');

    // Stock history buttons
    grid.querySelectorAll('.btn-stock-history, .stock-link').forEach(btn => {
      btn.addEventListener('click', () => loadStockHistory(btn.dataset.symbol, btn.dataset.name));
    });
    // Similar pattern buttons
    grid.querySelectorAll('.btn-similar').forEach(btn => {
      btn.addEventListener('click', () => {
        showSimilarPatterns(btn.dataset.signals, btn.dataset.date);
      });
    });
  }

  async function loadStockHistory(symbol, name) {
    openModal(`${name || symbol} — 신호 이력`, '<div style="text-align:center;padding:20px;"><div class="spinner"></div><p style="margin-top:8px;">불러오는 중...</p></div>');
    try {
      const data = await API.getStockHistory(symbol);
      const events = data.events || [];
      const evalCount = data.evaluated_count || 0;
      const totalCount = data.total_events || 0;

      const summaryHtml = `
        <div class="stock-history-summary">
          <span>총 신호 발생: <b>${totalCount}회</b></span>
          <span>수익률 계산 완료: <b>${evalCount}건</b></span>
          ${data.avg_return_20d != null ? `<span>20일 평균수익: <b class="${returnClass(data.avg_return_20d)}">${formatPercent(data.avg_return_20d)}</b></span>` : ''}
          ${data.win_rate_20d  != null ? `<span>20일 승률: <b>${data.win_rate_20d}%</b></span>` : ''}
        </div>`;

      const tableHtml = events.length ? `
        <div class="table-wrap" style="max-height:320px;overflow-y:auto;">
          <table>
            <thead><tr><th>날짜</th><th>신호</th><th>종가</th><th>RSI</th><th>3일후</th><th>5일후</th><th>10일후</th><th>20일후</th><th>60일후</th><th>차트</th></tr></thead>
            <tbody>${events.map((e, i) => `<tr>
              <td>${e.scan_date || '-'}</td>
              <td>${(e.signals || []).map(s => `<span class="badge ${getBadgeClass(s)}">${esc(s)}</span>`).join(' ')}</td>
              <td>${formatNumber(e.price_close)}</td>
              <td>${e.rsi14 != null ? e.rsi14.toFixed(0) : '-'}</td>
              <td class="${returnClass(e.return_3d)}">${formatPercent(e.return_3d)}</td>
              <td class="${returnClass(e.return_5d)}">${formatPercent(e.return_5d)}</td>
              <td class="${returnClass(e.return_10d)}">${formatPercent(e.return_10d)}</td>
              <td class="${returnClass(e.return_20d)}">${formatPercent(e.return_20d)}</td>
              <td class="${returnClass(e.return_60d)}">${formatPercent(e.return_60d)}</td>
              <td><button class="btn-chart-mini" data-idx="${i}">📈</button></td>
            </tr>`).join('')}</tbody>
          </table>
        </div>` : '<p class="empty-state">신호 이력 없음</p>';

      document.getElementById('modal-body').innerHTML = summaryHtml + tableHtml;
      document.getElementById('modal-chart-section').style.display = 'none';

      // 차트 버튼 이벤트
      document.querySelectorAll('.btn-chart-mini').forEach(btn => {
        btn.addEventListener('click', async () => {
          const ev = events[parseInt(btn.dataset.idx)];
          if (!ev) return;
          try {
            const histData = await apiFetch(`/api/price-history?symbol=${encodeURIComponent(symbol)}`);
            const hist = Array.isArray(histData) ? histData : (histData.rows || []);
            renderModalPriceChart(hist, ev.scan_date, `${ev.name || symbol} — ${ev.scan_date} 신호 전후 가격`);
          } catch (e) {
            showToast('가격 차트 로딩 실패: ' + e.message, 'error');
          }
        });
      });
    } catch (e) {
      document.getElementById('modal-body').innerHTML = `<p style="color:var(--accent-red);">조회 실패: ${esc(e.message)}</p>`;
    }
  }

  async function showSimilarPatterns(signalsStr, date) {
    openModal('유사 패턴 분석', '<div style="text-align:center;padding:20px;"><div class="spinner"></div><p style="margin-top:8px;">분석 중...</p></div>');
    try {
      const data = await API.getSimilarNow(signalsStr, date);
      const result = data.data || data;
      document.getElementById('modal-body').innerHTML = `
        <div class="combo-result">
          <div class="stat"><span class="stat-label">신호 조합:</span><span class="stat-value">${signalsStr.split(',').map(s => `<span class="badge ${getBadgeClass(s)}">${esc(s)}</span>`).join(' ')}</span></div>
          <div class="stat"><span class="stat-label">과거 동일 패턴 발생:</span><span class="stat-value">${formatNumber(result.count || 0)}회</span></div>
          <hr style="border-color:var(--border); margin: 12px 0;">
          <div class="stat"><span class="stat-label">5일 평균수익률:</span><span class="stat-value ${returnClass(result.avg_ret_5d)}">${formatPercent(result.avg_ret_5d)}</span></div>
          <div class="stat"><span class="stat-label">5일 승률:</span><span class="stat-value">${formatPercent(result.win_5d)}</span></div>
          <div class="stat"><span class="stat-label">20일 평균수익률:</span><span class="stat-value ${returnClass(result.avg_ret_20d)}">${formatPercent(result.avg_ret_20d)}</span></div>
          <div class="stat"><span class="stat-label">20일 승률:</span><span class="stat-value">${formatPercent(result.win_20d)}</span></div>
          <div class="stat"><span class="stat-label">60일 평균수익률:</span><span class="stat-value ${returnClass(result.avg_ret_60d)}">${formatPercent(result.avg_ret_60d)}</span></div>
          <div class="stat"><span class="stat-label">60일 승률:</span><span class="stat-value">${formatPercent(result.win_60d)}</span></div>
        </div>
      `;
    } catch (e) {
      document.getElementById('modal-body').innerHTML = `<p style="color:var(--accent-red);">분석 실패: ${esc(e.message)}</p>`;
    }
  }

  // ===== Modal =====
  function openModal(title, bodyHtml) {
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = bodyHtml;
    document.getElementById('modal-overlay').classList.add('active');
  }

  function closeModal() {
    document.getElementById('modal-overlay').classList.remove('active');
    document.getElementById('modal-chart-section').style.display = 'none';
    if (modalPriceChart) { modalPriceChart.destroy(); modalPriceChart = null; }
  }

  document.getElementById('modal-close').addEventListener('click', closeModal);
  document.getElementById('modal-overlay').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeModal();
  });

  // ===== Utility Functions =====
  function esc(str) {
    if (str == null) return '';
    const div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
  }

  function formatNumber(n) {
    if (n == null) return '-';
    return Number(n).toLocaleString('ko-KR');
  }

  function formatPercent(v) {
    if (v == null || isNaN(v)) return '-';
    return (v * 100).toFixed(2) + '%';
  }

  function formatReturnCell(mean, std) {
    if (mean == null) return '-';
    const cls = returnClass(mean);
    const stdStr = std != null ? ' ±' + (std * 100).toFixed(2) + '%' : '';
    return `<span class="${cls}">${(mean * 100).toFixed(2)}%${stdStr}</span>`;
  }

  function formatWinRate(v) {
    if (v == null || isNaN(v)) return '-';
    return (v * 100).toFixed(1) + '%';
  }

  function returnClass(v) {
    if (v == null || isNaN(v)) return 'return-neutral';
    return v > 0 ? 'return-positive' : v < 0 ? 'return-negative' : 'return-neutral';
  }

  function formatDate(d) {
    if (!d) return '-';
    return new Date(d).toLocaleDateString('ko-KR');
  }

  function formatDateShort(d) {
    if (!d) return '-';
    const dt = new Date(d);
    return `${dt.getMonth() + 1}/${dt.getDate()} ${dt.getHours()}:${String(dt.getMinutes()).padStart(2, '0')}`;
  }

  function formatDateTime(d) {
    if (!d) return '-';
    const dt = new Date(d);
    return dt.toLocaleString('ko-KR', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  const BADGE_MAP = {
    '대금급등': 'badge-volume',
    'RSI': 'badge-rsi',
    'RSI조건': 'badge-rsi',
    '추세': 'badge-trend',
    '추세점수': 'badge-trend',
    '단기모멘텀': 'badge-momentum',
    '모멘텀': 'badge-momentum',
    '월봉10선': 'badge-monthly',
    '월봉10선돌파': 'badge-monthly',
  };

  function getBadgeClass(signal) {
    if (!signal) return 'badge-default';
    for (const [key, cls] of Object.entries(BADGE_MAP)) {
      if (signal.includes(key)) return cls;
    }
    return 'badge-default';
  }

  // ===== Init =====
  loadScanStatus();
})();
