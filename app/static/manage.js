// 第 9 週 9-6：前端用 fetch 呼叫 RESTful API
// 同一個網址 /events/{id}，換 method 就是不同的動作
// 第 12 週：查詢（GET /events）公開，用 fetch；新增、修改、刪除、上傳要登入，改用 auth.js 的 authFetch

const msg = (html, type = "info") =>
  (document.getElementById("msg").innerHTML = `<div class="alert alert-${type}">${html}</div>`);

// 依狀態碼顯示訊息：422 的 detail 是 list，其他是字串
async function showError(res) {
  msg(await errorText(res), "danger");
  if (res.status === 401) showLogin();            // 第 12 週：沒登入或過期 → 請他重新登入
}

// ---------- 第 12 週：登入 ----------
function showLogin() {
  document.getElementById("login-box").classList.remove("d-none");
  document.getElementById("user-bar").classList.add("d-none");
}

async function refreshUser() {
  const me = await whoami();
  if (!me) { showLogin(); return; }
  document.getElementById("login-box").classList.add("d-none");
  const bar = document.getElementById("user-bar");
  const warn = me.role === "student" ? "（學生帳號：操作會被拒絕 403）" : "";
  bar.innerHTML = `<span>已登入：<b>${esc(me.display_name)}</b>（${esc(me.role)}）${warn}</span>
    <button class="btn btn-sm btn-outline-secondary" onclick="logout()">登出</button>`;
  bar.classList.remove("d-none");
}

async function doLogin(ev) {
  ev.preventDefault();
  const box = document.getElementById("login-msg");
  try {
    await login(document.getElementById("username").value, document.getElementById("password").value);
    box.textContent = "";
    ev.target.reset();
    refreshUser();
  } catch (e) {
    box.innerHTML = `<span class="text-danger">${esc(e.message)}</span>`;
  }
}

async function loadEvents() {                                   // GET：查詢
  const res = await fetch("/events?limit=50");
  const events = await res.json();
  document.getElementById("rows").innerHTML = events.map((e) => `
    <tr>
      <td class="d-none d-md-table-cell">${e.id}</td>
      <td class="d-none d-md-table-cell">${e.poster_url ? `<img src="${e.poster_url}?t=${Date.now()}" height="48" alt="海報"> <button class="btn btn-sm btn-link text-danger" onclick="deletePoster(${e.id})">刪海報</button>` : "—"}</td>
      <td>${esc(e.title)}</td><td>${e.date}</td>
      <td>${e.registered} / ${e.capacity}</td>
      <td>
        <button class="btn btn-sm btn-outline-primary" title="PATCH /events/${e.id}" onclick="changeCapacity(${e.id}, ${e.capacity})">改名額</button>
        <button class="btn btn-sm btn-outline-danger" title="DELETE /events/${e.id}" onclick="deleteEvent(${e.id})">刪除</button>
      </td>
    </tr>`).join("");
  // 第 11 週：上傳海報的下拉選單
  document.getElementById("poster-event").innerHTML =
    events.map((e) => `<option value="${e.id}">${e.id}. ${esc(e.title)}</option>`).join("");
}

async function submitNewEvent(ev) {   // POST：新增（不要取名 createEvent：會撞到 document.createEvent）
  ev.preventDefault();
  const res = await authFetch("/events", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      title: document.getElementById("title").value,
      date: document.getElementById("date").value,
      location: document.getElementById("location").value,
      capacity: Number(document.getElementById("capacity").value),
    }),
  });
  if (res.status === 201) {
    msg(`新增成功，新活動的網址是 ${res.headers.get("Location")}`, "success");
    ev.target.reset();
    loadEvents();
  } else {
    showError(res);
  }
}

async function changeCapacity(id, old) {                        // PATCH：部分更新
  const value = prompt("新的名額", old);
  if (value === null) return;
  const res = await authFetch(`/events/${id}`, {
    method: "PATCH",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({capacity: Number(value)}),             // 只送要改的欄位
  });
  if (res.ok) { msg("名額已更新", "success"); loadEvents(); } else { showError(res); }
}

async function deleteEvent(id) {                                // DELETE：刪除
  if (!confirm(`確定刪除活動 #${id}？這個活動的報名資料也會一起刪掉，不能復原。`)) return;
  const res = await authFetch(`/events/${id}`, {method: "DELETE"});
  if (res.status === 204) { msg("已刪除", "success"); loadEvents(); }   // 204 沒有 body，不能 res.json()
  else { showError(res); }
}

loadEvents();
refreshUser();

// ---------- 第 11 週：上傳活動海報 ----------
const MAX_MB = 2;
const posterMsg = (html, type = "info") =>
  (document.getElementById("poster-msg").innerHTML = `<div class="alert alert-${type} mb-0">${html}</div>`);

function previewPoster(input) {                 // 選好檔案先在瀏覽器預覽，還沒上傳
  const img = document.getElementById("poster-preview");
  const file = input.files[0];
  if (!file) { img.classList.add("d-none"); return; }
  img.src = URL.createObjectURL(file);
  img.classList.remove("d-none");
  if (file.size > MAX_MB * 1024 * 1024) {       // 前端先提醒（使用者體驗），後端還是會檢查（安全）
    posterMsg(`檔案 ${(file.size / 1024 / 1024).toFixed(1)} MB，超過 ${MAX_MB} MB，請先壓縮`, "warning");
  } else {
    posterMsg(`${file.name}｜${file.type || "未知型別"}｜${(file.size / 1024).toFixed(0)} KB`);
  }
}

async function uploadPoster(ev) {
  ev.preventDefault();
  const id = document.getElementById("poster-event").value;
  const file = document.getElementById("poster-file").files[0];
  if (!file) { posterMsg("請先選擇檔案", "warning"); return; }

  const fd = new FormData();
  fd.append("file", file);                      // "file" 要和後端參數名稱一樣
  // 注意：不要自己設 Content-Type！瀏覽器會自動加上 multipart/form-data; boundary=...
  const res = await authFetch(`/events/${id}/poster`, { method: "PUT", body: fd });
  const data = await res.json();
  if (res.ok) {                                 // 201 第一次上傳、200 換海報
    posterMsg(`上傳成功（${res.status}）：${data.original_name}，${(data.size / 1024).toFixed(0)} KB，伺服器判斷是 ${data.content_type}`, "success");
    ev.target.reset();
    document.getElementById("poster-preview").classList.add("d-none");
    loadEvents();
  } else {                                      // 401 沒登入、403 不是幹部、413 太大、415 型別不對、404 沒有活動、422 沒選檔案
    const text = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("、") : data.detail;
    posterMsg(`${esc(text)}（${res.status}）`, "danger");
    if (res.status === 401) showLogin();
  }
}

async function deletePoster(id) {
  if (!confirm(`確定刪除活動 #${id} 的海報？`)) return;
  const res = await authFetch(`/events/${id}/poster`, { method: "DELETE" });
  if (res.status === 204) { msg("海報已刪除", "success"); loadEvents(); } else { showError(res); }
}
