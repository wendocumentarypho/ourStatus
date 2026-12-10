"use strict";

const byId = id => document.getElementById(id);
const statusCatalog = {
  available: { label: "有空", icon: "☕︎" },
  studying: { label: "学习中", icon: "📖︎" },
  busy: { label: "忙碌", icon: "💻︎" },
  resting: { label: "休息中", icon: "☾" },
  chat: { label: "想聊天", icon: "💬︎" },
  unknown: { label: "未设置", icon: "○" },
};
const cards = Object.fromEntries(["partner", "me"].map(id => {
  const card = byId(id);
  const fields = ["avatar", "timestamp", "state", "state-label", "state-icon", "note", "expiry", "end-time", "remaining"];
  return [id, { name: card.querySelector("h2"), ...Object.fromEntries(
    fields.map(field => [field, card.querySelector(`.${field}`)])
  ) }];
}));
const clock = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
const calendar = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric" });
const wheels = [
  ["小时", "时", 23], ["分钟", "分", 59], ["秒", "秒", 59],
].map(([label, unit, max]) => new DurationWheel(byId("wheels"), label, unit, max, clearSaveMessage));
const timeModes = [...document.querySelectorAll('input[name="time-mode"]')];

let published = null;
let draft = null;
let lastSync = "";
let generation = 0;
let latestRequest = 0;
let pending = false;
let refreshQueued = false;
let saving = false;
let loggingOut = false;

async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json" }, cache: "no-store" });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(typeof body.detail === "string" ? body.detail : "请检查填写内容");
    error.status = response.status;
    throw error;
  }
  return body;
}

function absoluteTime(value) {
  const date = new Date(value);
  const day = date.toDateString() === new Date().toDateString() ? "" : `${calendar.format(date)} `;
  return day + clock.format(date);
}

