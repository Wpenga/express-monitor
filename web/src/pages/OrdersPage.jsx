import { useMemo, useState } from 'react';
import { Layout, LayoutContent } from '@astryxdesign/core/Layout';
import { VStack, HStack, StackItem } from '@astryxdesign/core/Stack';
import { Button } from '@astryxdesign/core/Button';
import { Badge } from '@astryxdesign/core/Badge';
import { Table, pixel, proportional } from '@astryxdesign/core/Table';
import { EmptyState } from '@astryxdesign/core/EmptyState';
import { TextInput } from '@astryxdesign/core/TextInput';
import { Selector } from '@astryxdesign/core/Selector';
import { Text } from '@astryxdesign/core/Text';
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog';
import { DropdownMenu } from '@astryxdesign/core/DropdownMenu';
import { useToast } from '@astryxdesign/core/Toast';
import { Lock, Plus, RefreshCw } from 'lucide-react';

import PageHeader from '../components/PageHeader.jsx';
import OrderDialog from '../components/OrderDialog.jsx';
import { deriveOrder } from '../lib.js';

const STATUS_OPTIONS = [
  { value: 'all', label: '全部状态' },
  { value: 'transit', label: '在途' },
  { value: 'signed', label: '已签收' },
  { value: 'error', label: '异常 / 失败' },
];

function statusBucket(row) {
  if (row.signed) return 'signed';
  if (row.error) return 'error';
  return 'transit';
}

function summaryToast(number, item, traceInfo) {
  if (!item) return { body: `${number} 已处理`, type: 'info' };
  if (item.ok) {
    const channel = traceInfo?.query_channel ? `（${traceInfo.query_channel}）` : '';
    const trig = item.triggers && item.triggers.length ? `，触发通知：${item.triggers.join('、')}` : '';
    return { body: `${number} 已更新${channel}${trig}`, type: 'info' };
  }
  if (item.quota_exhausted) {
    return { body: `${number}：快递100 配额已用尽，暂显示上次有效轨迹`, type: 'error' };
  }
  return { body: `${number} 抓取失败：${String(item.error || '未知原因').slice(0, 120)}`, type: 'error' };
}

