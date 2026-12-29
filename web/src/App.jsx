import { useCallback, useEffect, useState } from 'react';
import { AppShell } from '@astryxdesign/core/AppShell';
import { SideNav, SideNavHeading, SideNavItem, SideNavSection, useSideNavCollapse } from '@astryxdesign/core/SideNav';
import { NavIcon } from '@astryxdesign/core/NavIcon';
import { Icon } from '@astryxdesign/core/Icon';
import { Badge } from '@astryxdesign/core/Badge';
import { StatusDot } from '@astryxdesign/core/StatusDot';
import { Text } from '@astryxdesign/core/Text';
import { Heading } from '@astryxdesign/core/Heading';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Stack';
import { useToast } from '@astryxdesign/core/Toast';
import { Bell, Clock3, LayoutDashboard, Lock, LogOut, Package, Truck } from 'lucide-react';

import { api, clearToken, getToken, setToken } from './api.js';
import { scheduleText } from './lib.js';
import AdminDialog from './components/AdminDialog.jsx';
import OverviewPage from './pages/OverviewPage.jsx';
import OrdersPage from './pages/OrdersPage.jsx';
import NotifyPage from './pages/NotifyPage.jsx';
import SchedulePage from './pages/SchedulePage.jsx';

const ROUTES = [
  { id: 'overview', label: '概览 · 大屏', icon: LayoutDashboard },
  { id: 'orders', label: '单号管理', icon: Package },
  { id: 'notify', label: '通知设置', icon: Bell, adminOnly: true },
  { id: 'schedule', label: '自动更新与设置', icon: Clock3, adminOnly: true },
];

/** 侧栏底部：展开时展示完整账号 + 运行状态，收起时只保留图标，避免窄栏文字竖排挤压 */
function SideFooter({ isAdmin, auth, apiOk, sched, nextRun, onOpenAccount, onLogout }) {
  const { isCollapsed } = useSideNavCollapse();
  if (isCollapsed) {
    return (
      <div className="side-footer is-collapsed">
        {isAdmin ? (
          <>
            <Button
              size="sm"
              variant="ghost"
              isIconOnly
              label="管理员账号"
              tooltip={`管理员：${auth.username || 'admin'}（账号 / 改密）`}
              icon={<Lock size={16} />}
              onClick={onOpenAccount}
            />
            <Button
              size="sm"
              variant="ghost"
              isIconOnly
              label="退出登录"
              tooltip="退出登录"
              icon={<LogOut size={16} />}
              onClick={onLogout}
            />
          </>
        ) : null}
        <StatusDot
          variant={apiOk ? 'success' : 'error'}
          label={apiOk ? '本地服务在线' : '本地服务离线'}
        />
      </div>
    );
  }
  return (
    <div className="side-footer">
      {isAdmin ? (
        <SideNavSection title="管理员" isHeaderHidden>
          <VStack gap={1.5} paddingInline={3} paddingBlock={2}>
            <HStack gap={2} vAlign="center">
              <StatusDot variant="success" label="管理员已登录" />
              <Text type="supporting" color="secondary">
                管理员：{auth.username || 'admin'}
              </Text>
            </HStack>
            <HStack gap={1} wrap="wrap">
              <Button size="sm" label="账号 / 改密" onClick={onOpenAccount} />
              <Button size="sm" variant="ghost" label="退出登录" onClick={onLogout} />
            </HStack>
          </VStack>
        </SideNavSection>
      ) : null}
      <SideNavSection title="运行状态" isHeaderHidden>
        <VStack gap={1} paddingInline={3} paddingBlock={2}>
          <HStack gap={2} vAlign="center">
            <StatusDot variant={apiOk ? 'success' : 'error'} label="本地服务状态" />
            <Text type="supporting" color="secondary">
              {apiOk ? '本地服务在线' : '本地服务离线'}
            </Text>
          </HStack>
          <Text type="supporting" color="secondary">
            {sched}
            {nextRun ? ` · 下次 ${nextRun.slice(5, 16)}` : ''}
          </Text>
        </VStack>
      </SideNavSection>
    </div>
  );
}

