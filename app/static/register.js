// 前端用 fetch 呼叫報名 API（第 6 週 6-6）
// 第 11 週：先用瀏覽器內建的檢查（Constraint Validation API），再把後端 422 的錯誤放到對應欄位下面
// 第 15 週改版：選活動後表單才能填、自動捲過去；成功訊息的姓名先跳脫（避免 XSS）

const form = document.getElementById("reg-form");

// 顯示文字時一律跳脫，避免把使用者輸入的 <script> 當成 HTML
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function selectEvent(eventId, title) {
  document.getElementById("event-id").value = eventId;
  document.getElementById("form-title").textContent = "② 報名：" + title;
  document.getElementById("form-hint").textContent = "填好學號和姓名，按「送出報名」";
  document.getElementById("result").innerHTML = "";
  form.querySelectorAll("input, button").forEach((el) => (el.disabled = false));
  document.querySelectorAll(".event-card").forEach((c) => c.classList.toggle("selected", c.id === "card-" + eventId));
  form.scrollIntoView({ behavior: "smooth", block: "center" });
  document.getElementById("student-id").focus({ preventScroll: true });
}

// 「我要報名」按鈕：活動編號和名稱放在 data-id、data-title
document.querySelectorAll(".pick-event").forEach((btn) =>
  btn.addEventListener("click", () => selectEvent(btn.dataset.id, btn.dataset.title)));

// 在某個欄位下面顯示錯誤（Bootstrap：is-invalid＋invalid-feedback）
function showFieldError(form, field, text) {
  const input = form.querySelector(`[name="${field}"]`);
  const box = form.querySelector(`.invalid-feedback[data-for="${field}"]`);
  if (!input || !box) return false;
  input.classList.add("is-invalid");
  box.textContent = text;
  return true;
}

function clearErrors(form) {
  form.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
}

const HINT = { student_id: "學號是 9 碼數字", name: "請填姓名（1～20 個字）" };

async function register(e) {
  e.preventDefault();                       // 不要讓表單整頁重新載入
  const box = document.getElementById("result");
  clearErrors(form);
  box.innerHTML = "";

  const eventId = document.getElementById("event-id").value;
  if (!eventId) {
    box.innerHTML = '<div class="alert alert-warning">請先在上方點「我要報名」</div>';
    return;
  }

  // 1. 前端檢查：required、pattern、maxlength 都寫在 HTML 上，這裡只是問瀏覽器「合不合格」
  let ok = true;
  for (const input of form.querySelectorAll("input[name]")) {
    if (!input.checkValidity()) {
      showFieldError(form, input.name, HINT[input.name] || input.validationMessage);
      ok = false;
    }
  }
  if (!ok) return;                          // 前端擋下來，就不用浪費一次請求

  // 2. 送到後端：FormData 讀出表單欄位，再轉成 JSON
  const btn = document.getElementById("submit-btn");
  btn.disabled = true;                      // 防止連按兩次送出兩筆
  const data = Object.fromEntries(new FormData(form));
  const res = await fetch(`/events/${eventId}/registrations`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ student_id: data.student_id, name: data.name }),
  });
  const body = await res.json();
  btn.disabled = false;

  if (res.ok) {                             // 狀態碼是 2xx
    box.innerHTML = `<div class="alert alert-success mb-0">🎉 報名成功！${esc(body.name)}，你的報名編號是 <b>${body.id}</b>。
      想看或取消報名，到上面的「我的報名」。</div>`;
    const count = document.getElementById("count-" + eventId);
    count.textContent = Number(count.textContent) + 1;
    const left = document.getElementById("left-" + eventId);
    if (left) left.textContent = Math.max(0, Number(left.textContent) - 1);
    form.reset();
  } else if (res.status === 422) {          // 3. 後端也擋下來：detail 是 list，loc 最後一個是欄位名稱
    body.detail.forEach((d) => {
      const field = d.loc.at(-1);
      if (!showFieldError(form, field, HINT[field] || d.msg)) {
        box.innerHTML += `<div class="alert alert-danger">${esc(field)}：${esc(d.msg)}</div>`;
      }
    });
  } else {                                  // 404、409：detail 是字串
    box.innerHTML = `<div class="alert alert-danger mb-0">${esc(body.detail)}（${res.status}）</div>`;
  }
}
