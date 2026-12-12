// 第 12 週：前端的登入工具（manage.html、me.html 共用）
// 流程：表單送帳密到 /auth/token → 拿到 access_token → 之後每個請求加上 Authorization: Bearer <token>
//
// token 存在 sessionStorage：關掉分頁就消失。教學版選擇簡單的做法；
// 缺點是網頁若有 XSS 漏洞，壞人的程式也讀得到它（簡報 12-5 比較 Cookie 的做法）

const TOKEN_KEY = "club_token";

function getToken() { return sessionStorage.getItem(TOKEN_KEY); }
function setToken(t) { sessionStorage.setItem(TOKEN_KEY, t); }
function logout() { sessionStorage.removeItem(TOKEN_KEY); location.reload(); }

// 登入：OAuth2 規定用「表單格式」送，不是 JSON（URLSearchParams 會變成 username=...&password=...）
async function login(username, password) {
  const res = await fetch("/auth/token", {
    method: "POST",
    body: new URLSearchParams({ username, password }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(`${data.detail}（${res.status}）`);
  setToken(data.access_token);
  return data;
}

// 帶著 token 呼叫 API；401 代表沒登入或過期 → 清掉 token
async function authFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) sessionStorage.removeItem(TOKEN_KEY);
  return res;
}

// 我是誰？沒登入回 null
async function whoami() {
  if (!getToken()) return null;
  const res = await authFetch("/users/me");
  return res.ok ? res.json() : null;
}

// 把錯誤回應轉成一句話：422 的 detail 是 list，其他是字串
async function errorText(res) {
  let data = {};
  try { data = await res.json(); } catch { /* 沒有本文 */ }
  const text = Array.isArray(data.detail)
    ? data.detail.map((d) => `${d.loc.at(-1)}：${d.msg.replace(/^Value error, /, "")}`).join("<br>")
    : (data.detail || res.statusText);
  return `${text}（${res.status}）`;
}

// 顯示文字時一律跳脫，避免把使用者輸入的 <script> 當成 HTML（XSS）
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
