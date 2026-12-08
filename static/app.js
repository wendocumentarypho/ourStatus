"use strict";
const byId = id => document.getElementById(id);
const names = { available:"有空", studying:"学习中", busy:"忙碌", resting:"休息中", chat:"想聊天", unknown:"未设置" };
let kind = "unknown";
let loggedIn = false;
let generation = 0;
let pending = false;
let latestRequest = 0;
let saving = false;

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

function time(value) {
  return value ? new Date(value).toLocaleString("zh-CN", { month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit" }) : "尚未设置";
}
function choose(value) {
  kind = value;
  for (const button of byId("choices").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.kind === value));
  }
}
function card(id, data) {
  const element = byId(id);
  element.querySelector(".avatar").textContent = data.username.slice(0, 1);
  element.querySelector("h2").textContent = data.username + (id === "me" ? " · 我" : "");
  element.querySelector(".timestamp").textContent = data.updated_at ? "更新于 " + time(data.updated_at) : "尚未设置";
  const state = element.querySelector(".state");
  state.dataset.kind = data.is_expired ? "unknown" : data.kind;
  state.textContent = data.is_expired ? "等待确认" : names[data.kind];
  element.querySelector(".note").textContent = data.note;
  element.querySelector(".expiry").textContent = data.expires_at
    ? (data.is_expired ? "已到预计结束时间 · " : "预计结束 · ") + time(data.expires_at) : "";
}
function render(data, initial = false) {
  loggedIn = true;
  byId("login").hidden = true;
  byId("dashboard").hidden = false;
  byId("logout").hidden = false;
  card("partner", data.partner);
  card("me", data.me);
  if (initial) {
    choose(data.me.kind);
    byId("note").value = data.me.note || "";
    const activeExpiry = data.me.expires_at && !data.me.is_expired;
    byId("duration").value = activeExpiry ? "custom" : "0";
    byId("custom-time").hidden = !activeExpiry;
    if (activeExpiry) {
      const date = new Date(data.me.expires_at);
      const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
      byId("custom-time").value = local.toISOString().slice(0, 16);
    } else byId("custom-time").value = "";
    byId("save-message").textContent = "";
  }
  byId("sync-message").textContent = "上次同步 · " + new Date().toLocaleTimeString("zh-CN", { hour:"2-digit", minute:"2-digit", second:"2-digit" });
  byId("sync-message").dataset.last = byId("sync-message").textContent;
}
function showLogin(message = "") {
  generation += 1;
  loggedIn = false;
  byId("dashboard").hidden = true;
  byId("logout").hidden = true;
  byId("login").hidden = false;
  byId("login-message").textContent = message;
  byId("password").value = "";
}
async function refresh(initial = false) {
  if (pending || saving) return;
  pending = true;
  const current = generation;
  const request = ++latestRequest;
  try {
    const data = await api("/api/status");
    if (current === generation && request === latestRequest) render(data, initial);
  } catch (error) {
    if (current !== generation || request !== latestRequest) return;
    if (error.status === 401) showLogin(initial ? "" : error.message);
    else if (loggedIn) byId("sync-message").textContent = "同步失败 · " + (byId("sync-message").dataset.last || "请重试");
    else byId("login-message").textContent = "暂时无法连接服务器，请重试";
  } finally { pending = false; }
}

byId("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  byId("login-message").textContent = "";
  try {
    const data = await api("/api/login", { method:"POST", body:JSON.stringify({ username:byId("username").value, password:byId("password").value }) });
    generation += 1;
    byId("password").value = "";
    render(data, true);
  } catch (error) { byId("login-message").textContent = error.message; }
  finally { button.disabled = false; }
});
byId("choices").addEventListener("click", event => {
  const button = event.target.closest("button[data-kind]");
  if (button) choose(button.dataset.kind);
});
byId("duration").addEventListener("change", () => {
  byId("custom-time").hidden = byId("duration").value !== "custom";
});
byId("status-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.submitter;
  if (saving) return;
  const duration = byId("duration").value;
  let expires = null;
  if (duration === "custom") {
    const date = new Date(byId("custom-time").value);
    if (!Number.isFinite(date.getTime()) || date.getTime() <= Date.now()) {
      byId("save-message").textContent = "请选择未来的结束时间";
      return;
    }
    expires = date.toISOString();
  } else if (duration !== "0") expires = new Date(Date.now() + Number(duration) * 60000).toISOString();
  button.disabled = true;
  saving = true;
  latestRequest += 1;
  const current = generation;
  byId("save-message").textContent = "";
  try {
    const data = await api("/api/status/me", { method:"PUT", body:JSON.stringify({ kind, note:byId("note").value, expires_at:expires }) });
    if (current !== generation) return;
    render(data);
    byId("save-message").textContent = "已同步";
  } catch (error) {
    if (current !== generation) return;
    if (error.status === 401) showLogin(error.message);
    else byId("save-message").textContent = "保存失败 · " + error.message;
  } finally { saving = false; button.disabled = false; }
});
byId("logout").addEventListener("click", async () => {
  try {
    await api("/api/logout", { method:"POST", body:"{}" });
    showLogin();
  } catch (error) { byId("sync-message").textContent = "退出失败，请重试"; }
});
byId("refresh").addEventListener("click", () => refresh());
document.addEventListener("visibilitychange", () => { if (!document.hidden && loggedIn) refresh(); });
window.addEventListener("online", () => { if (loggedIn) refresh(); });
window.addEventListener("offline", () => { if (loggedIn) byId("sync-message").textContent = "网络已断开 · " + (byId("sync-message").dataset.last || "等待联网"); });
setInterval(() => { if (loggedIn && !document.hidden) refresh(); }, 15000);
refresh(true);
