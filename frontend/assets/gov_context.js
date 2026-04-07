// Shared role/user/dept context for all demo pages.
// Storage key is aligned with HomePage.html: `gov_role_ctx`.
//
// This file is intentionally dependency-free (vanilla JS).
(function () {
  const STORAGE_KEY = "gov_role_ctx";

  function safeJSONParse(text) {
    try { return JSON.parse(text); } catch (_) { return null; }
  }

  function normalizeRole(role) {
    const r = String(role || "").trim().toLowerCase();
    if (["auditor", "dean", "owner"].includes(r)) return r;
    if (["project_lead", "leader", "pi"].includes(r)) return "owner";
    return "auditor";
  }

  function getRoleCtx() {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? safeJSONParse(raw) : null;
    const ctx = parsed && typeof parsed === "object" ? parsed : {};
    return {
      role: normalizeRole(ctx.role),
      user_id: String(ctx.user_id || "").trim(),
      dept_id: String(ctx.dept_id || "").trim(),
    };
  }

  function setRoleCtx(nextCtx) {
    const ctx = nextCtx && typeof nextCtx === "object" ? nextCtx : {};
    const norm = {
      role: normalizeRole(ctx.role),
      user_id: String(ctx.user_id || "").trim(),
      dept_id: String(ctx.dept_id || "").trim(),
    };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(norm));
    return norm;
  }

  function applyRoleHeaders(headers) {
    const h = headers || new Headers();
    const ctx = getRoleCtx();
    if (ctx.role) h.set("x-role", ctx.role);
    if (ctx.user_id) h.set("x-user-id", ctx.user_id);
    if (ctx.dept_id) h.set("x-dept-id", ctx.dept_id);
    return h;
  }

  // Optional helper: a fetchJSON wrapper that always sends role context.
  async function fetchJSON(url, options) {
    const opt = options ? { ...options } : {};
    const headers = new Headers(opt.headers || {});
    applyRoleHeaders(headers);
    opt.headers = headers;
    const resp = await fetch(url, opt);
    const text = await resp.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = { raw: text }; }
    if (!resp.ok) {
      const msg = (data && (data.detail || data.error)) ? (data.detail || data.error) : (resp.status + " " + resp.statusText);
      throw new Error(msg);
    }
    return data;
  }

  window.GOV = window.GOV || {};
  window.GOV.getRoleCtx = getRoleCtx;
  window.GOV.setRoleCtx = setRoleCtx;
  window.GOV.applyRoleHeaders = applyRoleHeaders;
  window.GOV.fetchJSON = fetchJSON;
})();

