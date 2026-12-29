import { useEffect, useRef, useState } from 'react';
import { Layout, LayoutContent } from '@astryxdesign/core/Layout';
import { VStack } from '@astryxdesign/core/Stack';
import { Button } from '@astryxdesign/core/Button';
import { useToast } from '@astryxdesign/core/Toast';
import { ExternalLink, Lock, Maximize2, RefreshCw } from 'lucide-react';

import PageHeader from '../components/PageHeader.jsx';
import { deriveOrder, scheduleText } from '../lib.js';

export default function OverviewPage({ data, refresh, reload, isAdmin, openLogin }) {
  const showToast = useToast();
  const iframeRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const [frameKey, setFrameKey] = useState(0);

  // 大屏 iframe 内登录管理员后可编辑单号；保存/更新完成后通知这里刷新整体数据
  useEffect(() => {
    function onMessage(e) {
      if (e.origin !== window.location.origin) return;
      if (e.data && e.data.type === 'express:data-changed') {
        reload();
        setFrameKey((k) => k + 1);
      }
    }
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [reload]);

  const orders = data.config.orders || [];
  const rows = orders.map((o) => deriveOrder(o, (data.traces || {})[o.number], data.config));
  const signedCount = rows.filter((r) => r.signed).length;
  const quota = data.quota || {};
  const remain = quota.remaining == null ? '未设置' : `${quota.remaining}/${quota.total}`;
  const nextRun = data.scheduler?.next_run || '未排期';

  const subtitle = `${scheduleText(data.config.schedule)} · 下次 ${nextRun.slice(5, 16)} · ${orders.length} 单（在途 ${orders.length - signedCount} / 已签收 ${signedCount}）· Key 配额 ${remain}${isAdmin ? '' : ' · 只读模式'}`;

  async function refreshAll() {
    if (!isAdmin) {
      showToast({ body: '请先登录管理员后再更新轨迹', type: 'error' });
      return;
    }
    setBusy(true);
    try {
      const d = await refresh();
      const quotaHit = (d.summary || []).some((s) => s.quota_exhausted);
      if (quotaHit) {
        showToast({ body: '快递100 配额已用尽，概览暂显示上次有效轨迹', type: 'error' });
      } else {
        const fails = (d.summary || []).filter((s) => !s.ok).length;
        showToast({
          body: fails ? `更新完成，${fails} 单抓取失败，可在「单号管理」查看原因` : '全部单号已更新',
          type: fails ? 'error' : 'info',
        });
      }
      setFrameKey((k) => k + 1);
    } catch (e) {
      showToast({ body: '更新失败：' + e.message, type: 'error' });
    }
    setBusy(false);
  }

  function fullscreen() {
    const el = iframeRef.current;
    if (el?.requestFullscreen) el.requestFullscreen();
  }

  return (
    <Layout
      height="fill"
      content={
        <LayoutContent padding={6}>
          <VStack gap={4}>
            <PageHeader
              title="概览"
              subtitle={subtitle}
              actions={
                <>
                  {!isAdmin ? (
                    <Button
                      variant="primary"
                      label="管理员登录"
                      icon={<Lock size={15} />}
                      onClick={openLogin}
                    />
                  ) : null}
                  <Button
                    variant={isAdmin ? 'primary' : undefined}
                    label="刷新全部"
                    icon={<RefreshCw size={15} />}
                    isLoading={busy}
                    isDisabled={!isAdmin}
                    tooltip={isAdmin ? undefined : '请先登录管理员'}
                    onClick={refreshAll}
                  />
                  <Button label="全屏" icon={<Maximize2 size={15} />} onClick={fullscreen} />
                  <Button
                    label="新窗口打开"
                    icon={<ExternalLink size={15} />}
                    onClick={() => window.open('/overview', '_blank')}
                  />
                </>
              }
            />
            <iframe
              ref={iframeRef}
              key={frameKey}
              className="overview-frame"
              src={`/overview?v=${frameKey}`}
              title="快递监控概览大屏"
            />
          </VStack>
        </LayoutContent>
      }
    />
  );
}
