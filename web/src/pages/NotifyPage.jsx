import { useEffect, useState } from 'react';
import { Layout, LayoutContent } from '@astryxdesign/core/Layout';
import { VStack, HStack, StackItem } from '@astryxdesign/core/Stack';
import { Heading } from '@astryxdesign/core/Heading';
import { Text } from '@astryxdesign/core/Text';
import { Button } from '@astryxdesign/core/Button';
import { TextInput } from '@astryxdesign/core/TextInput';
import { TextArea } from '@astryxdesign/core/TextArea';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Divider } from '@astryxdesign/core/Divider';
import { useToast } from '@astryxdesign/core/Toast';
import { Lock, Plus } from 'lucide-react';

import PageHeader from '../components/PageHeader.jsx';
import { api } from '../api.js';
import { DEFAULT_TEMPLATE, TEMPLATE_VARS } from '../lib.js';

const COND_KEYS = ['on_change', 'on_delivering', 'on_signed'];
const COND_LABELS = {
  on_change: '轨迹变化',
  on_delivering: '到派送阶段',
  on_signed: '到已签收阶段',
};

function normCond(cond, fallback) {
  const base = fallback || {};
  const src = cond && typeof cond === 'object' ? cond : {};
  const out = {};
  for (const k of COND_KEYS) out[k] = !!(k in src ? src[k] : base[k]);
  return out;
}

function condSummary(c) {
  const arr = COND_KEYS.filter((k) => c && c[k]).map((k) => COND_LABELS[k]);
  return arr.length ? arr.join(' / ') : '不自动通知';
}

