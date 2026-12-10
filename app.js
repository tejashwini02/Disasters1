const svgNS = "http://www.w3.org/2000/svg";
const elements = Object.fromEntries([
  "metric-active", "metric-delivered", "metric-fleet", "metric-response", "fleet-count", "fleet-progress",
  "fleet-list", "event-feed", "event-count", "inventory-list", "request-list", "request-total", "sim-indicator",
  "sim-state", "play-toggle", "play-icon", "play-title", "play-detail", "speed-select", "provider-label",
  "last-updated", "map-vehicle-count", "map-supplier-count", "map-camp-count", "fleet-summary", "map-svg",
  "hazard-layer", "route-layer", "camp-layer", "supplier-layer", "vehicle-layer", "toast-region", "map-tooltip",
  "inventory-time", "briefing-button", "briefing-dialog", "briefing-copy", "briefing-source", "map-stage",
  "reset-button", "map-expand", "temperature-display", "weather-condition", "humidity-display", "wind-speed"
].map((id) => [id, document.getElementById(id)]));

const resourceMeta = {
  water: { label: "Water", icon: "◉", unit: "L" },
  medical_kits: { label: "Medical kits", icon: "✚", unit: "kits" },
  food_rations: { label: "Food rations", icon: "▤", unit: "packs" },
  generators: { label: "Generators", icon: "ϟ", unit: "units" }
};
const vehicleGlyph = { Truck: "▰", Van: "▰", Drone: "⌁", Boat: "⌁" };
let state = null;
let events = [];
let currentFilter = "all";
let seenEventIds = new Set();
let feedClearedThrough = 0;
let refreshTimer = null;
let mapScale = 1;

function svgElement(name, attrs = {}) {
  const element = document.createElementNS(svgNS, name);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  return element;
}

function project(point) {
  return { x: ((point.lng - 78.24) / 0.37) * 1000, y: ((17.57 - point.lat) / 0.34) * 760 };
}

function coordinateAttrs(point) {
  const { x, y } = project(point);
  return { x: x.toFixed(1), y: y.toFixed(1) };
}

function formatNumber(number) {
  return new Intl.NumberFormat("en-US").format(number);
}

function esc(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function request(path, body) {
  const response = await fetch(path, body ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  } : { cache: "no-store" });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}

function announce(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = `toast${isError ? " error" : ""}`;
  toast.textContent = message;
  elements["toast-region"].append(toast);
  window.setTimeout(() => toast.remove(), 3900);
}

