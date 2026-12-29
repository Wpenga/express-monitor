import { useEffect, useState } from 'react';
import { Dialog, DialogHeader } from '@astryxdesign/core/Dialog';
import { TextInput } from '@astryxdesign/core/TextInput';
import { Button } from '@astryxdesign/core/Button';
import { Banner } from '@astryxdesign/core/Banner';
import { Text } from '@astryxdesign/core/Text';
import { HStack, VStack } from '@astryxdesign/core/Stack';
import { useToast } from '@astryxdesign/core/Toast';

import { api } from '../api.js';

/**
 * 管理员登录 / 账号弹窗：
 * - 未登录：账号 + 密码登录
 * - 已登录：修改密码 + 退出登录
 */
export default function AdminDialog({ open, auth, onClose, onLoggedIn, onLoggedOut }) {
  const showToast = useToast();
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [oldPwd, setOldPwd] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [confirmPwd, setConfirmPwd] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setUsername(auth?.username || 'admin');
    setPassword('');
    setOldPwd('');
    setNewPwd('');
    setConfirmPwd('');
    setError('');
    setBusy(false);
  }, [open, auth]);

  async function login() {
    if (!password) {
      setError('请输入密码');
      return;
    }
    setError('');
    setBusy(true);
    try {
      const d = await api('/api/auth/login', { username: username.trim() || 'admin', password });
      if (!d.ok) throw new Error(d.error || '登录失败');
      onLoggedIn(d);
      onClose();
    } catch (e) {
      setError(e.message || '登录失败');
    }
    setBusy(false);
  }

  async function changePassword() {
    if (!oldPwd || !newPwd) {
      setError('请填写原密码和新密码');
      return;
    }
    if (newPwd.length < 6) {
      setError('新密码至少 6 位');
      return;
    }
    if (newPwd !== confirmPwd) {
      setError('两次输入的新密码不一致');
      return;
    }
    setError('');
    setBusy(true);
    try {
      const d = await api('/api/auth/password', { old_password: oldPwd, new_password: newPwd });
      if (!d.ok) throw new Error(d.error || '修改失败');
      showToast({ body: '管理员密码已修改', type: 'info' });
      setOldPwd('');
      setNewPwd('');
      setConfirmPwd('');
      onClose();
    } catch (e) {
      setError(e.message || '修改失败');
    }
    setBusy(false);
  }

  async function logout() {
    setBusy(true);
    try {
      await api('/api/auth/logout', {});
    } catch {
      /* 本地凭据照常清除 */
    }
    onLoggedOut();
    onClose();
  }

  const loggedIn = !!auth?.logged_in;

  return (
    <Dialog
      isOpen={open}
      onOpenChange={(v) => {
        if (!v && !busy) onClose();
      }}
      width={460}
      purpose="form">
      <VStack gap={4}>
        <DialogHeader
          title={loggedIn ? '管理员账号' : '管理员登录'}
          subtitle={
            loggedIn
              ? `当前已登录：${auth.username || 'admin'}${auth.expires_at ? ` · 会话有效至 ${auth.expires_at}` : ''}`
              : '未登录时为只读模式，仅可查看；登录后才能新增、编辑、删除与修改设置'
          }
          onOpenChange={(v) => {
            if (!v && !busy) onClose();
          }}
        />

        {loggedIn ? (
          <>
            <Text type="supporting" color="secondary">
              修改密码后，其他设备上的管理员会话会失效。
            </Text>
            <TextInput
              label="原密码"
              type="password"
              value={oldPwd}
              onChange={(v) => {
                setOldPwd(v);
                if (error) setError('');
              }}
              placeholder="当前管理员密码"
              hasAutoFocus
              autoComplete="current-password"
            />
            <TextInput
              label="新密码"
              type="password"
              value={newPwd}
              onChange={(v) => {
                setNewPwd(v);
                if (error) setError('');
              }}
              description="至少 6 位"
              autoComplete="new-password"
            />
            <TextInput
              label="确认新密码"
              type="password"
              value={confirmPwd}
              onChange={(v) => {
                setConfirmPwd(v);
                if (error) setError('');
              }}
              autoComplete="new-password"
            />
            {error ? <Banner status="error" title="操作失败" description={error} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="退出登录" variant="ghost" onClick={logout} isDisabled={busy} />
              <Button label="关闭" onClick={onClose} isDisabled={busy} />
              <Button label="修改密码" variant="primary" onClick={changePassword} isLoading={busy} />
            </HStack>
          </>
        ) : (
          <>
            <TextInput
              label="管理员账号"
              value={username}
              onChange={(v) => {
                setUsername(v);
                if (error) setError('');
              }}
              placeholder="admin"
              autoComplete="username"
            />
            <TextInput
              label="密码"
              type="password"
              value={password}
              onChange={(v) => {
                setPassword(v);
                if (error) setError('');
              }}
              placeholder="请输入管理员密码"
              hasAutoFocus
              autoComplete="current-password"
              onEnter={login}
            />
            {error ? <Banner status="error" title="登录失败" description={error} /> : null}
            <HStack gap={2} hAlign="end">
              <Button label="取消" onClick={onClose} isDisabled={busy} />
              <Button label="登录" variant="primary" onClick={login} isLoading={busy} />
            </HStack>
          </>
        )}
      </VStack>
    </Dialog>
  );
}