export default function NotifyPage({ data, saveConfig, isAdmin, openLogin }) {
  const showToast = useToast();
  const config = data.config;
  const [hooks, setHooks] = useState([]);
  const [template, setTemplate] = useState('');
  const [preview, setPreview] = useState('');
  const [testing, setTesting] = useState(-1);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const globalCond = config.notify_conditions || {};
    setHooks(
      (config.webhooks || []).map((w) => ({
        ...w,
        conditions: normCond(w.conditions, globalCond),
      })),
    );
    setTemplate(config.notify_template || DEFAULT_TEMPLATE);
    setPreview('');
  }, [config]);

  function updateHook(i, patch) {
    setHooks((list) => list.map((h, idx) => (idx === i ? { ...h, ...patch } : h)));
  }

  function updateHookCond(i, key, value) {
    setHooks((list) =>
      list.map((h, idx) =>
        idx === i
          ? { ...h, conditions: { ...normCond(h.conditions, config.notify_conditions), [key]: value } }
          : h,
      ),
    );
  }

  function addHook() {
    const fallback = config.notify_conditions || {};
    const cond = hooks.length
      ? normCond(hooks[0].conditions, fallback)
      : normCond(null, fallback);
    setHooks((list) => [...list, { id: '', name: '', url: '', conditions: cond }]);
  }

  function removeHook(i) {
    setHooks((list) => list.filter((_, idx) => idx !== i));
  }

  async function testHook(h, i) {
    if (!/^https?:\/\//.test((h.url || '').trim())) {
      showToast({ body: '请先填写有效的 Webhook 地址（http/https 开头）', type: 'error' });
      return;
    }
    setTesting(i);
    try {
      const d = await api('/api/webhook/test', { url: h.url.trim(), name: h.name || '' });
      if (!d.ok) throw new Error(d.error || '发送失败');
      showToast({ body: `测试消息已发送到「${h.name || '未命名'}」`, type: 'info' });
    } catch (e) {
      showToast({ body: '测试失败：' + e.message, type: 'error' });
    }
    setTesting(-1);
  }

  async function doPreview() {
    try {
      const first = (config.orders || [])[0];
      const d = await api('/api/notify/preview', { template, number: first?.number || '' });
      if (!d.ok) throw new Error(d.error || '预览失败');
      setPreview(d.content);
    } catch (e) {
      showToast({ body: '预览失败：' + e.message, type: 'error' });
    }
  }

  async function save() {
    if (!isAdmin) {
      showToast({ body: '当前为只读模式，请先登录管理员', type: 'error' });
      return;
    }
    for (const h of hooks) {
      const u = (h.url || '').trim();
      if (u && !/^https?:\/\//.test(u)) {
        showToast({ body: `Webhook「${h.name || '未命名'}」地址需以 http:// 或 https:// 开头`, type: 'error' });
        return;
      }
    }
    const next = JSON.parse(JSON.stringify(config));
    next.webhooks = hooks
      .filter((h) => (h.url || '').trim())
      .map((h, i) => ({
        id: h.id || `wh_${Date.now().toString(36)}${i}`,
        name: (h.name || '').trim() || '未命名通知群',
        url: h.url.trim(),
        conditions: normCond(h.conditions, config.notify_conditions),
      }));
    // 兼容旧字段：全局 notify_conditions 不再作为主配置，仅保留原值
    next.notify_on_change = !!(next.notify_conditions && next.notify_conditions.on_change);
    next.notify_template = template.trim() || DEFAULT_TEMPLATE;
    setSaving(true);
    try {
      await saveConfig(next);
      showToast({ body: '通知设置已保存', type: 'info' });
    } catch (e) {
      showToast({ body: '保存失败：' + e.message, type: 'error' });
    }
    setSaving(false);
  }

  return (
    <Layout
      height="fill"
      contentWidth={980}
      content={
        <LayoutContent padding={6}>
          <VStack gap={6}>
            <PageHeader
              title="通知设置"
              subtitle={`${hooks.length} 个 Webhook · 每个群可单独设置触发条件${isAdmin ? '' : ' · 只读模式'}`}
              actions={
                isAdmin ? (
                  <Button variant="primary" label="保存设置" isLoading={saving} onClick={save} />
                ) : (
                  <Button variant="primary" label="管理员登录" icon={<Lock size={15} />} onClick={openLogin} />
                )
              }
            />

            <VStack gap={3}>
              <Heading level={2}>Webhook 通知群</Heading>
              <Text type="supporting" color="secondary">
                每个通知群可独立勾选触发条件（可多选，满足任一即推送）；派送 / 签收阶段按「单号 + 该群」各只通知一次。
              </Text>
              {hooks.length ? (
                hooks.map((h, i) => (
                  <VStack key={h.id || `new-${i}`} gap={2} className="webhook-card">
                    <HStack gap={2} vAlign="end" wrap="wrap">
                      <VStack width={190}>
                        <TextInput
                          label="名称"
                          isLabelHidden={i > 0}
                          value={h.name || ''}
                          onChange={(v) => updateHook(i, { name: v })}
                          placeholder="测试通知群"
                          isDisabled={!isAdmin}
                        />
                      </VStack>
                      <StackItem size="fill">
                        <TextInput
                          label="Webhook 地址"
                          isLabelHidden={i > 0}
                          value={h.url || ''}
                          onChange={(v) => updateHook(i, { url: v })}
                          placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
                          isDisabled={!isAdmin}
                        />
                      </StackItem>
                      <Button
                        label="测试"
                        isLoading={testing === i}
                        isDisabled={!isAdmin}
                        tooltip={isAdmin ? undefined : '请先登录管理员'}
                        onClick={() => testHook(h, i)}
                      />
                      <Button
                        label="删除"
                        variant="ghost"
                        isDisabled={!isAdmin}
                        onClick={() => removeHook(i)}
                      />
                    </HStack>
                    <HStack gap={4} vAlign="center" wrap="wrap" className="wh-conds">
                      <Text type="supporting" color="secondary">
                        该群触发条件：{condSummary(h.conditions)}
                      </Text>
                      {COND_KEYS.map((k) => (
                        <CheckboxInput
                          key={k}
                          label={COND_LABELS[k]}
                          value={!!h.conditions?.[k]}
                          isDisabled={!isAdmin}
                          onChange={(v) => updateHookCond(i, k, v)}
                        />
                      ))}
                    </HStack>
                  </VStack>
                ))
              ) : (
                <Text type="supporting" color="secondary">
                  还没有 Webhook，点击下方按钮添加
                </Text>
              )}
              <HStack>
                <Button
                  label="新增 Webhook"
                  icon={<Plus size={15} />}
                  isDisabled={!isAdmin}
                  tooltip={isAdmin ? undefined : '请先登录管理员'}
                  onClick={addHook}
                />
              </HStack>
            </VStack>

            <Divider />

            <VStack gap={3}>
              <Heading level={2}>通知模板</Heading>
              <TextArea
                label="企业微信 Markdown 模板"
                value={template}
                onChange={setTemplate}
                rows={11}
                controlClassName="tpl-area"
                isDisabled={!isAdmin}
              />
              <Text type="supporting" color="secondary" className="var-list">
                可用变量：{TEMPLATE_VARS.join('  ')}
              </Text>
              <HStack gap={2} wrap="wrap">
                <Button label="预览效果" onClick={doPreview} />
                <Button
                  label="恢复默认模板"
                  variant="ghost"
                  isDisabled={!isAdmin}
                  onClick={() => {
                    setTemplate(DEFAULT_TEMPLATE);
                    setPreview('');
                  }}
                />
              </HStack>
              {preview ? (
                <VStack gap={2}>
                  <Heading level={3}>预览</Heading>
                  <pre className="preview-box">{preview}</pre>
                </VStack>
              ) : null}
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