function render() {
  if (!state) return;
  renderMetrics();
  renderFleet();
  renderInventory();
  renderRequests();
  renderMap();
  renderEvents();
  renderControls();
  elements["provider-label"].textContent = state.provider.toUpperCase();
  elements["temperature-display"].textContent = `${state.weather.temperature_c}°C`;
  elements["weather-condition"].textContent = state.weather.condition;
  elements["humidity-display"].textContent = `${state.weather.humidity}%`;
  elements["wind-speed"].textContent = state.weather.wind_kph;
  elements["last-updated"].textContent = `Last synced ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
}

function renderMetrics() {
  elements["metric-active"].innerHTML = `${state.metrics.active_requests}<small> requests</small>`;
  elements["metric-delivered"].innerHTML = `${state.metrics.delivered}<small> consignments</small>`;
  elements["metric-fleet"].innerHTML = `${state.metrics.fleet_utilization}<small>%</small>`;
  elements["metric-response"].innerHTML = `${state.metrics.average_response}<small> min</small>`;
  const active = state.vehicles.filter((vehicle) => vehicle.status === "En route").length;
  elements["fleet-count"].textContent = `${String(active).padStart(2, "0")} / 08 ACTIVE`;
  elements["fleet-progress"].style.width = `${state.metrics.fleet_utilization}%`;
  elements["map-vehicle-count"].textContent = active;
  elements["map-supplier-count"].textContent = String(state.suppliers.length).padStart(2, "0");
  elements["map-camp-count"].textContent = String(state.camps.length).padStart(2, "0");
  elements["fleet-summary"].textContent = `${String(state.vehicles.length).padStart(2, "0")} UNITS`;
}

function renderFleet() {
  const active = state.vehicles.filter((vehicle) => vehicle.status === "En route").length;
  elements["play-detail"].textContent = state.paused ? "Simulation paused" : `Agents active · every ${(2.5 / state.speed).toFixed(1)}s`;
  elements["play-title"].textContent = active ? `${active} vehicles in motion` : "Autonomous dispatch";
  elements["fleet-list"].innerHTML = state.vehicles.map((vehicle) => {
    const requestInfo = vehicle.request_id ? `Delivering ${vehicle.request_id}` : `${vehicle.type} · standby`;
    return `<div class="fleet-row">
      <span class="fleet-glyph">${vehicleGlyph[vehicle.type] || "▰"}</span>
      <span><b>${esc(vehicle.id)}</b><small>${esc(requestInfo)}</small></span>
      ${vehicle.status === "En route"
        ? `<span class="fleet-progress"><b>${vehicle.progress}%</b><small>EN ROUTE</small></span>`
        : `<span class="fleet-standby">STANDBY</span>`}
    </div>`;
  }).join("");
}

function renderInventory() {
  const aggregate = Object.fromEntries(Object.keys(resourceMeta).map((key) => [key, 0]));
  for (const supplier of state.suppliers) {
    for (const resource of Object.keys(aggregate)) aggregate[resource] += supplier.stock[resource];
  }
  elements["inventory-list"].innerHTML = Object.entries(resourceMeta).map(([key, meta]) => {
    const amount = aggregate[key];
    const low = amount < 300;
    return `<div class="inventory-row">
      <span class="inventory-icon">${meta.icon}</span>
      <span class="inventory-copy"><b>${meta.label}</b><small>Across 4 regional depots</small></span>
      <span class="inventory-value${low ? " inventory-low" : ""}">${formatNumber(amount)}<small>${meta.unit} available</small></span>
    </div>`;
  }).join("");
  elements["inventory-time"].textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function renderRequests() {
  const rank = { Critical: 0, High: 1, Moderate: 2 };
  const visible = [...state.requests].sort((a, b) => rank[a.urgency] - rank[b.urgency] || b.created_tick - a.created_tick).slice(0, 6);
  const pending = state.requests.filter((item) => item.status !== "Delivered").length;
  elements["request-total"].textContent = `${String(pending).padStart(2, "0")} OPEN`;
  elements["request-list"].innerHTML = visible.map((item) => {
    const camp = state.camps.find((entry) => entry.id === item.camp_id);
    const tone = item.urgency.toLowerCase();
    return `<div class="request-row">
      <span class="urgency-dot ${tone}"></span>
      <span class="request-copy"><b>${esc(item.id)} · ${esc(item.urgency)}</b><small>${esc(camp ? camp.area : "Relief camp")} · ${esc(resourceMeta[item.resource]?.label || item.resource)}</small></span>
      <span class="request-status ${item.status === "In transit" ? "transit" : item.status === "Delivered" ? "delivered" : ""}">${item.status === "In transit" ? "EN ROUTE" : item.status === "Delivered" ? "DELIVERED" : "OPEN"}</span>
    </div>`;
  }).join("");
}

function renderMap() {
  const { suppliers, camps, vehicles, hazards } = state;
  for (const id of ["hazard-layer", "route-layer", "camp-layer", "supplier-layer", "vehicle-layer"]) {
    elements[id].replaceChildren();
  }

  for (const hazard of hazards) {
    const points = hazard.polygon.map((point) => {
      const { x, y } = project(point);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");
    const center = project(hazard);
    const polygon = svgElement("polygon", { points, class: "hazard-area" });
    const hatch = svgElement("polygon", { points, class: "hazard-hatch" });
    const pulse = svgElement("circle", { cx: center.x, cy: center.y, r: 25, class: "hazard-pulse" });
    const marker = svgElement("text", { x: center.x + 15, y: center.y - 12, class: "hazard-label" });
    marker.textContent = "⚠ FLOOD · HIGHWAY 4";
    elements["hazard-layer"].append(polygon, hatch, pulse, marker);
  }

  for (const vehicle of vehicles) {
    if (vehicle.status !== "En route" || !vehicle.route.length) continue;
    const path = svgElement("polyline", {
      points: vehicle.route.map((point) => {
        const { x, y } = project(point);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" "),
      class: "route-line",
      "marker-end": "url(#routeArrow)"
    });
    elements["route-layer"].append(path);
  }

  const urgencyRank = { Critical: 0, High: 1, Moderate: 2 };
  for (const camp of camps) {
    const active = state.requests.filter((item) => item.camp_id === camp.id && item.status !== "Delivered");
    const urgent = active.sort((a, b) => urgencyRank[a.urgency] - urgencyRank[b.urgency])[0];
    const attrs = coordinateAttrs(camp);
    const group = svgElement("g", { ...attrs, class: `camp-marker ${urgent?.urgency.toLowerCase() || "moderate"}`, tabindex: "0" });
    group.append(svgElement("circle", { r: "8" }), svgElement("circle", { r: "13", class: "camp-ring" }));
    const idText = svgElement("text", { x: "13", y: "3" });
    idText.textContent = camp.id.slice(-2);
    group.append(idText);
    group.addEventListener("mouseenter", (event) => showTooltip(event, camp.name, `${camp.area} · ${active.length ? `${active.length} active SOS` : "No open requests"}`));
    group.addEventListener("mouseleave", hideTooltip);
    elements["camp-layer"].append(group);
    const label = svgElement("text", {
      ...attrs, x: (Number(attrs.x) + 11).toFixed(1), y: (Number(attrs.y) + 20).toFixed(1), class: "camp-label"
    });
    label.textContent = camp.area.toUpperCase();
    elements["camp-layer"].append(label);
  }

  for (const supplier of suppliers) {
    const attrs = coordinateAttrs(supplier);
    const group = svgElement("g", { ...attrs, class: "supplier-marker", tabindex: "0" });
    group.append(svgElement("circle", { r: "8" }), svgElement("circle", { r: "13" }));
    group.addEventListener("mouseenter", (event) => {
      const inventory = Object.entries(supplier.stock).map(([key, value]) => `${resourceMeta[key].label}: ${formatNumber(value)}`).join(" · ");
      showTooltip(event, supplier.name, inventory);
    });
    group.addEventListener("mouseleave", hideTooltip);
    elements["supplier-layer"].append(group);
    const label = svgElement("text", { x: (Number(attrs.x) + 12).toFixed(1), y: (Number(attrs.y) - 10).toFixed(1), class: "supplier-label" });
    label.textContent = supplier.area.toUpperCase();
    elements["supplier-layer"].append(label);
  }

  for (const vehicle of vehicles) {
    if (vehicle.status !== "En route" || !vehicle.position) continue;
    const attrs = coordinateAttrs(vehicle.position);
    const group = svgElement("g", { ...attrs, class: "vehicle-marker" });
    group.append(svgElement("circle", { r: "5" }));
    const id = svgElement("text", { x: "9", y: "3" });
    id.textContent = vehicle.id;
    group.append(id);
    elements["vehicle-layer"].append(group);
  }
}

function showTooltip(event, title, detail) {
  const bounds = elements["map-stage"].getBoundingClientRect();
  elements["map-tooltip"].innerHTML = `<b>${esc(title)}</b><small>${esc(detail)}</small>`;
  elements["map-tooltip"].hidden = false;
  elements["map-tooltip"].style.left = `${Math.max(8, Math.min(event.clientX - bounds.left + 12, bounds.width - 210))}px`;
  elements["map-tooltip"].style.top = `${Math.max(60, Math.min(event.clientY - bounds.top + 10, bounds.height - 70))}px`;
}

function hideTooltip() {
  elements["map-tooltip"].hidden = true;
}

function renderEvents() {
  const recent = events.filter((event) => event.id > feedClearedThrough);
  const filtered = recent.filter((event) => {
    if (currentFilter === "agents") return ["Sentinel", "Inventory", "Pathfinder", "Dispatcher"].includes(event.agent);
    if (currentFilter === "alerts") return ["hazard", "warning"].includes(event.kind);
    return true;
  }).slice(-45).reverse();
  elements["event-count"].textContent = String(recent.length).padStart(2, "0");
  elements["event-feed"].innerHTML = filtered.length ? filtered.map((event) => `
    <article class="event-item" data-kind="${esc(event.kind)}" data-agent="${esc(event.agent)}">
      <div class="event-meta"><span class="event-agent">[ ${esc(event.agent)} ]</span><time class="event-time">${esc(event.time)}</time></div>
      <p>${esc(event.message)}</p>
    </article>
  `).join("") : `<div class="feed-loading">No matching agent events.</div>`;
}

function renderControls() {
  elements["sim-state"].textContent = state.paused ? "PAUSED" : "RUNNING";
  elements["sim-indicator"].parentElement.classList.toggle("paused", state.paused);
  elements["play-icon"].textContent = state.paused ? "▶" : "Ⅱ";
  elements["play-toggle"].setAttribute("aria-label", state.paused ? "Resume simulation" : "Pause simulation");
  elements["speed-select"].value = String(state.speed);
}

function mergeState(nextState) {
  const previous = seenEventIds;
  state = nextState;
  events = nextState.events || [];
  seenEventIds = new Set(events.map((event) => event.id));
  if (previous.size) {
    for (const event of events.filter((item) => !previous.has(item.id))) {
      if (event.kind === "hazard" || event.kind === "dispatch") announce(event.message);
    }
  }
  render();
}

async function refreshState() {
  try {
    mergeState(await request("/api/state"));
  } catch (error) {
    elements["last-updated"].textContent = "Command network connection lost";
    console.error(error);
  }
}

function startEventStream() {
  const stream = new EventSource("/api/events");
  stream.addEventListener("message", (message) => {
    try {
      const event = JSON.parse(message.data);
      if (events.some((item) => item.id === event.id)) return;
      events.push(event);
      if (events.length > 80) events = events.slice(-80);
      renderEvents();
      window.clearTimeout(refreshTimer);
      refreshTimer = window.setTimeout(refreshState, 160);
    } catch (error) {
      console.error("Could not parse an agent event.", error);
    }
  });
  stream.onerror = () => {
    elements["last-updated"].textContent = "Reconnecting to command network…";
  };
}

async function performAction(action, button) {
  if (button) button.disabled = true;
  try {
    mergeState(await request("/api/action", { action }));
    const labels = {
      flood: "Flash-flood scenario injected.",
      sos: "Critical SOS scenario injected.",
      deplete: "Supplier-stock depletion scenario injected.",
      reset: "Simulation reset. Fleet and warehouses are back online."
    };
    announce(labels[action] || "Command executed.");
  } catch (error) {
    announce(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

function bindControls() {
  document.querySelectorAll(".scenario-button").forEach((button) => {
    button.addEventListener("click", () => performAction(button.dataset.action, button));
  });
  elements["play-toggle"].addEventListener("click", async () => {
    if (!state) return;
    try {
      mergeState(await request("/api/action", { action: "controls", paused: !state.paused }));
    } catch (error) {
      announce(error.message, true);
    }
  });
  elements["speed-select"].addEventListener("change", async (event) => {
    try {
      mergeState(await request("/api/action", { action: "controls", speed: Number(event.target.value) }));
    } catch (error) {
      announce(error.message, true);
    }
  });
  elements["reset-button"].addEventListener("click", () => performAction("reset"));
  document.querySelectorAll(".filter-chip").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".filter-chip").forEach((item) => item.classList.toggle("selected", item === button));
      currentFilter = button.dataset.filter;
      renderEvents();
    });
  });
  document.getElementById("clear-feed").addEventListener("click", () => {
    feedClearedThrough = Math.max(feedClearedThrough, ...events.map((event) => event.id), 0);
    renderEvents();
  });
  elements["briefing-button"].addEventListener("click", async () => {
    elements["briefing-copy"].textContent = "Requesting a fresh operational summary…";
    elements["briefing-source"].textContent = "CONTACTING SWARM INTELLIGENCE";
    elements["briefing-dialog"].showModal();
    try {
      const result = await request("/api/briefing", {});
      elements["briefing-copy"].textContent = result.briefing;
      elements["briefing-source"].textContent = `GENERATED BY ${result.provider.toUpperCase()} · CURRENT SIMULATION STATE`;
    } catch (error) {
      elements["briefing-copy"].textContent = error.message;
      elements["briefing-source"].textContent = "BRIEFING UNAVAILABLE · SEE SERVER ERROR";
    }
  });
  elements["map-expand"].addEventListener("click", () => {
    document.querySelector(".map-panel").classList.toggle("fullscreen");
  });
  document.getElementById("map-recenter").addEventListener("click", () => {
    mapScale = 1;
    elements["map-svg"].style.transform = "scale(1)";
  });
  document.getElementById("zoom-in").addEventListener("click", () => changeZoom(0.1));
  document.getElementById("zoom-out").addEventListener("click", () => changeZoom(-0.1));
}

function changeZoom(delta) {
  mapScale = Math.min(1.5, Math.max(0.9, mapScale + delta));
  elements["map-svg"].style.transform = `scale(${mapScale})`;
  elements["map-svg"].style.transformOrigin = "center";
}

function updateClock() {
  document.getElementById("clock").textContent = new Date().toLocaleTimeString([], {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  });
}

async function initialize() {
  bindControls();
  updateClock();
  window.setInterval(updateClock, 1000);
  await refreshState();
  startEventStream();
  window.setInterval(refreshState, 5000);
}

initialize();
