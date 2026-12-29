import { useEffect, useState } from 'react';
import { Layout, LayoutContent } from '@astryxdesign/core/Layout';
import { VStack, HStack } from '@astryxdesign/core/Stack';
import { Heading } from '@astryxdesign/core/Heading';
import { Text } from '@astryxdesign/core/Text';
import { Button } from '@astryxdesign/core/Button';
import { Switch } from '@astryxdesign/core/Switch';
import { NumberInput } from '@astryxdesign/core/NumberInput';
import { TextInput } from '@astryxdesign/core/TextInput';
import { RadioList, RadioListItem } from '@astryxdesign/core/RadioList';
import { Divider } from '@astryxdesign/core/Divider';
import { useToast } from '@astryxdesign/core/Toast';
import { Lock } from 'lucide-react';

import PageHeader from '../components/PageHeader.jsx';
import { scheduleText } from '../lib.js';

function parseTimes(text) {
  const out = [];
  for (const part of String(text || '').split(/[,，;；\s]+/).filter(Boolean)) {
    const m = part.match(/^(\d{1,2}):(\d{1,2})$/);
    if (!m) return null;
    const hh = Number(m[1]);
    const mm = Number(m[2]);
    if (hh > 23 || mm > 59) return null;
    const v = `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
    if (!out.includes(v)) out.push(v);
  }
  out.sort();
  return out;
}

export default function SchedulePage({ data, saveConfig, isAdmin, openLogin }) {
  const showToast = useToast();
  const config = data.config;
  const scheduler = data.scheduler || {};
  const quotaInfo = data.quota || {};
  const usage = data.usage || {};

  const [enabled, setEnabled] = useState(true);
  const [mode, setMode] = useState('interval');
  const [hours, setHours] = useState(3);
  const [minutes, setMinutes] = useState(0);
  const [dailyTimes, setDailyTimes] = useState('09:00');
  const [total, setTotal] = useState(100);
  const [warnBelow, setWarnBelow] = useState(10);
  const [stopWhenEmpty, setStopWhenEmpty] = useState(true);
  const [mapKey, setMapKey] = useState('');
  const [mapEnabled, setMapEnabled] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const s = config.schedule || {};
    const q = config.quota || {};
    setEnabled(s.enabled !== false && s.mode !== 'off');
    setMode(s.mode === 'daily' ? 'daily' : 'interval');
    setHours(Math.max(1, Number(s.interval_hours ?? 3) || 3));
    setMinutes(Math.min(59, Math.max(0, Number(s.interval_minutes ?? 0) || 0)));
    setDailyTimes(Array.isArray(s.times) && s.times.length ? s.times.join(', ') : (s.daily_time || '09:00'));
    setTotal(Number(q.total ?? 100));
    setWarnBelow(Number(q.warn_below ?? 10));
    setStopWhenEmpty(q.stop_when_empty !== false);
    setMapKey(config.map_key || '');
    setMapEnabled(config.map_enabled !== false);
  }, [config]);

  async function save() {
    if (!isAdmin) {
      showToast({ body: '当前为只读模式，请先登录管理员', type: 'error' });
      return;
    }
    if (enabled && mode === 'interval' && Number(hours) < 1) {
      showToast({ body: '间隔小时至少为 1', type: 'error' });
      return;
    }
    const parsedTimes = parseTimes(dailyTimes);
    if (enabled && mode === 'daily' && (!parsedTimes || !parsedTimes.length)) {
      showToast({ body: '请填写每天更新时间，格式 HH:MM，多个用逗号分隔，如 03:00, 09:00, 18:00', type: 'error' });
      return;
    }
    const times = parsedTimes && parsedTimes.length
      ? parsedTimes
      : (Array.isArray((config.schedule || {}).times) ? config.schedule.times : []);
    const next = JSON.parse(JSON.stringify(config));
    next.schedule = {
      enabled,
      mode: enabled ? mode : 'off',
      daily_time: times[0] || (config.schedule || {}).daily_time || '09:00',
      times,
      interval_hours: Number(hours) || 0,
      interval_minutes: Number(minutes) || 0,
    };
    next.quota = {
      ...(next.quota || {}),
      total: Number(total) || 0,
      warn_below: Number(warnBelow) || 0,
      stop_when_empty: stopWhenEmpty,
    };
    next.map_key = String(mapKey || '').trim();
    next.map_enabled = !!mapEnabled;
    setSaving(true);
    try {
      await saveConfig(next);
      showToast({ body: '设置已保存', type: 'info' });
    } catch (e) {
      showToast({ body: '保存失败：' + e.message, type: 'error' });
    }
    setSaving(false);
  }

  const remain = quotaInfo.remaining == null ? '未设置' : `${quotaInfo.remaining} / ${quotaInfo.total}`;

  return (
    <Layout
      height="fill"
      contentWidth={860}
      content={
        <LayoutContent padding={6}>
          <VStack gap={6}>
            <PageHeader
              title="自动更新与设置"
              subtitle={`当前策略：${scheduleText(config.schedule)} · 下次 ${scheduler.next_run || '未排期'}${isAdmin ? '' : ' · 只读模式'}`}
              actions={
                isAdmin ? (
                  <Button variant="primary" label="保存设置" isLoading={saving} onClick={save} />
                ) : (
                  <Button variant="primary" label="管理员登录" icon={<Lock size={15} />} onClick={openLogin} />
                )
              }
            />

            <VStack gap={3}>
              <Heading level={2}>自动更新</Heading>
              <Switch
                label="开启自动更新"
                description="由本地服务定时抓取所有启用单号，网页无需保持打开"
                value={enabled}
                onChange={setEnabled}
                isDisabled={!isAdmin}
              />
              <VStack gap={2} paddingBlockStart={1}>
                <RadioList
                  label="更新方式"
                  orientation="horizontal"
                  value={mode}
                  onChange={(v) => setMode(v || 'interval')}
                  isDisabled={!isAdmin || !enabled}>
                  <RadioListItem value="interval" label="按周期间隔" />
                  <RadioListItem value="daily" label="每天固定时刻（可多个）" />
                </RadioList>
                {mode === 'interval' ? (
                  <VStack gap={1}>
                    <HStack gap={3} vAlign="end">
                      <VStack width={150}>
                        <NumberInput
                          label="间隔小时（1-24）"
                          value={hours}
                          onChange={(v) => setHours(v ?? 1)}
                          min={1}
                          max={24}
                          isDisabled={!isAdmin || !enabled}
                        />
                      </VStack>
                      <VStack width={170}>
                        <NumberInput
                          label="每小时第几分（0-59）"
                          value={minutes}
                          onChange={(v) => setMinutes(v ?? 0)}
                          min={0}
                          max={59}
                          isDisabled={!isAdmin || !enabled}
                        />
                      </VStack>
                    </HStack>
                    <Text type="supporting" color="secondary">
                      按自然整点对齐，从 00:{String(minutes).padStart(2, '0')} 起每 {hours} 小时触发一次；如间隔 6 小时、第 0 分 → 每天 00:00、06:00、12:00、18:00。手动更新不会改变排期。
                    </Text>
                  </VStack>
                ) : (
                  <VStack width={380} gap={1}>
                    <TextInput
                      label="每天更新时间（可多个，逗号分隔）"
                      value={dailyTimes}
                      onChange={(v) => setDailyTimes(v || '')}
                      placeholder="03:00, 09:00, 18:00"
                      isDisabled={!isAdmin || !enabled}
                    />
                    <Text type="supporting" color="secondary">
                      24 小时制 HH:MM，多个时刻用逗号分隔，每天按这些时刻自动更新；如 03:00、09:00、18:00。
                    </Text>
                  </VStack>
                )}
              </VStack>
              <VStack gap={0.5}>
                <Text type="supporting" color="secondary">
                  上次更新：{scheduler.last_run || '—'}
                </Text>
                <Text type="supporting" color="secondary">
                  下次自动更新：{scheduler.next_run || '未排期'}
                </Text>
              </VStack>
            </VStack>

            <Divider />

            <VStack gap={3}>
              <Heading level={2}>查询配额</Heading>
              <HStack gap={3} vAlign="end" wrap="wrap">
                <VStack width={180}>
                  <NumberInput
                    label="账户总配额（次）"
                    value={total}
                    onChange={(v) => setTotal(v ?? 0)}
                    min={0}
                    isDisabled={!isAdmin}
                  />
                </VStack>
                <VStack width={180}>
                  <NumberInput
                    label="低额度提醒阈值"
                    value={warnBelow}
                    onChange={(v) => setWarnBelow(v ?? 0)}
                    min={0}
                    isDisabled={!isAdmin}
                  />
                </VStack>
              </HStack>
              <Switch
                label="Key 配额用完自动暂停抓取"
                description="仍会先尝试免 Key 免费额度；免 Key 也失败时退避到次日 00:10"
                value={stopWhenEmpty}
                onChange={setStopWhenEmpty}
                isDisabled={!isAdmin}
              />
              <VStack gap={0.5}>
                <Text type="supporting" color="secondary">
                  剩余 Key 配额（估算）：{remain} · 今日免 Key {usage.today_free || 0} 次 · 今日 Key {usage.today_paid || 0} 次
                </Text>
                <Text type="supporting" color="secondary">
                  估算口径：账户总配额 − 本地累计 Key 成功调用；实际余量以快递100 控制台为准
                </Text>
              </VStack>
            </VStack>

            <Divider />

            <VStack gap={3}>
              <Heading level={2}>地图底图</Heading>
              <HStack gap={4} vAlign="end" wrap="wrap">
                <VStack width={400}>
                  <TextInput
                    label="腾讯位置服务 Key（JavaScript API GL）"
                    value={mapKey}
                    onChange={(v) => setMapKey(v || '')}
                    placeholder="留空则使用预览环境代理 / 轨迹示意图"
                    isDisabled={!isAdmin}
                  />
                </VStack>
                <Switch
                  label="启用地图底图"
                  description={mapEnabled ? '开启：轨迹地图加载腾讯地图真实底图' : '已关闭：改用离线轨迹示意图，Key 仍保留'}
                  value={mapEnabled}
                  onChange={setMapEnabled}
                  isDisabled={!isAdmin}
                />
              </HStack>
              <VStack gap={1}>
                <Text type="supporting" color="secondary">
                  开启且填了 Key 时，轨迹地图用腾讯地图真实底图（道路、地名、水系）叠加标点与路线；关闭后即使填了 Key
                  也不加载底图，直接退化为离线轨迹示意图。留空 Key 且开启时，在 WorkBuddy 预览里走内置代理，普通浏览器里退化为示意图。
                </Text>
                <Text type="supporting" color="secondary">
                  申请入口：lbs.qq.com 控制台 →「应用管理」创建应用 →「添加 Key」勾选 WebServiceAPI 与 JavaScript
                  API GL，域名白名单按需填写（本机使用可留空或填 127.0.0.1）。保存后刷新概览页生效。
                </Text>
              </VStack>
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
