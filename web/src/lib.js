export const DEFAULT_TEMPLATE = [
  '### 快递轨迹更新 · {{number}}',
  '> 备注：{{note}}',
  '**寄出**：<font color="warning">{{ship_date}}（{{ship_weekday}}）{{ship_time}}</font> · 从 {{ship_city}}',
  '**路线**：{{origin}} → {{destination}}',
  '**状态**：<font color="info">{{status}}</font>',
  '**最新节点**：<font color="warning">{{latest_time}}</font> {{latest_context}}',
  '**已寄出**：{{elapsed}}（第 {{elapsed_day_no}} 天）',
  '**{{duration_label}}**：{{duration}}{{delivered_line}}',
  '**触发条件**：{{triggers}}',
].join('\n');

export const TEMPLATE_VARS = [
  '{{number}}', '{{note}}', '{{ship_date}}', '{{ship_weekday}}', '{{ship_time}}',
  '{{ship_city}}', '{{ship_text}}', '{{elapsed}}', '{{elapsed_days}}', '{{elapsed_day_no}}',
  '{{duration}}', '{{duration_label}}', '{{total_days}}', '{{signed_date}}', '{{delivered_line}}',
  '{{status}}', '{{origin}}', '{{destination}}', '{{route}}', '{{latest_time}}',
  '{{latest_context}}', '{{triggers}}', '{{updated_at}}',
];

export function fmtDuration(a, b) {
  if (!a || !b) return '--';
  const t1 = new Date(String(a).replace(/-/g, '/')).getTime();
  const t2 = new Date(String(b).replace(/-/g, '/')).getTime();
  if (isNaN(t1) || isNaN(t2) || t2 < t1) return '--';
  let s = Math.floor((t2 - t1) / 1000);
  const d = Math.floor(s / 86400);
  s %= 86400;
  const h = Math.floor(s / 3600);
  s %= 3600;
  const m = Math.floor(s / 60);
  const parts = [];
  if (d) parts.push(d + '天');
  if (h) parts.push(h + '小时');
  if (m || !parts.length) parts.push(m + '分');
  return parts.join(' ');
}

export function nowStr() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

export function wkOf(s) {
  const d = new Date(String(s || '').replace(/-/g, '/'));
  return isNaN(d.getTime()) ? '' : '周' + '日一二三四五六'[d.getDay()];
}

export function dayNo(a, b) {
  const d1 = new Date(String(a || '').replace(/-/g, '/') + ' 00:00:00');
  const d2 = new Date(String(b || '').replace(/-/g, '/') + ' 00:00:00');
  if (isNaN(d1) || isNaN(d2)) return 0;
  return Math.max(Math.round((d2 - d1) / 86400000), 0) + 1;
}

export function bracketCity(s) {
  const m = String(s || '').match(/[\[【]([^】\]]{1,20})[\]】]/);
  return m ? m[1] : '';
}

/** 把订单 + 轨迹整理成表格/卡片可直接使用的派生数据 */
export function deriveOrder(order, trace, config) {
  const t = trace || {};
  const nodes = t.nodes || [];
  const first = nodes[0] || {};
  const last = nodes[nodes.length - 1] || {};
  const stTxt = String(nodes.length ? last.status || '' : t.status || '').trim();
  const lastTxt = (stTxt + ' ' + (last.context || '') + (nodes.length ? '' : ' ' + (t.status || ''))).trim();
  const signed =
    !/待签收|未签收|拒签|拒收|签收异常|签收失败|无法签收/.test(lastTxt) &&
    (/^(签收|已签收|本人签收|代签收|已妥投|已投递)$/.test(stTxt) ||
      /已签收|签收成功|本人签收|代签收|签收人|已妥投|已投递|派送成功/.test(lastTxt));
  const signedNode = signed
    ? [...nodes].reverse().find((n) => /签收/.test((n.context || '') + (n.status || '')))
    : null;
  const end = signedNode || last;
  const stale = !!(t.error && nodes.length);
  const status = stale
    ? t.status || '待抓取'
    : t.error
      ? '抓取失败'
      : t.status || '待抓取';
  const statusKind = signed ? 'success' : t.error ? 'error' : 'info';

  const ship = first.time || '';
  const shipDate = ship.slice(0, 10);
  const shipClock = ship.slice(11, 16);
  const shipCity = bracketCity(first.context) || t.origin || '';
  const now = nowStr();
  const elapsedText = ship ? fmtDuration(ship, now) : '--';
  const elapsedDayNo = ship ? Math.max(dayNo(shipDate, now.slice(0, 10)) - 1, 0) + 1 : 0;
  const deliveredAt = signed && end.time ? end.time : '';
  const totalDays = signed && ship && deliveredAt ? dayNo(shipDate, deliveredAt.slice(0, 10)) : 0;
  const whMap = new Map((config?.webhooks || []).map((w) => [w.id, w]));
  const webhookNames = (order.webhook_ids || [])
    .map((id) => (whMap.get(id) || {}).name || '')
    .filter(Boolean)
    .join('、');

  return {
    number: order.number,
    note: order.note || '',
    phone: order.phone || '',
    enabled: order.enabled !== false,
    webhookIds: order.webhook_ids || [],
    webhookNames,
    raw: order,
    trace: t,
    nodes,
    first,
    last,
    end,
    signed,
    stale,
    status,
    statusKind,
    error: t.error || '',
    channel: t.query_channel || '',
    shipRaw: ship,
    shipDate,
    shipWeekday: shipDate ? wkOf(shipDate) : '',
    shipClock,
    shipCity,
    elapsedText,
    elapsedDayNo,
    deliveredAt,
    deliveredDate: deliveredAt ? deliveredAt.slice(0, 10) : '',
    deliveredWeekday: deliveredAt ? wkOf(deliveredAt.slice(0, 10)) : '',
    deliveredClock: deliveredAt ? deliveredAt.slice(11, 16) : '',
    totalDays,
    durationText: fmtDuration(first.time, end.time),
    latestTime: last.time || '',
    latestContext: last.context || '',
    updatedAt: t.updated_at || '',
  };
}

export function scheduleText(sched) {
  const s = sched || {};
  if (!s.enabled || s.mode === 'off') return '自动更新已关闭';
  if (s.mode === 'daily') {
    const times = Array.isArray(s.times) && s.times.length ? s.times : [s.daily_time || '09:00'];
    return `每天 ${times.join('、')}`;
  }
  const h = Number(s.interval_hours ?? 3) || 3;
  const m = Number(s.interval_minutes ?? 0) || 0;
  return `每 ${h} 小时（每小时第 ${m} 分）`;
}

export function condText(cond) {
  const c = cond || {};
  const arr = [];
  if (c.on_change) arr.push('轨迹变化');
  if (c.on_delivering) arr.push('派送');
  if (c.on_signed) arr.push('签收');
  return arr.length ? arr.join(' / ') : '不通知';
}
