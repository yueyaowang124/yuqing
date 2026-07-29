// ===== 舆情监控中心 · app.js =====
const D = window.__LOCAL_DASHBOARD_DATA__ || { meta: {}, posts: {}, comments: {} };
const PLAT_NAMES = { weibo: '微博', douyin: '抖音', bilibili: 'B站', kuaishou: '快手', xiaohongshu: '小红书', tieba: '贴吧' };

// ===== 导航 =====
document.querySelectorAll('.menu-item').forEach(el => {
  el.addEventListener('click', () => {
    document.querySelectorAll('.menu-item').forEach(m => m.classList.remove('active'));
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    el.classList.add('active');
    const page = el.dataset.page;
    document.getElementById('page-' + page).classList.add('active');
    if (page === 'overview') initOverview();
    else if (page === 'comments') renderComments();
    else initPlatformPage(page);
  });
});

// ===== 工具函数 =====
function sentClass(s) { return s === '正面' ? 'sent-pos' : s === '负面' ? 'sent-neg' : s === '疑问' ? 'sent-qst' : 'sent-neu'; }
function escHtml(str) { const d = document.createElement('div'); d.textContent = str || ''; return d.innerHTML; }
function truncate(s, n) { return s && s.length > n ? s.slice(0, n) + '...' : (s || ''); }

function getAllPosts() {
  let all = [];
  for (const [plat, posts] of Object.entries(D.posts)) {
    posts.forEach(p => all.push({ ...p, platform: plat, _type: '帖子' }));
  }
  return all;
}

function getAllComments() {
  let all = [];
  for (const [plat, comments] of Object.entries(D.comments)) {
    comments.forEach(c => all.push({ ...c, platform: plat, _type: '评论' }));
  }
  return all;
}

// 时间解析 — 兼容多种格式
function parseTime(t) {
  if (!t) return null;
  // Unix时间戳（秒 or 毫秒）
  if (typeof t === 'number') {
    if (t > 1e12) return new Date(t); // 毫秒级（快手）
    return new Date(t * 1000); // 秒级
  }
  const s = String(t).trim();
  if (!s) return null;

  // 1. 中文月日格式 "06月30日 18:54" → 补2026
  let m = s.match(/^(\d{1,2})月(\d{1,2})日\s*(\d{1,2}):(\d{2})/);
  if (m) return new Date(2026, parseInt(m[1]) - 1, parseInt(m[2]), parseInt(m[3]), parseInt(m[4]));
  // "06月30日" 无时间
  m = s.match(/^(\d{1,2})月(\d{1,2})日/);
  if (m) return new Date(2026, parseInt(m[1]) - 1, parseInt(m[2]));

  // 2. 短格式 "07-15" → 补2026（必须在 new Date 前匹配，否则JS会解析错）
  m = s.match(/^(\d{2})-(\d{2})$/);
  if (m) return new Date(2026, parseInt(m[1]) - 1, parseInt(m[2]));

  // 3. 相对时间
  if (s.includes('小时前') || s.includes('分钟前')) return new Date();
  m = s.match(/(\d+)天前/);
  if (m) { const dd = new Date(); dd.setDate(dd.getDate() - parseInt(m[1])); return dd; }

  // 4. 标准格式（含年份） "2026-06-30 10:00:00" / ISO
  if (s.match(/^\d{4}/)) {
    const d = new Date(s);
    if (!isNaN(d.getTime())) return d;
  }

  return null;
}

function filterByTime(items, fromStr, toStr) {
  if (!fromStr && !toStr) return items;
  const from = fromStr ? new Date(fromStr + 'T00:00:00') : null;
  const to = toStr ? new Date(toStr + 'T23:59:59') : null;
  return items.filter(x => {
    const t = parseTime(x.postTime || x.createTime);
    if (!t) return false; // 无法解析时间的，筛选时排除
    if (from && t < from) return false;
    if (to && t > to) return false;
    return true;
  });
}

// ===== 总览 =====
let ovCharts = {};

