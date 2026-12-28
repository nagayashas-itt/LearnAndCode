const API_BASE = "/api/v1";

function getToken() {
  return localStorage.getItem("vt_token") || "";
}

function isTokenExpired(token) {
  if (!token) return true;
  try {
    const tokenParts = token.split(".");
    if (tokenParts.length !== 3) return true;
    const base64Payload = tokenParts[1].replace(/-/g, "+").replace(/_/g, "/");
    const claims = JSON.parse(atob(base64Payload));
    if (!claims || !claims.exp) return false;
    return claims.exp * 1000 <= Date.now();
  } catch {
    return true;
  }
}

function getUser() {
  try {
    return JSON.parse(localStorage.getItem("vt_user") || "null");
  } catch {
    return null;
  }
}

function saveAuth(authData) {
  localStorage.setItem("vt_token", authData.access_token);
  localStorage.setItem("vt_user", JSON.stringify(authData.user));
}

function logout() {
  localStorage.removeItem("vt_token");
  localStorage.removeItem("vt_user");
  window.location.href = "/login";
}

function escapeHtml(rawValue) {
  return String(rawValue ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Preserve short alias used across inline page templates.
const esc = escapeHtml;

function showToast(message, isError = false) {
  let toastElement = document.getElementById("vtToast");
  if (!toastElement) {
    toastElement = document.createElement("div");
    toastElement.id = "vtToast";
    toastElement.className = "toast";
    document.body.appendChild(toastElement);
  }
  toastElement.textContent = message;
  toastElement.style.background = isError ? "#b91c1c" : "#065f46";
  toastElement.style.display = "block";
  clearTimeout(window.__vtToastTimer);
  window.__vtToastTimer = setTimeout(() => {
    toastElement.style.display = "none";
  }, 3800);
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  const token = getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const responseText = await response.text();
  let responseData = null;
  try {
    responseData = responseText ? JSON.parse(responseText) : null;
  } catch {
    responseData = { detail: responseText };
  }

  if (!response.ok) {
    const errorDetail = responseData && responseData.detail
      ? (typeof responseData.detail === "string" ? responseData.detail : JSON.stringify(responseData.detail))
      : `Error ${response.status}`;
    const apiError = new Error(errorDetail);
    apiError.status = response.status;
    throw apiError;
  }
  return responseData;
}

function fmtMoney(amount) {
  return "Rs." + Number(amount || 0).toFixed(2);
}
