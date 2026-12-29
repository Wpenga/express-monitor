import { useEffect, useState } from 'react';
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog';
import { TextInput } from '@astryxdesign/core/TextInput';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { Button } from '@astryxdesign/core/Button';
import { Banner } from '@astryxdesign/core/Banner';
import { Text } from '@astryxdesign/core/Text';
import { HStack, VStack } from '@astryxdesign/core/Stack';

/** 新增 / 编辑快递单号弹窗：新增保存后抓取一次；编辑只保存、不抓取 */
export default function OrderDialog({ open, order, config, onClose, onSave }) {
  const [number, setNumber] = useState('');
  const [phone, setPhone] = useState('');
  const [note, setNote] = useState('');
  const [picked, setPicked] = useState([]);
  const [enabled, setEnabled] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setNumber(order?.number || '');
    setPhone(order?.phone || config.default_phone || '');
    setNote(order?.note || '');
    setPicked(order ? order.webhook_ids || [] : (config.webhooks || []).map((w) => w.id));
    setEnabled(order ? order.enabled !== false : true);
    setError('');
    setBusy(false);
  }, [open, order, config]);

  const isEdit = !!order;
  const webhooks = config.webhooks || [];

  async function submit() {
    const num = number.trim();
    if (!num) {
      setError('请填写快递单号');
      return;
    }
    if (isEdit && num !== order.number && (config.orders || []).some((o) => o.number === num)) {
      setError(`单号 ${num} 已存在`);
      return;
    }
    const next = JSON.parse(JSON.stringify(config));
    const item = {
      number: num,
      company: order?.company || 'shunfeng',
      phone: phone.trim() || config.default_phone || '',
      note: note.trim(),
      webhook_ids: picked,
      enabled,
    };
    const idx = isEdit ? next.orders.findIndex((o) => o.number === order.number) : -1;
    if (idx >= 0) next.orders[idx] = item;
    else next.orders.push(item);
    const renames = isEdit && num !== order.number ? [{ from: order.number, to: num }] : null;
    setError('');
    setBusy(true);
    try {
      await onSave(next, renames, num, { refresh: !isEdit });
      onClose();
    } catch (e) {
      setError(e.message || '保存失败');
      setBusy(false);
    }
  }

  return (
    <Dialog
      isOpen={open}
      onOpenChange={(v) => {
        if (!v && !busy) onClose();
      }}
      width={540}
      purpose="form">
      <VStack gap={4}>
        <DialogHeader
          title={isEdit ? '编辑快递单号' : '新增快递单号'}
          onOpenChange={(v) => {
            if (!v && !busy) onClose();
          }}
        />
        <TextInput
          label="快递单号"
          value={number}
          onChange={(v) => {
            setNumber(v);
            if (error) setError('');
          }}
          hasAutoFocus
          placeholder="SF0000000000000"
        />
        <TextInput
          label="手机尾号"
          value={phone}
          onChange={setPhone}
          description="顺丰必填：收/寄件人手机号后四位"
          placeholder={config.default_phone || '手机后四位'}
        />
        <TextInput label="备注" value={note} onChange={setNote} placeholder="例如：S318 设备寄回" />
        <VStack gap={1.5}>
          <Text type="label" weight="semibold">
            通知群
          </Text>
          {webhooks.length ? (
            webhooks.map((w) => (
              <CheckboxInput
                key={w.id}
                label={w.name || '未命名'}
                value={picked.includes(w.id)}
                onChange={(checked) =>
                  setPicked((p) => (checked ? [...p, w.id] : p.filter((x) => x !== w.id)))
                }
              />
            ))
          ) : (
            <Text type="supporting" color="secondary">
              尚未配置通知群，可先到「通知设置」添加
            </Text>
          )}
        </VStack>
        <CheckboxInput label="启用自动更新" value={enabled} onChange={setEnabled} />
        {error ? <Banner status="error" title="保存失败" description={error} /> : null}
        <HStack gap={2} hAlign="end">
          <Button label="取消" onClick={onClose} isDisabled={busy} />
          <Button
            label={isEdit ? '保存' : '保存并抓取'}
            variant="primary"
            onClick={submit}
            isLoading={busy}
          />
        </HStack>
      </VStack>
    </Dialog>
  );
}
