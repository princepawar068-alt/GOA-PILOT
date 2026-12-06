/* =====================================================================
   GoaPilot frontend (app.js)

   Sections:
   1. Helpers            5. Login (phone + OTP)
   2. State              6. Dashboard
   3. API calls          7. Planner (plan + map)
   4. Router (slides)    8. My trips, Settings, start-up
   ===================================================================== */


/* ---------- 1. HELPERS ---------- */
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));

// Neeche chhota message (toast) dikhata hai
function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2400);
}


/* ---------- 2. STATE ---------- */
const state = {
  token: localStorage.getItem("gp_token"),   // login token (browser me save)
  user: null,                                // {name, phone, wa_linked, trip_count}
  plan: null,                                // abhi dikh raha plan
  prompt: "",                                // plan banate waqt ka text
  phone: "",                                 // OTP wale number ka cache
  after: "dashboard",                        // login ke baad kahan jaana hai
};


/* ---------- 3. API CALLS ----------
   api("/api/trips") ya api("/api/plan", "POST", {...}). Token apne aap lag jaata hai. */
async function api(path, method = "GET", body) {
  const res = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(state.token ? { Authorization: "Bearer " + state.token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && state.token) {          // session khatam: wapas login
    clearSession();
    location.hash = "#/login";
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

function setSession(token, user) {
  state.token = token;
  state.user = user;
  localStorage.setItem("gp_token", token);
  renderAuthArea();
}
function clearSession() {
  state.token = null;
  state.user = null;
  localStorage.removeItem("gp_token");
  renderAuthArea();
}


/* ---------- 4. ROUTER (page slide) ----------
   ROUTES ka order = index.html ke pages ka order. Isi se slide ki disha (left/right) tay hoti hai.
   PROTECTED pages ke liye login zaroori hai. */
const ROUTES = ["home", "login", "dashboard", "plan", "trips", "settings"];
const PROTECTED = ["dashboard", "plan", "trips", "settings"];
let currentRoute = null;

function router() {
  let route = (location.hash.replace("#/", "") || "home");
  if (!ROUTES.includes(route)) route = "home";

  // Login ke bina protected page: login par bhejo
  if (PROTECTED.includes(route) && !state.user) {
    state.after = route;
    $("#authNotice").textContent = "Log in to continue.";
    route = "login";
    history.replaceState(null, "", "#/login");
  }
  // Login ho chuka ho to login page ki jagah dashboard
  if (route === "login" && state.user) {
    route = "dashboard";
    history.replaceState(null, "", "#/dashboard");
  }

  const idx = ROUTES.indexOf(route);
  document.querySelectorAll(".page").forEach(p => {
    const i = ROUTES.indexOf(p.dataset.route);
    p.classList.toggle("active", i === idx);
    p.classList.toggle("before", i < idx);    // left me khade
    p.classList.toggle("after", i > idx);     // right me khade
  });
  document.querySelectorAll("[data-link]").forEach(a =>
    a.classList.toggle("active", a.dataset.link === route));

  currentRoute = route;
  if (route === "dashboard") loadDashboard();
  if (route === "trips") loadTrips();
  if (route === "settings") loadSettings();
  if (route === "plan") setTimeout(() => { initMap(); if (map) map.invalidateSize(); }, 650);   // slide ke baad map size theek
  document.querySelector(".page.active").scrollTop = 0;
}
window.addEventListener("hashchange", router);

// Nav ke right side: Log in button ya user ka naam + Log out
function renderAuthArea() {
  $("#authArea").innerHTML = state.user
    ? `<a href="#/settings" class="who">${esc(state.user.name)}</a><button class="btn ghost small" id="navLogout" type="button">Log out</button>`
    : `<a class="btn small" href="#/login">Log in</a>`;
  const b = $("#navLogout");
  if (b) b.onclick = logout;
}

async function logout() {
  try { await api("/api/logout", "POST"); } catch (e) { /* session pehle hi khatam ho sakta hai */ }
  clearSession();
  state.plan = null;
  location.hash = "#/home";
}


/* ---------- 5. LOGIN (phone + OTP) ---------- */
function authError(msg = "") { $("#authError").textContent = msg; }

async function sendOtp() {
  authError();
  const btn = $("#sendOtp");
  btn.disabled = true;
  try {
    const r = await api("/api/otp/request", "POST", { phone: $("#phone").value });
    state.phone = r.phone;
    $("#stepPhone").hidden = true;
    $("#stepOtp").hidden = false;
    $("#otpSub").textContent = `We sent a code to ${r.phone}.`;
    $("#nameField").hidden = !r.is_new;              // naye user se naam poochho
    $("#demoBox").hidden = !r.demo_code;             // demo mode me code screen par
    if (r.demo_code) $("#demoCode").textContent = r.demo_code;
    $("#otp").value = "";
    $("#otp").focus();
  } catch (e) { authError(e.message); }
  btn.disabled = false;
}

async function verifyOtp() {
  authError();
  try {
    const r = await api("/api/otp/verify", "POST",
      { phone: state.phone, code: $("#otp").value, name: $("#authName").value });
    setSession(r.token, r.user);
    $("#authNotice").textContent = "";
    resetLogin();
    location.hash = "#/" + (state.after || "dashboard");
    toast("Welcome, " + r.user.name);
  } catch (e) { authError(e.message); }
}

function resetLogin() {
  $("#stepPhone").hidden = false;
  $("#stepOtp").hidden = true;
  $("#otp").value = "";
  authError();
}

$("#sendOtp").onclick = sendOtp;
$("#resendOtp").onclick = sendOtp_again;
async function sendOtp_again() {                      // wahi number, naya code
  $("#phone").value = state.phone;
  await sendOtp();
}
$("#verifyOtp").onclick = verifyOtp;
$("#changeNumber").onclick = resetLogin;
$("#fillCode").onclick = () => { $("#otp").value = $("#demoCode").textContent; };
$("#otp").addEventListener("keydown", e => { if (e.key === "Enter") verifyOtp(); });
$("#phone").addEventListener("keydown", e => { if (e.key === "Enter") sendOtp(); });


/* ---------- 6. DASHBOARD ---------- */
async function loadDashboard() {
  try {
    state.user = await api("/api/me");
    renderAuthArea();
    $("#dashHello").textContent = "Welcome back, " + state.user.name;
    $("#statTrips").textContent = state.user.trip_count;
    $("#statWa").textContent = state.user.wa_linked ? "Connected" : "Not connected";

    const trips = await api("/api/trips");
    $("#dashLatest").className = trips.length ? "" : "panel empty";
    $("#dashLatest").innerHTML = trips.length ? tripCard(trips[0]) : "No saved trips yet. Plan one and press Save trip.";
    bindTripButtons($("#dashLatest"), trips);
  } catch (e) { /* 401 par api() khud login par bhej deta hai */ }
}


/* ---------- 7. PLANNER ---------- */
let map, markers;

function initMap() {
  if (map || !window.L) return;        // Leaflet load na ho (internet nahi) to bhi baaki app chalta rahe
  // CHANGE HERE: shuruaati map position/zoom
  map = L.map("map").setView([15.4, 73.85], 9);
  // Dark map tiles (CARTO)
  L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
    attribution: "&copy; OpenStreetMap &copy; CARTO", maxZoom: 19
  }).addTo(map);
  markers = L.layerGroup().addTo(map);
}

/* plan ka structure (backend se aata hai):
   { summary, replanned_due_to_rain, fallback,
     days: [{ day, theme, weather, stops: [{ name, time, region, category, cost_inr_per_person, note, lat, lng }] }],
     budget: { people, total_per_person, total_group, within_budget, breakdown_per_person: {...} } } */
function render(plan) {
  state.plan = plan;
  initMap();

  const badges = [];
  if (plan.replanned_due_to_rain) badges.push('<span class="badge warn">Re-planned for rain</span>');
  if (plan.fallback)              badges.push('<span class="badge">Demo mode (no AI)</span>');
  $("#summary").className = "";
  $("#summary").innerHTML = `<div>${esc(plan.summary)} ${badges.join("")}</div>`;

  // CHANGE HERE: har stop me kya dikhana hai
  $("#days").innerHTML = plan.days.map(d => `
    <div class="day">
      <h3>Day ${d.day}: ${esc(d.theme)}</h3>
      <div class="weather ${/rain/i.test(d.weather) ? "rain" : ""}">${esc(d.weather)}</div>
      ${d.stops.map(s => `
        <div class="stop">
          <div class="time">${esc(s.time)}</div>
          <div>
            <div class="name">${esc(s.name)}<span class="badge">${esc(s.region)}</span></div>
            <div class="meta">${esc(s.category)}, ₹${esc(s.cost_inr_per_person)} per person</div>
            <div class="note">${esc(s.note)}</div>
          </div>
        </div>`).join("")}
    </div>`).join("");

  const b = plan.budget || {}, bd = b.breakdown_per_person || {};
  $("#budget").className = "budget";
  $("#budget").innerHTML = `
    <div>Activities</div><div>₹${esc(bd.activities)}</div>
    <div>Food</div><div>₹${esc(bd.food)}</div>
    <div>Local transport</div><div>₹${esc(bd.local_transport)}</div>
    <div>Stay</div><div>₹${esc(bd.stay)}</div>
    <div class="total">Per person</div><div class="total">₹${esc(b.total_per_person)}</div>
    <div>Group (${esc(b.people)} people)</div><div>₹${esc(b.total_group)}</div>
    <div class="${b.within_budget ? "ok" : "over"}" style="grid-column:1/-1">${b.within_budget ? "Within your budget" : "Over your budget"}</div>`;

  if (!map) return finishRender();     // map nahi hai to sirf timeline aur budget dikhao
  markers.clearLayers();
  const pts = [];
  plan.days.forEach(d => d.stops.forEach(s => {
    if (s.lat == null) return;
    pts.push([s.lat, s.lng]);
    L.marker([s.lat, s.lng]).addTo(markers).bindPopup(`<b>Day ${d.day}, ${esc(s.time)}</b><br>${esc(s.name)}`);
  }));
  if (pts.length) map.fitBounds(pts, { padding: [30, 30] });
  finishRender();
}
function finishRender() { $("#save").disabled = false; }

async function generate() {
  const btn = $("#go");
  btn.disabled = true;
  $("#status").textContent = $("#rain").checked ? "Checking weather and re-planning..." : "Agent is planning your trip...";
  try {
    state.prompt = $("#prompt").value;
    const plan = await api("/api/plan", "POST", { prompt: state.prompt, simulate_rain: $("#rain").checked });
    render(plan);
    $("#status").textContent = plan.agent_trace?.length ? "Agent used tools: " + [...new Set(plan.agent_trace)].join(", ") : "";
  } catch (e) { $("#status").textContent = "Error: " + e.message; }
  btn.disabled = false;
}

async function saveTrip() {
  const p = state.plan;
  const title = `${p.days.length} days, ${p.budget?.people ?? ""} people`;
  try {
    await api("/api/trips", "POST", { title, prompt: state.prompt || $("#prompt").value, plan: p });
    toast("Trip saved");
  } catch (e) { toast(e.message); }
}

$("#go").onclick = generate;
$("#save").onclick = saveTrip;
$("#rain").onchange = () => { if (state.plan) generate(); };   // toggle dabate hi re-plan (demo ka wow moment)


/* ---------- 8. MY TRIPS, SETTINGS, START-UP ---------- */
function tripCard(t) {
  const date = new Date(t.created.replace(" ", "T") + "Z").toLocaleDateString();
  return `<div class="panel">
    <h3>${esc(t.title)}</h3>
    <p>${esc(t.plan.summary)}</p>
    <p class="meta">Saved ${esc(date)}, ₹${esc(t.plan.budget?.total_per_person)} per person</p>
    <div class="trip-actions">
      <button class="btn small" data-open="${t.id}" type="button">Open</button>
      <button class="btn ghost small" data-del="${t.id}" type="button">Delete</button>
    </div></div>`;
}

// Open / Delete buttons ko jodta hai
function bindTripButtons(root, trips) {
  root.querySelectorAll("[data-open]").forEach(b => b.onclick = () => {
    const t = trips.find(x => x.id == b.dataset.open);
    $("#prompt").value = t.prompt;
    state.prompt = t.prompt;
    location.hash = "#/plan";
    setTimeout(() => render(t.plan), 700);          // slide khatam hone ke baad plan dikhao
  });
  root.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => {
    await api("/api/trips/" + b.dataset.del, "DELETE");
    toast("Trip deleted");
    currentRoute === "trips" ? loadTrips() : loadDashboard();
  });
}