function updatedTime(value, now) {
  if (!value) return "尚无更新";
  const minutes = Math.max(0, Math.floor((now - Date.parse(value)) / 60_000));
  if (minutes < 1) return "刚刚更新";
  if (minutes < 60) return `${minutes} 分钟前更新`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} 小时前更新`;
  return `${Math.floor(minutes / 1440)} 天前更新`;
}

function remainingTime(milliseconds) {
  const seconds = Math.ceil(milliseconds / 1000);
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  return [hours && `${hours} 时`, (hours || minutes) && `${minutes} 分`, `${seconds % 60} 秒`]
    .filter(Boolean).join(" ");
}

function updateClocks() {
  if (!published) return;
  const now = Date.now();
  for (const [id, card] of Object.entries(cards)) {
    const data = published[id];
    const remaining = Date.parse(data.expires_at) - now;
    const expired = data.is_expired || (data.expires_at && remaining <= 0);
    card.state.dataset.kind = expired ? "unknown" : data.kind;
    card["state-label"].textContent = expired ? "等待确认" : statusCatalog[data.kind].label;
    card["state-icon"].textContent = expired ? "◷" : statusCatalog[data.kind].icon;
    card.timestamp.textContent = updatedTime(data.updated_at, now);
    card.remaining.textContent = data.expires_at
      ? (expired ? "已到预计结束时间" : remainingTime(remaining)) : "";
  }
  updateTimeHint();
}

function syncMessage(warning = "") {
  const message = byId("sync-message");
  message.dataset.stale = String(Boolean(warning));
  message.textContent = [warning, lastSync || "尚未同步"].filter(Boolean).join(" · ");
}

function render(data) {
  const entering = !published;
  published = data;
  byId("login").hidden = true;
  byId("dashboard").hidden = false;
  byId("logout").hidden = false;
  for (const [id, card] of Object.entries(cards)) {
    const record = data[id];
    card.avatar.textContent = record.username.slice(0, 1);
    card.name.textContent = record.username + (id === "me" ? " · 我" : "");
    card.timestamp.title = record.updated_at ? absoluteTime(record.updated_at) : "";
    card.note.hidden = !record.note;
    card.note.textContent = record.note;
    card.expiry.hidden = !record.expires_at;
    card["end-time"].dateTime = record.expires_at || "";
    card["end-time"].textContent = record.expires_at ? absoluteTime(record.expires_at) : "";
  }
  if (entering) {
    if (draft?.owner !== data.me.username) draft = null;
    setEditor(Boolean(draft));
  }
  updateClocks();
  lastSync = "上次同步 · " + clock.format(new Date());
  syncMessage();
}

function showLogin(message = "", recoverDraft = false) {
  generation += 1;
  published = null;
  refreshQueued = false;
  lastSync = "";
  if (!recoverDraft) draft = null;
  setEditor(false);
  byId("dashboard").hidden = true;
  byId("logout").hidden = true;
  byId("login").hidden = false;
  byId("login-message").textContent = message;
  byId("password").value = "";
  clearSaveMessage();
}

async function refresh(urgent = false) {
  if (pending || saving || loggingOut) {
    if (urgent && published && !loggingOut) refreshQueued = true;
    return;
  }
  refreshQueued = false;
  pending = true;
  const current = generation;
  const request = ++latestRequest;
  try {
    const data = await api("/api/status");
    if (current === generation && request === latestRequest) render(data);
  } catch (error) {
    if (current !== generation || request !== latestRequest) return;
    if (error.status === 401) {
      if (published) showLogin("会话已失效，请重新登录", true);
    } else if (published) {
      syncMessage("同步失败，数据可能陈旧");
    } else {
      byId("login-message").textContent = "暂时无法连接服务器，请重试";
    }
  } finally {
    pending = false;
    if (refreshQueued && published && !saving) refresh();
  }
}

function buildChoices(group) {
  for (const [kind, item] of Object.entries(statusCatalog)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "choice";
    button.dataset.kind = kind;
    const icon = document.createElement("span");
    icon.className = "choice-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = item.icon;
    button.append(icon, item.label);
    if (group.id === "choices") button.setAttribute("aria-pressed", "false");
    group.append(button);
  }
}

function choose(kind) {
  draft.kind = kind;
  for (const button of byId("choices").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.kind === kind));
  }
}

function timeMode() {
  return timeModes.find(input => input.checked)?.value;
}

function updateTimeHint() {
  if (!draft) return;
  const hint = byId("time-hint");
  hint.hidden = timeMode() !== "keep";
  if (!hint.hidden) {
    hint.textContent = Date.parse(draft.deadline) > Date.now()
      ? `预计 ${absoluteTime(draft.deadline)} 结束，保存时保留此时间。`
      : "原截止时间已到，保存时将清除时间。";
  }
}

function setEditor(open) {
  byId("editor").hidden = !open;
  byId("edit").setAttribute("aria-expanded", String(open));
}

function openEditor(kind, trigger) {
  if (!published || saving || loggingOut) return;
  if (!draft) {
    const me = published.me;
    const active = !me.is_expired && Date.parse(me.expires_at) > Date.now();
    draft = { owner: me.username, kind: me.kind, deadline: active ? me.expires_at : null, trigger };
    byId("note").value = me.note;
    byId("keep-time").hidden = !active;
    timeModes.find(input => input.value === (active ? "keep" : "none")).checked = true;
    setDuration(active ? Math.ceil((Date.parse(me.expires_at) - Date.now()) / 1000) : 0);
    byId("duration-editor").hidden = true;
  }
  choose(kind ?? draft.kind);
  clearSaveMessage();
  setEditor(true);
  updateTimeHint();
  byId("editor-title").focus();
}

function setDuration(seconds) {
  const bounded = Math.min(seconds, 86_399);
  wheels[0].setValue(Math.floor(bounded / 3600));
  wheels[1].setValue(Math.floor(bounded / 60) % 60);
  wheels[2].setValue(bounded % 60);
}

function closeEditor() {
  const trigger = draft?.trigger;
  draft = null;
  setEditor(false);
  trigger?.focus({ preventScroll: true });
}

function saveMessage(message, error = false) {
  const element = byId("save-message");
  element.textContent = message;
  element.dataset.error = String(error);
}

function clearSaveMessage() {
  saveMessage("");
}

function setSaving(value) {
  saving = value;
  byId("draft-controls").disabled = value;
  byId("edit").disabled = value;
  byId("logout").disabled = value;
  for (const button of byId("quick-choices").querySelectorAll("button")) button.disabled = value;
  byId("save").textContent = value ? "正在保存…" : "保存并发布";
}

byId("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  byId("login-message").textContent = "";
  try {
    const data = await api("/api/login", { method: "POST", body: JSON.stringify({
      username: byId("username").value, password: byId("password").value,
    }) });
    generation += 1;
    byId("password").value = "";
    render(data);
  } catch (error) {
    byId("login-message").textContent = error.status ? error.message : "暂时无法连接服务器，请重试";
  } finally {
    button.disabled = false;
  }
});

buildChoices(byId("quick-choices"));
buildChoices(byId("choices"));
byId("edit").addEventListener("click", event => openEditor(null, event.currentTarget));
byId("quick-choices").addEventListener("click", event => {
  const button = event.target.closest("button[data-kind]");
  if (button) openEditor(button.dataset.kind, button);
});
byId("choices").addEventListener("click", event => {
  const button = event.target.closest("button[data-kind]");
  if (button) choose(button.dataset.kind);
});
for (const input of timeModes) {
  input.addEventListener("change", () => {
    byId("duration-editor").hidden = timeMode() !== "new";
    updateTimeHint();
    clearSaveMessage();
  });
}
byId("reset-duration").addEventListener("click", () => {
  setDuration(0);
  clearSaveMessage();
});
byId("cancel").addEventListener("click", () => {
  closeEditor();
  clearSaveMessage();
});

byId("status-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!draft || saving) return;
  const mode = timeMode();
  let expires = null;
  if (mode === "new") {
    const invalid = wheels.find(wheel => !Number.isFinite(wheel.value));
    if (invalid) {
      saveMessage("请输入有效时长（小时 00–23，分钟和秒 00–59）。", true);
      invalid.input.focus();
      return;
    }
    const [hours, minutes, seconds] = wheels.map(wheel => wheel.value);
    const duration = hours * 3600 + minutes * 60 + seconds;
    if (duration === 0) {
      saveMessage("请选择大于 00:00:00 的时长，或选择不设置时间。", true);
      wheels[0].input.focus();
      return;
    }
    expires = new Date(Date.now() + duration * 1000).toISOString();
  } else if (mode === "keep" && Date.parse(draft.deadline) > Date.now()) {
    expires = draft.deadline;
  }
  setSaving(true);
  latestRequest += 1;
  const current = generation;
  saveMessage("正在保存…");
  let saved = false;
  try {
    const data = await api("/api/status/me", { method: "PUT", body: JSON.stringify({
      kind: draft.kind, note: byId("note").value, expires_at: expires,
    }) });
    if (current !== generation) return;
    render(data);
    saveMessage("已同步");
    saved = true;
  } catch (error) {
    if (current !== generation) return;
    if (error.status === 401) {
      showLogin("会话已失效，请重新登录后继续编辑", true);
    } else {
      if (!error.status) syncMessage("同步失败，数据可能陈旧");
      const detail = error.status === 422 && Date.parse(expires) <= Date.now()
        ? "所选结束时间已到，请重新设置后重试。"
        : (error.status ? error.message : "请检查网络连接后重试。");
      saveMessage(`保存失败 · ${detail}`, true);
    }
  } finally {
    setSaving(false);
    if (saved) closeEditor();
    if (refreshQueued && published && !pending) refresh();
  }
});

byId("logout").addEventListener("click", async () => {
  if (loggingOut || saving) return;
  loggingOut = true;
  latestRequest += 1;
  byId("logout").disabled = true;
  try {
    await api("/api/logout", { method: "POST", body: "{}" });
    showLogin();
  } catch {
    syncMessage("退出失败，请重试");
  } finally {
    loggingOut = false;
    byId("logout").disabled = false;
  }
});
byId("refresh").addEventListener("click", () => refresh(true));
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  updateClocks();
  if (published) refresh(true);
});
window.addEventListener("online", () => { if (published) refresh(true); });
window.addEventListener("offline", () => { if (published) syncMessage("网络已断开，数据可能陈旧"); });
setInterval(() => { if (published && !document.hidden) refresh(); }, 15_000);
setInterval(() => { if (!document.hidden) updateClocks(); }, 1000);
refresh();
