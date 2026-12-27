// Page logic: filters <-> URL, job list, background refresh and labelling. Job data
// is always inserted with textContent, never as HTML.

import {
  adText, availableQuickFilters, crawlingText, debounce, employerGroups, employersSummary, filtersSummary, formatAge, formatDate, formatKm, groupState,
  jobPath, jobsQuery, labelTags, optionName, questionName, quickFilterActive, runtimeText, shortLocation,
  stateFromSearch, stateToSearch, toggleCompany, toggleGroup, toggleLabel, toggleQuickFilter, webLink,
} from "./lib.js";

const POLL_MS = 5000;
const $ = (id) => document.getElementById(id);

let state = stateFromSearch(window.location.search);
let lastStatus = null;
let jobsRequest = 0; // number of the latest /api/jobs request; older answers are dropped
let pollTimer = null;
let labelQuestions = []; // from /api/labels; empty when labels are not configured
let employerList = { companies: [], categories: [] }; // from /api/status
let groups = [];          // the employer dropdown's groups, see employerGroups()
const collapsed = new Set(); // groups folded in the dropdown (all start open)

async function api(path, options = {}) {
  // the server only accepts POSTs with this header: other websites can't send it
  const resp = await fetch(path, { ...options, headers: { "X-Jobseeker": "1", ...options.headers } });
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (HTTP ${resp.status})`);
  }
  return body;
}

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// --- filters ---------------------------------------------------------------------

function showControls() {
  $("home").value = state.home;
  $("max-km").value = state.maxKm;
  $("location").value = state.location;
  $("sort").value = state.sort;
  $("include-closed").checked = state.includeClosed;
  updateDistanceControls();
}

function readControls() {
  state = {
    home: $("home").value,
    maxKm: $("max-km").value,
    location: $("location").value,
    sort: $("sort").value,
    companies: state.companies, // kept in sync by the employer dropdown itself
    categories: state.categories,
    includeClosed: $("include-closed").checked,
    labels: state.labels, // kept in sync by the label controls themselves
  };
}

/** Distance and "nearest first" only make sense with a starting point. */
function updateDistanceControls() {
  const hasHome = $("home").value.trim() !== "";
  $("max-km").disabled = !hasHome;
  $("sort").querySelector('option[value="distance"]').disabled = !hasHome;
  if (!hasHome && $("sort").value === "distance") $("sort").value = "date";
}

function onFiltersChanged() {
  updateDistanceControls();
  readControls();
  window.history.replaceState(null, "", window.location.pathname + stateToSearch(state));
  showFiltersSummary();
  loadJobs();
}

/** Narrow screens: the filters fold behind a bar that says which ones are active.
 *  On wide screens the bar is hidden and the fold has no effect (style.css). */
function showFiltersSummary() {
  $("filters-summary").textContent = filtersSummary(state, employersSummary(state, groups));
}

function toggleFilters() {
  const folded = $("filters").classList.toggle("folded");
  $("filters-toggle").setAttribute("aria-expanded", String(!folded));
}

/** The employer dropdown: a group per category, each with a checkbox for the whole group
 *  (partly ticked when only some of its employers are) and a fold button, then one
 *  checkbox per employer. Companies only in the URL (no longer crawled) keep a box
 *  under "Other", so the filter can be undone. */
function buildCompanyFilter(status) {
  employerList = {
    companies: status.companies.map(({ company, label, category }) => ({ company, label, category })),
    categories: status.categories ?? [],
  };
  showCompanyFilter();
}

function showCompanyFilter() {
  const known = new Set(employerList.companies.map((c) => c.company));
  const extra = state.companies.filter((c) => !known.has(c)).map((c) => ({ company: c, label: c, category: null }));
  groups = employerGroups([...employerList.companies, ...extra], employerList.categories, state.categories);
  // rebuilt on every change: keep the keyboard focus and the scroll position
  const list = $("companies-list");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  const scroll = list.scrollTop;
  list.replaceChildren(...groups.map(groupBox));
  list.scrollTop = scroll;
  if (focused) list.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus();
  showCompanySummary();
}

function groupBox(group) {
  const key = group.category ?? "";
  const tick = groupState(state, group);
  const all = el("input", { type: "checkbox", checked: tick === "all", indeterminate: tick === "some" });
  all.dataset.key = `group:${key}`;
  all.addEventListener("change", () => setCompanies(toggleGroup(state, group, all.checked)));
  const open = !collapsed.has(key);
  const fold = el("button", { type: "button", className: "link fold", textContent: open ? "▾" : "▸",
                              title: open ? "Fold" : "Unfold" });
  fold.dataset.key = `fold:${key}`;
  fold.setAttribute("aria-label", group.label);
  fold.setAttribute("aria-expanded", String(open));
  // folds in place (no rebuild of the list)
  fold.addEventListener("click", () => {
    const nowOpen = collapsed.has(key);
    if (nowOpen) collapsed.delete(key); else collapsed.add(key);
    members.hidden = !nowOpen;
    fold.textContent = nowOpen ? "▾" : "▸";
    fold.title = nowOpen ? "Fold" : "Unfold";
    fold.setAttribute("aria-expanded", String(nowOpen));
  });
  const count = el("span", { className: "muted", textContent: ` ${group.companies.length}` });
  const header = el("div", { className: "group-header" }, fold,
    el("label", { className: "check" }, all, ` ${group.label}`, count));
  const boxes = group.companies.map(({ company, label }) => {
    const ticked = state.companies.includes(company) || (group.category !== null && state.categories.includes(group.category));
    const input = el("input", { type: "checkbox", value: company, checked: ticked });
    input.dataset.key = `company:${company}`;
    input.addEventListener("change", () => setCompanies(toggleCompany(state, groups, company, input.checked)));
    return el("label", { className: "check" }, input, ` ${label}`);
  });
  const members = el("div", { className: "group-members", hidden: !open }, ...boxes);
  return el("div", { className: "group" }, header, members);
}

function setCompanies({ companies, categories }) {
  state = { ...state, companies, categories };
  showCompanyFilter();
  onFiltersChanged();
}

function showCompanySummary() {
  $("companies-summary").textContent = employersSummary(state, groups);
  showFiltersSummary();
  $("companies-actions").hidden = !state.companies.length && !state.categories.length;
}

function clearCompanies() {
  setCompanies({ companies: [], categories: [] });
}

/** Close the dropdown on a click outside it, or on Esc. */
function closeDropdownOutside(dropdown) {
  document.addEventListener("click", (e) => {
    // the path as it was when the click started: a handler may have replaced the clicked element by now
    if (dropdown.open && !e.composedPath().includes(dropdown)) dropdown.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && dropdown.open) {
      dropdown.open = false;
      dropdown.querySelector("summary").focus();
    }
  });
}

// --- label filters ---------------------------------------------------------------

/** Checkboxes for choice questions, any/yes/no for yes/no questions, and the quick
 *  filters; built from /api/labels so they follow labels.toml. */
function buildLabelFilters(questions) {
  labelQuestions = questions;
  const groups = questions.map((q) => {
    if (q.type === "noul") {
      const select = el("select", { name: q.key },
        el("option", { value: "", textContent: "any" }),
        el("option", { value: `${q.key}:yes`, textContent: "yes" }),
        el("option", { value: `${q.key}:no`, textContent: "no" }));
      select.addEventListener("change", () => {
        let labels = state.labels.filter((l) => !l.startsWith(`${q.key}:`));
        if (select.value) labels = [...labels, select.value];
        setLabels(labels);
      });
      return el("label", { title: q.instructions }, `${questionName(q.key)} `, select);
    }
    const box = el("fieldset", { className: "label-group" }, el("legend", { textContent: questionName(q.key), title: q.instructions }));
    for (const o of q.options) {
      const value = `${q.key}:${o.key}`;
      const input = el("input", { type: "checkbox", value });
      input.addEventListener("change", () => setLabels(toggleLabel(state.labels, value, input.checked)));
      box.append(el("label", { className: "check", title: o.description }, input, ` ${optionName(o.key)}`));
    }
    return box;
  });
  $("label-groups").replaceChildren(...groups);

  const quick = $("quick");
  quick.querySelectorAll("button.quick-filter").forEach((b) => b.remove());
  for (const f of availableQuickFilters(questions)) {
    const button = el("button", { type: "button", className: "quick-filter", textContent: f.name, title: f.labels.join(", ") });
    button.dataset.labels = JSON.stringify(f.labels);
    button.addEventListener("click", () => setLabels(toggleQuickFilter(state.labels, f)));
    $("clear-labels").before(button);
  }
  quick.hidden = $("label-filters").hidden = questions.length === 0;
  showLabelControls();
}

/** Controls follow state.labels (after a quick filter, a URL, a checkbox). */
function showLabelControls() {
  document.querySelectorAll("#label-groups input[type=checkbox]").forEach((i) => { i.checked = state.labels.includes(i.value); });
  document.querySelectorAll("#label-groups select").forEach((s) => {
    s.value = state.labels.find((l) => l.startsWith(`${s.name}:`)) ?? "";
  });
  document.querySelectorAll("#quick button.quick-filter").forEach((b) => {
    b.classList.toggle("active", quickFilterActive(state.labels, { labels: JSON.parse(b.dataset.labels) }));
  });
  $("clear-labels").hidden = state.labels.length === 0;
  $("label-count").textContent = state.labels.length ? `(${state.labels.length} active)` : "";
}

function setLabels(labels) {
  state.labels = labels;
  showLabelControls();
  onFiltersChanged();
}

function showFilterError(message) {
  $("filter-error").textContent = message;
  $("filter-error").hidden = !message;
}

// --- job list --------------------------------------------------------------------

async function loadJobs() {
  const request = ++jobsRequest;
  let data;
  try {
    data = await api(`/api/jobs?${jobsQuery(state)}`);
  } catch (e) {
    if (request === jobsRequest) showFilterError(e.message);
    return;
  }
  if (request !== jobsRequest) return; // a newer filter change is already on its way
  showFilterError("");
  renderJobs(data);
}

function renderJobs(data) {
  const shown = data.items.length;
  let count = `${data.total} job${data.total === 1 ? "" : "s"}`;
  if (shown < data.total) count += ` (showing ${shown})`;
  const unlabelled = labelQuestions.length ? data.items.filter((j) => !j.labels).length : 0;
  if (unlabelled) count += ` · ${unlabelled} not labelled yet`;
  if (data.home) count += ` · distances from ${data.home}`;
  $("count").textContent = count;

  const rows = data.items.map((job) => {
    const href = webLink(job.url);
    const title = el(href ? "a" : "span", { textContent: job.title || "(no title)" });
    if (href) Object.assign(title, { href, target: "_blank", rel: "noopener" });
    title.addEventListener("click", (e) => e.stopPropagation()); // open the ad, don't toggle the row
    const distance = el("td", { className: "col-distance" });
    if (data.home) {
      if (job.distance_km === null || job.distance_km === undefined) {
        distance.append(el("span", { className: "via", textContent: "distance unknown" }));
      } else {
        // A distance to the employer's default place is a guess: "≈" and "(assumed)"
        distance.append((job.distance_assumed ? "≈ " : "") + formatKm(job.distance_km),
          el("span", { className: "via", textContent: job.nearest || "" }));
      }
    }
    const row = el("tr", { className: job.open ? "job" : "job closed" },
      el("td", { className: "col-date", textContent: formatDate(job.first_seen) }),
      el("td", { className: "col-company", textContent: job.company_label }),
      el("td", {}, title, el("span", { className: "badge", textContent: "closed" }), tagsFor(job)),
      locationCell(job.location),
      distance);
    row.addEventListener("click", () => toggleDescription(row, job));
    return row;
  });
  $("jobs").querySelector("tbody").replaceChildren(...rows);
}

function locationCell(location) {
  const { text, full } = shortLocation(location);
  return el("td", { className: "col-location", textContent: text, title: full });
}

function tagsFor(job) {
  const box = el("div", { className: "tags" });
  if (!labelQuestions.length) return box;
  for (const t of labelTags(job.labels)) {
    box.append(el("span", { className: t.unsure ? "tag unsure" : "tag", textContent: t.text, title: t.title }));
  }
  return box;
}

async function toggleDescription(row, job) {
  if (row.nextElementSibling?.classList.contains("detail")) {
    row.nextElementSibling.remove();
    return;
  }
  const text = el("div", { className: "description", textContent: "Loading…" });
  const copy = el("button", { type: "button", className: "copy", title: "Copy the whole ad", disabled: true });
  copy.setAttribute("aria-label", "Copy the whole ad");
  copy.append(icon(COPY_ICON));
  row.after(el("tr", { className: "detail" }, el("td", { colSpan: 5 }, el("div", { className: "ad" }, copy, text))));
  try {
    const full = await api(jobPath(job.company, job.job_id));
    text.textContent = full.description || "(no description stored)";
    copy.disabled = false;
    copy.addEventListener("click", () => copyAd(copy, adText(job, full.description)));
  } catch (e) {
    text.textContent = `Could not load the description: ${e.message}`;
  }
}

// --- copy button ---------------------------------------------------------------------

// Two cards, the back one shifted up and left; a tick after a successful copy
const COPY_ICON = '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>';
const DONE_ICON = '<path d="M5 12.5l4.5 4.5L19 7.5"/>';

function icon(paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: "18", height: "18", fill: "none",
    stroke: "currentColor", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round" })) {
    svg.setAttribute(k, v);
  }
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = paths; // our own constant markup, never job data
  return svg;
}

async function copyAd(button, text) {
  try {
    await writeClipboard(text);
    button.replaceChildren(icon(DONE_ICON));
    button.classList.add("done");
    button.title = "Copied";
  } catch (e) {
    button.title = `Could not copy: ${e.message}`;
    button.classList.add("failed");
  }
  setTimeout(() => {
    button.replaceChildren(icon(COPY_ICON));
    button.classList.remove("done", "failed");
    button.title = "Copy the whole ad";
  }, 1500);
}

async function writeClipboard(text) {
  // The Clipboard API needs a secure context (https or localhost); over plain http on
  // another address, fall back to a hidden textarea and the older copy command.
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = el("textarea", { value: text, readOnly: true });
  area.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.append(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("the browser refused to copy");
}

// --- status and background refresh -----------------------------------------------

function renderStatus(s) {
  lastStatus = s;
  $("status-text").textContent = s.last_update
    ? `Updated ${formatAge(s.last_update)}` : "Not updated yet";
  $("status-text").title = s.last_update ? new Date(s.last_update).toLocaleString() : "";
  if (s.running) {
    $("runtime").textContent = runtimeText(s.running.where);
    $("runtime").title = s.running.detail;
    $("runtime").className = `runtime ${s.running.where}`;
    $("runtime").hidden = false;
    // the real instance runs on Kubernetes; anything else is a test server
    const test = s.running.where !== "kubernetes";
    $("test-tag").hidden = !test;
    document.title = test ? "TEST · Jobseeker" : "Jobseeker";
  }
  $("refresh").disabled = s.refresh_running;

  const banner = $("banner");
  const failed = s.companies.filter((c) => c.error);
  if (s.refresh_running && s.refresh_phase === "labelling") {
    const progress = s.refresh_total ? ` ${s.refresh_done ?? 0} of ${s.refresh_total}` : "";
    banner.textContent = `Labelling new jobs in the background:${progress}. The list updates when it's done.`;
  } else if (s.refresh_running) {
    banner.textContent = crawlingText(s);
  } else if (s.refresh_error) {
    banner.textContent = `The last update failed: ${s.refresh_error}`;
  } else if (failed.length) {
    banner.textContent = `Last update failed for ${failed.map((c) => `${c.label} (${c.error})`).join(", ")}.`;
  } else {
    banner.textContent = "";
  }
  banner.hidden = !banner.textContent;
}