function initOverview() {
  const fromStr = document.getElementById('ov-date-from').value;
  const toStr = document.getElementById('ov-date-to').value;

  let posts = getAllPosts();
  let comments = getAllComments();
  posts = filterByTime(posts, fromStr, toStr);
  comments = filterByTime(comments, fromStr, toStr);
  const all = [...posts, ...comments];

  // 筛选信息
  const info = document.getElementById('ov-filter-info');
  if (fromStr || toStr) {
    info.textContent = `筛选后: ${all.length}条 (帖子${posts.length} + 评论${comments.length})`;
  } else {
    info.textContent = '';
  }

  const total = all.length;
  const pos = all.filter(x => x.sentiment === '正面').length;
  const neg = all.filter(x => x.sentiment === '负面').length;
  const qst = all.filter(x => x.sentiment === '疑问').length;
  const neu = all.filter(x => x.sentiment === '中性').length;

  // 帖子/评论分开统计
  const pPos = posts.filter(x => x.sentiment === '正面').length;
  const pNeg = posts.filter(x => x.sentiment === '负面').length;
  const pQst = posts.filter(x => x.sentiment === '疑问').length;
  const pNeu = posts.filter(x => x.sentiment === '中性').length;
  const cPos = comments.filter(x => x.sentiment === '正面').length;
  const cNeg = comments.filter(x => x.sentiment === '负面').length;
  const cQst = comments.filter(x => x.sentiment === '疑问').length;
  const cNeu = comments.filter(x => x.sentiment === '中性').length;

  document.getElementById('ov-stats').innerHTML = `
    <div class="stat-card clickable" onclick="expandBySentiment('全部')"><div class="stat-label">采集总量</div><div class="stat-value c-blue">${total}</div><div class="stat-sub">帖子 ${posts.length} · 评论 ${comments.length}</div></div>
    <div class="stat-card clickable" onclick="expandBySentiment('正面')"><div class="stat-label">正面</div><div class="stat-value c-red">${pos}</div><div class="stat-sub">帖子 ${pPos} · 评论 ${cPos}<br>占比 ${(pos/Math.max(total,1)*100).toFixed(1)}%</div></div>
    <div class="stat-card clickable" onclick="expandBySentiment('负面')"><div class="stat-label">负面</div><div class="stat-value c-green">${neg}</div><div class="stat-sub">帖子 ${pNeg} · 评论 ${cNeg}<br>占比 ${(neg/Math.max(total,1)*100).toFixed(1)}%</div></div>
    <div class="stat-card clickable" onclick="expandBySentiment('疑问')"><div class="stat-label">疑问/建议</div><div class="stat-value" style="color:#f59e0b">${qst}</div><div class="stat-sub">帖子 ${pQst} · 评论 ${cQst}<br>占比 ${(qst/Math.max(total,1)*100).toFixed(1)}%</div></div>
    <div class="stat-card clickable" onclick="expandBySentiment('中性')"><div class="stat-label">中性</div><div class="stat-value c-gray">${neu}</div><div class="stat-sub">帖子 ${pNeu} · 评论 ${cNeu}<br>占比 ${(neu/Math.max(total,1)*100).toFixed(1)}%</div></div>
  `;

  // 情感分布饼图
  if (ovCharts.sent) ovCharts.sent.dispose();
  ovCharts.sent = echarts.init(document.getElementById('sentChart'));
  ovCharts.sent.setOption({
    color: ['#94a3b8', '#ef4444', '#22c55e', '#f59e0b'],
    series: [{
      type: 'pie', radius: ['45%', '70%'], center: ['50%', '55%'],
      label: { formatter: '{b}\n{c}', fontSize: 11 },
      data: [
        { name: '中性', value: neu },
        { name: '正面', value: pos },
        { name: '负面', value: neg },
        { name: '疑问', value: qst },
      ],
      emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.15)' } }
    }]
  });
  ovCharts.sent.on('click', function(params) {
    expandBySentiment(params.name);
  });

  // 平台情感对比
  const platKeys = Object.keys(D.posts);
  const platLabels = platKeys.map(k => PLAT_NAMES[k] || k);
  const platPos = platKeys.map(k => {
    const items = [...(D.posts[k] || []), ...(D.comments[k] || [])].filter(x => {
      const t = parseTime(x.postTime || x.createTime);
      if (fromStr && t && t < new Date(fromStr)) return false;
      if (toStr && t && t > new Date(toStr + 'T23:59:59')) return false;
      return x.sentiment === '正面';
    });
    return items.length;
  });
  const platNeg = platKeys.map(k => {
    const items = [...(D.posts[k] || []), ...(D.comments[k] || [])].filter(x => {
      const t = parseTime(x.postTime || x.createTime);
      if (fromStr && t && t < new Date(fromStr)) return false;
      if (toStr && t && t > new Date(toStr + 'T23:59:59')) return false;
      return x.sentiment === '负面';
    });
    return items.length;
  });
  const platNeu2 = platKeys.map(k => {
    const items = [...(D.posts[k] || []), ...(D.comments[k] || [])].filter(x => {
      const t = parseTime(x.postTime || x.createTime);
      if (fromStr && t && t < new Date(fromStr)) return false;
      if (toStr && t && t > new Date(toStr + 'T23:59:59')) return false;
      return x.sentiment === '中性';
    });
    return items.length;
  });

  if (ovCharts.platform) ovCharts.platform.dispose();
  ovCharts.platform = echarts.init(document.getElementById('platformChart'));
  ovCharts.platform.setOption({
    color: ['#ef4444', '#22c55e', '#d1d5db'],
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    grid: { left: 60, right: 20, top: 20, bottom: 40 },
    xAxis: { type: 'category', data: platLabels, axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', axisLabel: { fontSize: 11 } },
    series: [
      { name: '正面', type: 'bar', stack: 'total', data: platPos },
      { name: '负面', type: 'bar', stack: 'total', data: platNeg },
      { name: '中性', type: 'bar', stack: 'total', data: platNeu2 },
    ]
  });

  // 话题分布
  const topicCount = {};
  all.forEach(x => { const t = x.topic || '无关内容'; topicCount[t] = (topicCount[t] || 0) + 1; });
  const topicSorted = Object.entries(topicCount).filter(([k]) => k !== '无关内容').sort((a, b) => b[1] - a[1]).slice(0, 8);

  if (ovCharts.topic) ovCharts.topic.dispose();
  ovCharts.topic = echarts.init(document.getElementById('topicChart'));
  ovCharts.topic.setOption({
    color: ['#3b82f6'],
    tooltip: { trigger: 'axis' },
    grid: { left: 110, right: 30, top: 10, bottom: 20 },
    xAxis: { type: 'value', axisLabel: { fontSize: 11 } },
    yAxis: { type: 'category', data: topicSorted.map(([k]) => k).reverse(), axisLabel: { fontSize: 11 } },
    series: [{ type: 'bar', data: topicSorted.map(([, v]) => v).reverse(), barWidth: 18 }]
  });
  ovCharts.topic.on('click', function(params) {
    expandByTopic(params.name);
  });

  // 风险信号
  const negItems = all.filter(x => x.sentiment === '负面');
  const signals = {};
  negItems.forEach(x => {
    const t = (x.text || x.title || x.content || '').toLowerCase();
    let cat = '其他';
    if (t.includes('缝合') || t.includes('抄袭') || t.includes('大杂烩') || t.includes('换皮')) cat = '抄袭/缝合';
    else if (t.includes('侵权') || t.includes('版权')) cat = '版权侵权';
    else if (t.includes('bug') || t.includes('穿模') || t.includes('闪退')) cat = 'Bug/质量';
    else if (t.includes('卡顿') || t.includes('卡成') || t.includes('掉帧')) cat = '性能卡顿';
    else if (t.includes('垃圾') || t.includes('劝退')) cat = '整体差评';
    signals[cat] = (signals[cat] || 0) + 1;
  });
  document.getElementById('riskSignals').innerHTML = '<div class="signal-grid">' +
    Object.entries(signals).filter(([, v]) => v > 0).sort((a,b) => b[1]-a[1]).map(([k, v]) =>
      `<div class="signal-item" onclick="expandByRisk('${k}')"><div class="num">${v}</div><div class="name">${k}</div></div>`
    ).join('') + '</div>';

  // 时间趋势
  const weekMap = {};
  posts.forEach(p => {
    let pt = p.postTime;
    if (!pt) return;
    try {
      const d = new Date(pt);
      if (isNaN(d.getTime()) || d.getFullYear() < 2026) return;
      const wk = getWeekLabel(d);
      weekMap[wk] = (weekMap[wk] || 0) + 1;
    } catch(e) {}
  });
  const weekKeys = Object.keys(weekMap).sort();
  if (ovCharts.trend) ovCharts.trend.dispose();
  ovCharts.trend = echarts.init(document.getElementById('trendChart'));
  ovCharts.trend.setOption({
    color: ['#3b82f6'],
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 20, bottom: 30 },
    xAxis: { type: 'category', data: weekKeys, axisLabel: { fontSize: 10, rotate: 30 } },
    yAxis: { type: 'value', axisLabel: { fontSize: 11 } },
    series: [{ type: 'line', data: weekKeys.map(k => weekMap[k]), smooth: true, areaStyle: { opacity: 0.15 } }]
  });

  // resize
  window.addEventListener('resize', () => {
    Object.values(ovCharts).forEach(c => c && c.resize && c.resize());
  });

  closeExpand();
}

