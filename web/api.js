// Thin API client for RepoSim. All requests go to the same-origin Python server.

async function request(url, options = {}, timeoutMs = 5000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch(url, { cache: "no-store", signal: ctrl.signal, ...options });
  } catch (err) {
    const msg = err && err.name === "AbortError" ? `timeout after ${timeoutMs} ms` : (err && err.message) || "network error";
    throw new Error(`${url}: ${msg}`);
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = "";
    try { detail = await res.text(); } catch (_) {}
    throw new Error(`${url}: HTTP ${res.status}${detail ? " — " + detail.slice(0, 160) : ""}`);
  }
  return res;
}

export async function getJSON(url, timeoutMs = 5000) {
  const res = await request(url, {}, timeoutMs);
  try {
    return await res.json();
  } catch (err) {
    throw new Error(`${url}: invalid JSON response`);
  }
}

export async function postJSON(url, body, timeoutMs = 5000) {
  const res = await request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }, timeoutMs);
  try {
    return await res.json();
  } catch (err) {
    throw new Error(`${url}: invalid JSON response`);
  }
}

export const fetchSim = () => getJSON("/api/sim", 2500);
export const fetchStatus = () => getJSON("/api/status", 6000);
export const fetchControl = () => getJSON("/api/control", 4000);
export const fetchMapInfo = () => getJSON("/api/map_info", 5000);
export const fetchScenarios = () => getJSON("/api/scenarios", 5000);
export const fetchExperimentsData = () => getJSON("/api/experiments_data", 8000);
export const sendControl = (patch) => postJSON("/api/control", patch, 4000);
