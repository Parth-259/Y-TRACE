// Y-TRACE INDIA — shared client utilities

window.YT = (function () {
  function toast(msg, type = "info", ms = 3500) {
    const t = document.createElement("div");
    t.className = "toast " + (type === "error" ? "error" : type === "success" ? "success" : "");
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), ms);
  }

  async function api(path, opts = {}) {
    const init = {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json" },
    };
    if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
    const r = await fetch(path, init);
    let payload;
    try { payload = await r.json(); } catch { payload = null; }
    if (!r.ok) {
      const msg = (payload && payload.detail) || `Request failed (${r.status})`;
      throw new Error(msg);
    }
    return payload;
  }

  return { toast, api };
})();