function getWeekLabel(d) {
  const jan1 = new Date(d.getFullYear(), 0, 1);
  const wk = Math.ceil(((d - jan1) / 86400000 + jan1.getDay() + 1) / 7);
  return `W${wk}`;
}

// ===== 展开面板 =====
function getFilteredAll() {
  const fromStr = document.getElementById('ov-date-from').value;
  const toStr = document.getElementById('ov-date-to').value;
  let posts = getAllPosts();
  let comments = getAllComments();
  posts = filterByTime(posts, fromStr, toStr);
  comments = filterByTime(comments, fromStr, toStr);
  return [...posts, ...comments];
}

window.expandBySentiment = function(sentiment) {
  let items = getFilteredAll();
  if (sentiment !== '全部') items = items.filter(x => x.sentiment === sentiment);
  items.sort((a, b) => (b.likeCount || 0) - (a.likeCount || 0));
  showExpandPanel(`${sentiment === '全部' ? '全部内容' : sentiment + '内容'} (${items.length}条)`, items);
};

window.expandByTopic = function(topic) {
  let items = getFilteredAll().filter(x => x.topic === topic);
  items.sort((a, b) => (b.likeCount || 0) - (a.likeCount || 0));
  showExpandPanel(`话题: ${topic} (${items.length}条)`, items);
};