function parseHash() {
  const h = window.location.hash.replace(/^#\/?/, '');
  return ROUTES.some((r) => r.id === h) ? h : 'overview';
}

export default function App() {
  const [route, setRoute] = useState(parseHash);
  const [data, setData] = useState(null);
  const [apiOk, setApiOk] = useState(true);
  const [auth, setAuth] = useState({ logged_in: false, username: '', expires_at: '' });
  const [accountOpen, setAccountOpen] = useState(false);
  const showToast = useToast();

  const isAdmin = !!auth.logged_in;

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const go = (id) => {
    window.location.hash = '#/' + id;
    setRoute(id);
  };

  const applyPayload = (d) =>
    setData((prev) => ({
      config: d.config ?? prev?.config,
      traces: d.traces ?? prev?.traces,
      usage: d.usage ?? prev?.usage,
      quota: d.quota ?? prev?.quota,
      scheduler: d.scheduler ?? prev?.scheduler,
      rendered_at: d.rendered_at ?? prev?.rendered_at,
    }));

  const reload = useCallback(async () => {
    try {
      const d = await api('/api/state');
      if (!d.ok) throw new Error(d.error || '加载失败');
      applyPayload(d);
      if (d.auth) {
        setAuth(d.auth);
        if (!d.auth.logged_in && getToken()) clearToken();
      }
      setApiOk(true);
      return d;
    } catch (e) {
      setApiOk(false);
      showToast({ body: '无法连接本地服务，请确认已运行 python server.py：' + e.message, type: 'error' });
    }
  }, [showToast]);

  useEffect(() => {
    reload();
  }, [reload]);

  // 写接口返回 401 / 会话过期：清掉失效凭据并弹出登录框
  useEffect(() => {
    const onNeedLogin = () => {
      clearToken();
      setAuth({ logged_in: false, username: '', expires_at: '' });
      setAccountOpen(true);
      reload();
    };
    window.addEventListener('express:need-login', onNeedLogin);
    return () => window.removeEventListener('express:need-login', onNeedLogin);
  }, [reload]);

  const refresh = useCallback(async (numbers, forceKey) => {
    const payload = {};
    if (numbers && numbers.length) payload.numbers = numbers;
    if (forceKey) payload.force_key = true;
    const d = await api('/api/refresh', payload);
    if (!d.ok) throw new Error(d.error || '更新失败');
    applyPayload(d);
    if (d.auth) setAuth(d.auth);
    setApiOk(true);
    return d;
  }, []);

  const saveConfig = useCallback(async (nextCfg, renames) => {
    const body = renames && renames.length ? { config: nextCfg, renames } : { config: nextCfg };
    const d = await api('/api/config', body);
    if (!d.ok) throw new Error(d.error || '保存失败');
    applyPayload(d);
    if (d.auth) setAuth(d.auth);
    setApiOk(true);
    return d;
  }, []);

  const notify = useCallback(async (number) => {
    const d = await api('/api/notify', { number });
    if (!d.ok) throw new Error(d.error || '发送失败');
    return d;
  }, []);

  function handleLoggedIn(d) {
    setToken(d.token);
    setAuth({ logged_in: true, username: d.username || 'admin', expires_at: d.expires_at || '' });
    reload();
    showToast({ body: '管理员已登录，现在可以新增、编辑和修改设置', type: 'info' });
  }

  function handleLoggedOut() {
    clearToken();
    setAuth({ logged_in: false, username: '', expires_at: '' });
    reload();
    showToast({ body: '已退出管理员登录，当前为只读模式', type: 'info' });
  }

  async function logoutDirect() {
    try {
      await api('/api/auth/logout', {});
    } catch {
      /* 本地凭据照常清除 */
    }
    handleLoggedOut();
  }

  const orderCount = data?.config?.orders?.length || 0;
  const nextRun = data?.scheduler?.next_run || '';
  const sched = scheduleText(data?.config?.schedule);
  const visibleRoutes = ROUTES.filter((r) => isAdmin || !r.adminOnly);
  const routeAllowed = visibleRoutes.some((r) => r.id === route);

  let page = null;
  if (!data) {
    page = (
      <VStack padding={8} gap={2}>
        <Text>加载中…</Text>
      </VStack>
    );
  } else if (route === 'overview') {
    page = (
      <OverviewPage
        data={data}
        refresh={refresh}
        reload={reload}
        isAdmin={isAdmin}
        openLogin={() => setAccountOpen(true)}
      />
    );
  } else if (!routeAllowed) {
    page = (
      <VStack padding={8} gap={3} hAlign="center">
        <Heading level={2}>需要管理员登录</Heading>
        <Text color="secondary">该页面仅管理员可见，请先登录管理员。</Text>
        <Button
          variant="primary"
          label="管理员登录"
          icon={<Lock size={15} />}
          onClick={() => setAccountOpen(true)}
        />
      </VStack>
    );
  } else if (route === 'orders') {
    page = (
      <OrdersPage
        data={data}
        refresh={refresh}
        saveConfig={saveConfig}
        notify={notify}
        reload={reload}
        isAdmin={isAdmin}
        openLogin={() => setAccountOpen(true)}
      />
    );
  } else if (route === 'notify') {
    page = (
      <NotifyPage
        data={data}
        saveConfig={saveConfig}
        isAdmin={isAdmin}
        openLogin={() => setAccountOpen(true)}
      />
    );
  } else {
    page = (
      <SchedulePage
        data={data}
        saveConfig={saveConfig}
        isAdmin={isAdmin}
        openLogin={() => setAccountOpen(true)}
      />
    );
  }

  return (
    <>
      <AppShell
        contentPadding={0}
        sideNav={
          <SideNav
            collapsible
            resizable={{ defaultWidth: 248, minWidth: 200, maxWidth: 340 }}
            header={
              <SideNavHeading
                heading="快递监控"
                subheading="kuaidi100"
                icon={<NavIcon icon={<Icon icon={Truck} size="sm" />} />}
                headingHref="#/overview"
              />
            }
            footer={
              <SideFooter
                isAdmin={isAdmin}
                auth={auth}
                apiOk={apiOk}
                sched={sched}
                nextRun={nextRun}
                onOpenAccount={() => setAccountOpen(true)}
                onLogout={logoutDirect}
              />
            }>
            <SideNavSection title="监控">
              {visibleRoutes.map((r) => (
                <SideNavItem
                  key={r.id}
                  label={r.label}
                  icon={r.icon}
                  isSelected={route === r.id}
                  onClick={() => go(r.id)}
                  endContent={
                    r.id === 'orders' && orderCount ? (
                      <Badge variant="neutral" label={String(orderCount)} />
                    ) : undefined
                  }
                />
              ))}
            </SideNavSection>
          </SideNav>
        }>
        {page}
      </AppShell>
      <AdminDialog
        open={accountOpen}
        auth={auth}
        onClose={() => setAccountOpen(false)}
        onLoggedIn={handleLoggedIn}
        onLoggedOut={handleLoggedOut}
      />
    </>
  );
}