async function loadTrips() {
  try {
    const trips = await api("/api/trips");
    $("#tripList").innerHTML = trips.length ? trips.map(tripCard).join("")
      : '<div class="panel empty">No saved trips yet. Plan a trip and press Save trip.</div>';
    bindTripButtons($("#tripList"), trips);
  } catch (e) { /* login par redirect ho chuka hoga */ }
}

async function loadSettings() {
  try {
    state.user = await api("/api/me");
    $("#setName").value = state.user.name;
    $("#setPhone").textContent = "Phone: " + state.user.phone;
    const on = state.user.wa_linked;
    $("#waText").textContent = on ? "WhatsApp is connected. Your trips and rain alerts will reach you there."
                                  : "Connect to get your trips and rain alerts on WhatsApp.";
    $("#waBtn").textContent = on ? "Disconnect WhatsApp" : "Connect WhatsApp";
    renderAuthArea();
  } catch (e) { /* ignore */ }
}

$("#saveName").onclick = async () => {
  try { state.user = await api("/api/me", "PATCH", { name: $("#setName").value }); renderAuthArea(); toast("Name saved"); }
  catch (e) { toast(e.message); }
};
$("#waBtn").onclick = async () => {
  state.user = await api("/api/whatsapp/link", "POST", { linked: !state.user.wa_linked });
  loadSettings();
  toast(state.user.wa_linked ? "WhatsApp connected (demo)" : "WhatsApp disconnected");
};
$("#logoutBtn").onclick = logout;

// START-UP: pehle check karo ki purana login valid hai ya nahi, phir router chalao
(async function start() {
  if (state.token) {
    try { state.user = await api("/api/me"); } catch (e) { clearSession(); }
  }
  renderAuthArea();
  router();
})();
