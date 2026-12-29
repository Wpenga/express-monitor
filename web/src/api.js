// 与 server.py 同源（生产 8767 托管；开发 5173 由 vite proxy 转发）
const TOKEN_KEY = 'express_admin_token';

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* 隐私模式忽略 */
  }
}

export function clearToken() {
  setToken('');
}

function needLoginError(message) {
  const err = new Error(message || '请先登录管理员');
  err.needLogin = true;
  window.dispatchEvent(new CustomEvent('express:need-login'));
  return err;
}

export async function api(path, body) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let opt;
  if (body === undefined) {
    opt = { method: 'GET', headers, cache: 'no-store' };
  } else {
    headers['Content-Type'] = 'application/json';
    opt = { method: 'POST', headers, body: JSON.stringify(body) };
  }
  const r = await fetch(path, opt);
  let data = null;
  try {
    data = await r.json();
  } catch {
    data = null;
  }
  if (r.status === 401 || data?.need_login) {
    throw needLoginError(data?.error);
  }
  if (!r.ok) throw new Error(data?.error || `HTTP ${r.status}`);
  if (!data) throw new Error('服务返回格式异常');
  return data;
}