window.expandByRisk = function(riskType) {
  const keywords = {
    '抄袭/缝合': ['缝合', '抄袭', '大杂烩', '换皮'],
    '版权侵权': ['侵权', '版权'],
    'Bug/质量': ['bug', '穿模', '闪退'],
    '性能卡顿': ['卡顿', '卡成', '掉帧'],
    '整体差评': ['垃圾', '劝退'],
  };
  const kws = keywords[riskType] || [];
  let items = getFilteredAll().filter(x => {
    if (x.sentiment !== '负面') return false;
    const t = (x.text || x.title || x.content || '').toLowerCase();
    return kws.some(k => t.includes(k));
  });
  items.sort((a, b) => (b.likeCount || 0) - (a.likeCount || 0));
  showExpandPanel(`风险: ${riskType} (${items.length}条)`, items);
};

function showExpandPanel(title, items) {
  const panel = document.getElementById('ov-expand');
  document.getElementById('ov-expand-title').textContent = title;
  const tbody = document.getElementById('ov-expand-tbody');
  tbody.innerHTML = items.map((x, i) => {
    const text = x.text || x.title || x.content || '';
    const url = x.url || x.parentUrl || '';
    return `<tr>
      <td>${i + 1}</td>
      <td><span class="plat-tag">${PLAT_NAMES[x.platform] || x.platform}</span></td>
      <td>${x._type || ''}</td>
      <td><span class="sent-tag ${sentClass(x.sentiment)}">${x.sentiment}</span></td>
      <td>${x.likeCount || 0}</td>
      <td style="max-width:400px;line-height:1.4;font-size:12px">${escHtml(truncate(text, 150))}${x.parentTitle ? '<div class="parent-link" style="margin-top:4px">来源: ' + escHtml(truncate(x.parentTitle, 40)) + '</div>' : ''}</td>
      <td>${url ? `<a href="${escHtml(url)}" target="_blank" style="color:#2563eb;font-size:11px">查看</a>` : ''}</td>
    </tr>`;
  }).join('');
  panel.style.display = 'block';
  panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

window.closeExpand = function() {
  document.getElementById('ov-expand').style.display = 'none';
};

// ===== 平台页面 =====
function initPlatformPage(plat) {
  const container = document.getElementById('page-' + plat);
  const posts = D.posts[plat] || [];
  const comments = D.comments[plat] || [];
  const all = [...posts, ...comments];
  const pos = all.filter(x => x.sentiment === '正面').length;
  const neg = all.filter(x => x.sentiment === '负面').length;

  container.innerHTML = `
    <div class="filter-bar">
      <span class="filter-label">时间：</span>
      <input type="date" class="filter-input" id="${plat}-date-from" onchange="applyPlatFilter('${plat}')">
      <span class="filter-label" style="margin:0 2px">至</span>
      <input type="date" class="filter-input" id="${plat}-date-to" onchange="applyPlatFilter('${plat}')">
      <span class="filter-label" style="margin-left:8px">情感：</span>
      <select class="filter-select" id="${plat}-sent" onchange="applyPlatFilter('${plat}')">
        <option value="">全部</option>
        <option value="负面">负面</option>
        <option value="正面">正面</option>
        <option value="中性">中性</option>
      </select>
      <span class="filter-label">关键词：</span>
      <input class="filter-input" id="${plat}-kw" placeholder="搜索内容..." oninput="applyPlatFilter('${plat}')" style="width:140px"/>
      <button class="reset-btn" onclick="resetPlatFilter('${plat}')">重置</button>
    </div>
    <div class="grid-4">
      <div class="stat-card"><div class="stat-label">帖子数</div><div class="stat-value c-blue">${posts.length}</div></div>
      <div class="stat-card"><div class="stat-label">评论数</div><div class="stat-value c-blue">${comments.length}</div></div>
      <div class="stat-card"><div class="stat-label">正面</div><div class="stat-value c-red">${pos}</div><div class="stat-sub">${(pos/Math.max(all.length,1)*100).toFixed(1)}%</div></div>
      <div class="stat-card"><div class="stat-label">负面</div><div class="stat-value c-green">${neg}</div><div class="stat-sub">${(neg/Math.max(all.length,1)*100).toFixed(1)}%</div></div>
    </div>
    <div class="card">
      <div class="card-title">帖子数据 <span class="table-count" id="${plat}-posts-count">(${posts.length}条)</span></div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>#</th><th>发布时间</th><th>作者</th><th>情感</th><th>话题</th><th>赞</th><th>评论</th><th>内容</th><th>原文</th></tr></thead>
          <tbody id="${plat}-posts-tbody"></tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <div class="card-title">评论数据 <span class="table-count" id="${plat}-comments-count">(${comments.length}条)</span></div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>#</th><th>情感</th><th>赞</th><th>评论内容</th><th>来源帖子</th><th>原文</th></tr></thead>
          <tbody id="${plat}-comments-tbody"></tbody>
        </table>
      </div>
    </div>
  `;

  renderPlatformPosts(plat, posts);
  renderPlatformComments(plat, comments);
}

window.applyPlatFilter = function(plat) {
  const fromStr = document.getElementById(plat + '-date-from').value;
  const toStr = document.getElementById(plat + '-date-to').value;
  const sent = document.getElementById(plat + '-sent').value;
  const kw = (document.getElementById(plat + '-kw').value || '').toLowerCase();

  let posts = filterByTime(D.posts[plat] || [], fromStr, toStr);
  let comments = filterByTime(D.comments[plat] || [], fromStr, toStr);

  if (sent) {
    posts = posts.filter(p => p.sentiment === sent);
    comments = comments.filter(c => c.sentiment === sent);
  }
  if (kw) {
    posts = posts.filter(p => ((p.title||'') + (p.content||'') + (p.author||'')).toLowerCase().includes(kw));
    comments = comments.filter(c => ((c.text||'') + (c.parentTitle || '')).toLowerCase().includes(kw));
  }

  // 更新统计卡片
  const all = [...posts, ...comments];
  const pos = all.filter(x => x.sentiment === '正面').length;
  const neg = all.filter(x => x.sentiment === '负面').length;
  const statsGrid = document.getElementById('page-' + plat).querySelector('.grid-4');
  if (statsGrid) {
    statsGrid.innerHTML = `
      <div class="stat-card"><div class="stat-label">帖子数</div><div class="stat-value c-blue">${posts.length}</div></div>
      <div class="stat-card"><div class="stat-label">评论数</div><div class="stat-value c-blue">${comments.length}</div></div>
      <div class="stat-card"><div class="stat-label">正面</div><div class="stat-value c-red">${pos}</div><div class="stat-sub">${(pos/Math.max(all.length,1)*100).toFixed(1)}%</div></div>
      <div class="stat-card"><div class="stat-label">负面</div><div class="stat-value c-green">${neg}</div><div class="stat-sub">${(neg/Math.max(all.length,1)*100).toFixed(1)}%</div></div>
    `;
  }

  document.getElementById(plat + '-posts-count').textContent = `(${posts.length}条)`;
  document.getElementById(plat + '-comments-count').textContent = `(${comments.length}条)`;
  renderPlatformPosts(plat, posts);
  renderPlatformComments(plat, comments);
};

window.resetPlatFilter = function(plat) {
  document.getElementById(plat + '-date-from').value = '';
  document.getElementById(plat + '-date-to').value = '';
  document.getElementById(plat + '-sent').value = '';
  document.getElementById(plat + '-kw').value = '';
  applyPlatFilter(plat);
};

function renderPlatformPosts(plat, posts) {
  const tbody = document.getElementById(plat + '-posts-tbody');
  if (!tbody) return;
  tbody.innerHTML = posts.map((p, i) => `
    <tr>
      <td>${i + 1}</td>
      <td style="white-space:nowrap;font-size:11px">${truncate(p.postTime, 16)}</td>
      <td>${escHtml(truncate(p.author, 12))}</td>
      <td><span class="sent-tag ${sentClass(p.sentiment)}">${p.sentiment}</span></td>
      <td style="font-size:11px">${escHtml(p.topic || '')}</td>
      <td>${p.likeCount || 0}</td>
      <td>${p.commentCount || 0}</td>
      <td style="max-width:300px;font-size:11px;line-height:1.4">${escHtml(truncate(p.title || p.content, 80))}</td>
      <td>${p.url ? `<a href="${escHtml(p.url)}" target="_blank" style="color:#2563eb;font-size:11px">查看</a>` : ''}</td>
    </tr>
  `).join('');
}

function renderPlatformComments(plat, comments) {
  const tbody = document.getElementById(plat + '-comments-tbody');
  if (!tbody) return;
  const sorted = comments.sort((a, b) => (b.likeCount || 0) - (a.likeCount || 0));
  tbody.innerHTML = sorted.slice(0, 300).map((c, i) => `
    <tr>
      <td>${i + 1}</td>
      <td><span class="sent-tag ${sentClass(c.sentiment)}">${c.sentiment}</span></td>
      <td>${c.likeCount || 0}</td>
      <td style="max-width:280px;font-size:11px;line-height:1.4">${escHtml(truncate(c.text, 100))}</td>
      <td style="max-width:200px">
        ${c.parentTitle ? `<div class="parent-link">
          <div>${escHtml(truncate(c.parentTitle, 40))}</div>
          ${c.parentUrl ? `<a href="${escHtml(c.parentUrl)}" target="_blank">查看原帖</a>` : ''}
        </div>` : '<span style="color:#d1d5db">-</span>'}
      </td>
      <td>${c.parentUrl ? `<a href="${escHtml(c.parentUrl)}" target="_blank" style="color:#2563eb;font-size:11px">原帖</a>` : ''}</td>
    </tr>
  `).join('');
}

// ===== 评论分析 =====
let cmCharts = {};

window.renderComments = function() {
  const platFilter = document.getElementById('cm-platform').value;
  const sentFilter = document.getElementById('cm-sent').value;
  const kwFilter = (document.getElementById('cm-kw').value || '').toLowerCase();
  const fromStr = document.getElementById('cm-date-from').value;
  const toStr = document.getElementById('cm-date-to').value;

  let all = getAllComments();
  all = filterByTime(all, fromStr, toStr);
  if (platFilter) all = all.filter(c => c.platform === platFilter);
  if (sentFilter) all = all.filter(c => c.sentiment === sentFilter);
  if (kwFilter) all = all.filter(c => (c.text + (c.parentTitle || '')).toLowerCase().includes(kwFilter));

  const total = all.length;
  const pos = all.filter(c => c.sentiment === '正面').length;
  const neg = all.filter(c => c.sentiment === '负面').length;
  const neu = all.filter(c => c.sentiment === '中性').length;

  document.getElementById('cm-stats').innerHTML = `
    <div class="stat-card"><div class="stat-label">评论总量</div><div class="stat-value c-blue">${total}</div></div>
    <div class="stat-card"><div class="stat-label">正面</div><div class="stat-value c-red">${pos}</div><div class="stat-sub">${(pos/Math.max(total,1)*100).toFixed(1)}%</div></div>
    <div class="stat-card"><div class="stat-label">负面</div><div class="stat-value c-green">${neg}</div><div class="stat-sub">${(neg/Math.max(total,1)*100).toFixed(1)}%</div></div>
    <div class="stat-card"><div class="stat-label">中性</div><div class="stat-value c-gray">${neu}</div><div class="stat-sub">${(neu/Math.max(total,1)*100).toFixed(1)}%</div></div>
  `;

  // 评论情感饼图
  if (cmCharts.sent) cmCharts.sent.dispose();
  cmCharts.sent = echarts.init(document.getElementById('cmSentChart'));
  cmCharts.sent.setOption({
    color: ['#94a3b8', '#ef4444', '#22c55e'],
    series: [{
      type: 'pie', radius: ['40%', '65%'], center: ['50%', '55%'],
      label: { formatter: '{b} {c}', fontSize: 11 },
      data: [{ name: '中性', value: neu }, { name: '正面', value: pos }, { name: '负面', value: neg }]
    }]
  });

  // 平台评论量
  if (cmCharts.plat) cmCharts.plat.dispose();
  cmCharts.plat = echarts.init(document.getElementById('cmPlatChart'));
  const platKeys = Object.keys(D.comments);
  const platCounts = platKeys.map(k => {
    let items = D.comments[k] || [];
    items = filterByTime(items, fromStr, toStr);
    return items.length;
  });
  cmCharts.plat.setOption({
    color: ['#3b82f6'],
    grid: { left: 60, right: 20, top: 10, bottom: 30 },
    xAxis: { type: 'category', data: platKeys.map(k => PLAT_NAMES[k] || k), axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', axisLabel: { fontSize: 11 } },
    series: [{ type: 'bar', data: platCounts, barWidth: 30 }]
  });

  // 表格
  const sorted = all.sort((a, b) => (b.likeCount || 0) - (a.likeCount || 0)).slice(0, 200);
  document.getElementById('cm-count').textContent = `(显示 ${sorted.length} / ${total} 条)`;

  const tbody = document.getElementById('cm-tbody');
  tbody.innerHTML = sorted.map((c, i) => `
    <tr>
      <td>${i + 1}</td>
      <td><span class="plat-tag">${PLAT_NAMES[c.platform] || c.platform}</span></td>
      <td><span class="sent-tag ${sentClass(c.sentiment)}">${c.sentiment}</span></td>
      <td>${c.likeCount || 0}</td>
      <td style="max-width:300px;line-height:1.4">${escHtml(truncate(c.text, 120))}</td>
      <td style="max-width:220px">
        ${c.parentTitle ? `<div class="parent-link">
          <div>${escHtml(truncate(c.parentTitle, 50))}</div>
          <div style="color:#9ca3af;font-size:10px">@${escHtml(c.parentAuthor || '')}</div>
          ${c.parentUrl ? `<a href="${escHtml(c.parentUrl)}" target="_blank">查看原帖</a>` : ''}
        </div>` : '<span style="color:#d1d5db">-</span>'}
      </td>
      <td>${c.parentUrl ? `<a href="${escHtml(c.parentUrl)}" target="_blank" style="color:#2563eb;font-size:11px">原帖</a>` : ''}</td>
    </tr>
  `).join('');

  window.addEventListener('resize', () => { Object.values(cmCharts).forEach(c => c && c.resize && c.resize()); });
};

window.resetCommentFilter = function() {
  document.getElementById('cm-platform').value = '';
  document.getElementById('cm-sent').value = '';
  document.getElementById('cm-kw').value = '';
  document.getElementById('cm-date-from').value = '';
  document.getElementById('cm-date-to').value = '';
  renderComments();
};

// ===== 初始化 =====
initOverview();