async function loadStatus() {
  const s = await api("/api/status");
  renderStatus(s);
  return s;
}

function pollUntilDone() {
  if (pollTimer) return;
  pollTimer = setInterval(async () => {
    let s;
    try {
      s = await loadStatus();
    } catch {
      return; // server briefly unreachable: try again next tick
    }
    if (s.refresh_running) return;
    clearInterval(pollTimer);
    pollTimer = null;
    await loadJobs();
    if (!s.refresh_error && !s.companies.some((c) => c.error)) {
      let text;
      if (pollingFor === "label") {
        text = "Labelling finished.";
      } else {
        const fresh = s.companies.reduce((sum, c) => sum + (c.new || 0), 0);
        text = `Update finished: ${fresh} new job${fresh === 1 ? "" : "s"}.`;
      }
      if (s.refresh_note) text += ` ${s.refresh_note}.`;
      $("banner").textContent = text;
      $("banner").hidden = false;
    }
  }, POLL_MS);
}

let pollingFor = "refresh"; // what the running background job is: "refresh" or "label"

/** Label the jobs that have no labels yet, in the background (e.g. KEV was not running
 *  during the last refresh). */
async function labelNow() {
  try {
    const result = await api("/api/label", { method: "POST" });
    if (result.started) pollingFor = "label";
    const s = await loadStatus();
    if (result.started || s.refresh_running) pollUntilDone();
  } catch {
    // labels not configured or server busy: the list works without
  }
}