export default function OrdersPage({ data, refresh, saveConfig, notify, reload, isAdmin, openLogin }) {
  const showToast = useToast();
  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [busyNum, setBusyNum] = useState('');
  const [busyAll, setBusyAll] = useState(false);
  const [dialog, setDialog] = useState(null); // {open, order}
  const [delTarget, setDelTarget] = useState(null);
  const [delBusy, setDelBusy] = useState(false);

  const config = data.config;
  const orders = config.orders || [];
  const traces = data.traces || {};

  const allRows = useMemo(
    () => orders.map((o) => deriveOrder(o, traces[o.number], config)),
    [orders, traces, config],
  );
  const rows = useMemo(() => {
    const kw = q.trim().toLowerCase();
    return allRows.filter((r) => {
      if (statusFilter !== 'all' && statusBucket(r) !== statusFilter) return false;
      if (!kw) return true;
      return [r.number, r.note, r.shipCity, r.latestContext, r.status]
        .join(' ')
        .toLowerCase()
        .includes(kw);
    });
  }, [allRows, q, statusFilter]);

  const signedCount = allRows.filter((r) => r.signed).length;
  const errorCount = allRows.filter((r) => r.error && !r.signed).length;

  function requireAdmin() {
    if (isAdmin) return true;
    showToast({ body: '当前为只读模式，请先登录管理员', type: 'error' });
    return false;
  }

  async function doRefresh(number, forceKey) {
    if (!requireAdmin()) return;
    setBusyNum(number + (forceKey ? ':key' : ''));
    try {
      const d = await refresh([number], !!forceKey);
      const item = (d.summary || [])[0];
      showToast(summaryToast(number, item, d.traces?.[number]));
    } catch (e) {
      showToast({ body: '更新失败：' + e.message, type: 'error' });
    }
    setBusyNum('');
  }

  async function doRefreshAll() {
    if (!requireAdmin()) return;
    setBusyAll(true);
    try {
      const d = await refresh();
      const list = d.summary || [];
      const fails = list.filter((s) => !s.ok);
      if (fails.length) {
        showToast({
          body: `${list.length} 单已处理，${fails.length} 单失败：${fails.map((f) => f.number).join('、')}`,
          type: 'error',
        });
      } else {
        showToast({ body: `全部 ${list.length} 单已更新`, type: 'info' });
      }
    } catch (e) {
      showToast({ body: '更新失败：' + e.message, type: 'error' });
    }
    setBusyAll(false);
  }

  async function doNotify(number) {
    if (!requireAdmin()) return;
    try {
      const d = await notify(number);
      const list = d.results || [];
      const ok = list.filter((r) => r.ok).length;
      showToast({
        body: ok ? `已发送 ${number} 轨迹到 ${ok} 个通知群` : `${number} 未发送（请检查该单号的通知群配置）`,
        type: ok ? 'info' : 'error',
      });
    } catch (e) {
      showToast({ body: '发送失败：' + e.message, type: 'error' });
    }
  }

  async function handleSave(nextCfg, renames, num, opts) {
    if (!requireAdmin()) throw new Error('请先登录管理员');
    await saveConfig(nextCfg, renames);
    if (opts && opts.refresh === false) {
      showToast({ body: `已保存 ${num}`, type: 'info' });
      return;
    }
    try {
      const d = await refresh([num]);
      const item = (d.summary || [])[0];
      const t = summaryToast(num, item, d.traces?.[num]);
      showToast({ body: '已保存，' + t.body, type: t.type });
    } catch (e) {
      showToast({ body: `已保存 ${num}，但抓取失败：${e.message}`, type: 'error' });
    }
  }

  async function confirmDelete() {
    if (!delTarget || !requireAdmin()) return;
    setDelBusy(true);
    try {
      const next = JSON.parse(JSON.stringify(config));
      next.orders = next.orders.filter((o) => o.number !== delTarget.number);
      await saveConfig(next);
      showToast({ body: `已删除 ${delTarget.number}`, type: 'info' });
      setDelTarget(null);
    } catch (e) {
      showToast({ body: '删除失败：' + e.message, type: 'error' });
    }
    setDelBusy(false);
  }

  const columns = [
    {
      key: 'number',
      header: '单号 / 备注',
      width: proportional(1.5, { minWidth: 185 }),
      renderCell: (r) => (
        <VStack gap={0.5}>
          <Text weight="semibold" className="mono-num">
            {r.number}
          </Text>
          <Text type="supporting" color="secondary">
            {r.note || '—'}
            {r.webhookNames ? ` · 通知 ${r.webhookNames}` : ''}
          </Text>
        </VStack>
      ),
    },
    {
      key: 'status',
      header: '状态',
      width: pixel(92),
      renderCell: (r) => <Badge variant={r.statusKind} label={r.status} />,
    },
    {
      key: 'ship',
      header: '寄出',
      width: pixel(180),
      renderCell: (r) =>
        r.shipRaw ? (
          <VStack gap={0.5}>
            <Text>
              {r.shipDate} {r.shipWeekday} {r.shipClock}
            </Text>
            <Text type="supporting" color="secondary">
              {r.shipCity || '—'}
            </Text>
          </VStack>
        ) : (
          <Text color="secondary">暂无揽收</Text>
        ),
    },
    {
      key: 'elapsed',
      header: '时效',
      width: pixel(142),
      renderCell: (r) =>
        r.signed ? (
          <VStack gap={0.5}>
            <Text weight="semibold">全程 {r.totalDays} 天</Text>
            <Text type="supporting" color="secondary">
              {r.deliveredDate} {r.deliveredClock} 签收 · {r.durationText}
            </Text>
          </VStack>
        ) : (
          <VStack gap={0.5}>
            <Text weight="semibold">{r.elapsedText}</Text>
            <Text type="supporting" color="secondary">
              {r.shipRaw ? `第 ${r.elapsedDayNo} 天` : '—'}
            </Text>
          </VStack>
        ),
    },
    {
      key: 'latest',
      header: '最新节点',
      width: proportional(1.4, { minWidth: 180 }),
      renderCell: (r) => (
        <VStack gap={0.5}>
          <HStack gap={2} vAlign="center">
            <Text>{r.latestTime || '--'}</Text>
            {r.stale ? <Badge variant="warning" label="上次轨迹" /> : null}
          </HStack>
          <Text type="supporting" color="secondary" maxLines={1}>
            {r.latestContext || r.error || '—'}
          </Text>
        </VStack>
      ),
    },
    {
      key: 'actions',
      header: '操作',
      width: pixel(300),
      renderCell: (r) => (
        <HStack gap={1} vAlign="center" className="order-acts">
          <Button
            size="sm"
            label="更新"
            isLoading={busyNum === r.number}
            isDisabled={!isAdmin || (!!busyNum && busyNum !== r.number)}
            tooltip={isAdmin ? undefined : '请先登录管理员'}
            onClick={() => doRefresh(r.number, false)}
          />
          <Button
            size="sm"
            variant="ghost"
            label="Key"
            tooltip={isAdmin ? '跳过免 Key，直接用 API Key 查询一次' : '请先登录管理员'}
            isLoading={busyNum === r.number + ':key'}
            isDisabled={!isAdmin || !!busyNum}
            onClick={() => doRefresh(r.number, true)}
          />
          <Button
            size="sm"
            variant="ghost"
            label="编辑"
            isDisabled={!isAdmin}
            tooltip={isAdmin ? undefined : '请先登录管理员'}
            onClick={() => setDialog({ open: true, order: r.raw })}
          />
          <DropdownMenu
            button={{ label: '更多', size: 'sm', variant: 'ghost', isDisabled: !isAdmin }}
            items={[
              { label: '发送通知', onClick: () => doNotify(r.number), isDisabled: !isAdmin },
              { label: '删除单号', variant: 'destructive', onClick: () => setDelTarget(r), isDisabled: !isAdmin },
            ]}
          />
        </HStack>
      ),
    },
  ];

  const visibleColumns = isAdmin ? columns : columns.filter((c) => c.key !== 'actions');

  return (
    <>
      <Layout
        height="fill"
        content={
        <LayoutContent padding={6}>
          <VStack gap={4}>
            <PageHeader
              title="单号管理"
              subtitle={`共 ${allRows.length} 单 · 在途 ${allRows.length - signedCount - errorCount} · 已签收 ${signedCount}${errorCount ? ` · 异常 ${errorCount}` : ''}${isAdmin ? '' : ' · 只读模式'}`}
              actions={
                isAdmin ? (
                  <>
                    <Button
                      label="更新全部"
                      icon={<RefreshCw size={15} />}
                      isLoading={busyAll}
                      onClick={doRefreshAll}
                    />
                    <Button
                      variant="primary"
                      label="新增单号"
                      icon={<Plus size={15} />}
                      onClick={() => setDialog({ open: true, order: null })}
                    />
                  </>
                ) : (
                  <Button
                    variant="primary"
                    label="管理员登录"
                    icon={<Lock size={15} />}
                    onClick={openLogin}
                  />
                )
              }
            />
            <HStack gap={2} vAlign="center" wrap="wrap">
              <StackItem size="fill" style={{ maxWidth: 360 }}>
                <TextInput
                  label="搜索"
                  isLabelHidden
                  value={q}
                  onChange={setQ}
                  startIcon="search"
                  placeholder="搜索单号 / 备注 / 城市 / 轨迹"
                  hasClear
                />
              </StackItem>
              <VStack width={150}>
                <Selector
                  label="状态筛选"
                  isLabelHidden
                  options={STATUS_OPTIONS}
                  value={statusFilter}
                  onChange={(v) => setStatusFilter(v || 'all')}
                  size="md"
                />
              </VStack>
            </HStack>
            <Table
              data={rows}
              columns={visibleColumns}
              idKey="number"
              hasHover
              density="balanced"
              emptyState={
                <EmptyState
                  title={allRows.length ? '没有匹配的单号' : '还没有监控单号'}
                  description={allRows.length ? '换个关键词或状态筛选项试试' : '点击右上角「新增单号」添加第一个快递单号'}
                  isCompact
                />
              }
            />
          </VStack>
        </LayoutContent>
        }
      />
      <OrderDialog
        open={!!dialog?.open}
        order={dialog?.order || null}
        config={config}
        onClose={() => setDialog(null)}
        onSave={handleSave}
      />
      <Dialog
        isOpen={!!delTarget}
        onOpenChange={(v) => {
          if (!v && !delBusy) setDelTarget(null);
        }}
        width={420}
        purpose="info">
        <VStack gap={4}>
          <DialogHeader
            title="删除这个快递单号？"
            subtitle={delTarget ? `${delTarget.number}${delTarget.note ? ' · ' + delTarget.note : ''}，轨迹记录会一并移除` : ''}
            onOpenChange={(v) => {
              if (!v && !delBusy) setDelTarget(null);
            }}
          />
          <HStack gap={2} hAlign="end">
            <Button label="取消" onClick={() => setDelTarget(null)} isDisabled={delBusy} />
            <Button label="删除" variant="destructive" onClick={confirmDelete} isLoading={delBusy} />
          </HStack>
        </VStack>
      </Dialog>
    </>
  );
}