async function refresh(force) {
  try {
    const result = await api(`/api/refresh${force ? "?force=true" : ""}`, { method: "POST" });
    if (result.started) pollingFor = "refresh";
    const s = await loadStatus();
    if (result.started || s.refresh_running) pollUntilDone();
  } catch (e) {
    $("banner").textContent = `Could not start the update: ${e.message}`;
    $("banner").hidden = false;
  }
}

// --- start -----------------------------------------------------------------------

async function start() {
  showControls();
  const typed = debounce(onFiltersChanged, 350);
  for (const id of ["home", "max-km", "location"]) $(id).addEventListener("input", typed);
  for (const id of ["sort", "include-closed"]) $(id).addEventListener("change", onFiltersChanged);
  $("filters").addEventListener("submit", (e) => e.preventDefault());
  $("refresh").addEventListener("click", () => refresh(true));
  $("clear-labels").addEventListener("click", () => setLabels([]));
  $("companies-clear").addEventListener("click", clearCompanies);
  $("filters-toggle").addEventListener("click", toggleFilters);
  closeDropdownOutside($("companies"));
  showFiltersSummary();

  try {
    buildLabelFilters((await api("/api/labels")).questions);
  } catch {
    buildLabelFilters([]); // labels not configured: no label filters
  }
  loadJobs();
  try {
    const s = await loadStatus();
    buildCompanyFilter(s);
    if (s.refresh_running) pollUntilDone();
    else if (s.stale) await refresh(false); // older than 24 h: update (and label) in the background
    else if (s.unlabelled) await labelNow(); // up to date, but some jobs have no labels yet
  } catch (e) {
    $("status-text").textContent = `Status unavailable: ${e.message}`;
  }
  // keep "Updated 5 min ago" current
  setInterval(() => lastStatus && renderStatus(lastStatus), 60000);
}

start();
