// Pure helpers (no DOM, no fetch), unit-tested with `node --test`.

export const DEFAULT_STATE = Object.freeze({
  home: "",            // postcode or locality, the distance starting point
  maxKm: "",           // only jobs within this distance of home
  location: "",        // text in the job location
  sort: "date",        // "date" (newest first) or "distance" (nearest first)
  companies: [],       // employers ticked one by one; with categories empty = all
  categories: [],      // employer groups ticked as a whole: every employer in them, also ones added later
  includeClosed: false,
  labels: [],          // label filters "question:answer"; jobs not labelled yet always show
});

/** Page state from the URL query, so a reload or a shared link keeps the filters. */
export function stateFromSearch(search) {
  const p = new URLSearchParams(search);
  const sort = p.get("sort") === "distance" ? "distance" : "date";
  return {
    home: p.get("home") ?? "",
    maxKm: p.get("max_km") ?? "",
    location: p.get("location") ?? "",
    sort,
    companies: p.getAll("company"),
    categories: p.getAll("category"),
    includeClosed: p.get("include_closed") === "true",
    labels: p.getAll("label"),
  };
}

/** URL query for the page; defaults are left out to keep links short. Like the API
 *  query, distance options only count when there is a starting point. */
export function stateToSearch(state) {
  const p = new URLSearchParams();
  const home = state.home.trim();
  if (home) {
    p.set("home", home);
    if (String(state.maxKm).trim()) p.set("max_km", String(state.maxKm).trim());
    if (state.sort !== "date") p.set("sort", state.sort);
  }
  if (state.location.trim()) p.set("location", state.location.trim());
  for (const c of state.companies) p.append("company", c);
  for (const c of state.categories) p.append("category", c);
  if (state.includeClosed) p.set("include_closed", "true");
  for (const l of state.labels) p.append("label", l);
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** Query for GET /api/jobs. Distance options are only sent with a starting point,
 *  since the API rejects them otherwise. */
export function jobsQuery(state, limit = 1000) {
  const p = new URLSearchParams({ limit: String(limit) });
  const home = state.home.trim();
  if (home) {
    p.set("home", home);
    if (String(state.maxKm).trim()) p.set("max_km", String(state.maxKm).trim());
    if (state.sort === "distance") p.set("sort", "distance");
  }
  if (state.location.trim()) p.set("location", state.location.trim());
  for (const c of state.companies) p.append("company", c);
  for (const c of state.categories) p.append("category", c);
  if (state.includeClosed) p.set("include_closed", "true");
  for (const l of state.labels) p.append("label", l);
  return p.toString();
}

/** API path of one job. Ids are encoded as a whole: Workday ids contain "/". */
export function jobPath(company, jobId) {
  return `/api/jobs/${encodeURIComponent(company)}/${encodeURIComponent(jobId)}`;
}

/** "3 Oct 2026" */
export function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "just now", "5 min ago", "3 h ago", "2 days ago" */
export function formatAge(iso, now = new Date()) {
  if (!iso) return "never";
  const minutes = Math.round((now - new Date(iso)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

export function formatKm(km) {
  return km === null || km === undefined ? "" : `${km.toFixed(1)} km`;
}

const SWISS = /,\s*(Switzerland|Schweiz|Suisse|Svizzera)$/i;
export const LOCATIONS_SHOWN = 2;

/** A job location for the table: at most LOCATIONS_SHOWN places (Swiss ones first)
 *  and "+N more"; `full` is the whole list, for the tooltip ("" when nothing is cut). */
export function shortLocation(location, shown = LOCATIONS_SHOWN) {
  const places = (location || "").split(" / ").filter(Boolean);
  if (places.length <= shown) return { text: location || "", full: "" };
  const swiss = places.filter((p) => SWISS.test(p));
  const ordered = [...swiss, ...places.filter((p) => !SWISS.test(p))];
  return { text: `${ordered.slice(0, shown).join(" / ")} +${places.length - shown} more`, full: places.join("\n") };
}

export function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

// --- labels ----------------------------------------------------------------------

/** Names shown for the label questions; unknown questions fall back to their key. */
export const QUESTION_NAMES = {
  seniority: "Seniority",
  people_management: "Manages people",
  job_family: "Job family",
  computer_engineering: "Computer engineering",
  employment_type: "Contract",
  french_required: "Requires French",
  german_required: "Requires German",
  english_required: "Requires English",
  work_model: "Work model",
};

const OPTION_NAMES = {
  software_it: "software / IT", data_ai: "data / AI", engineering_technical: "engineering",
  science_research: "science / research", health_social: "health / social", customer_service: "customer service",
  marketing_design: "marketing / design", corporate_functions: "corporate functions",
  production_supply_chain: "production / supply chain", fixed_term: "fixed term", on_site: "on site",
  not_stated: "not stated",
};

export function questionName(key) {
  return QUESTION_NAMES[key] ?? key.replaceAll("_", " ");
}

export function optionName(key) {
  return OPTION_NAMES[key] ?? key.replaceAll("_", " ");
}

/** One-click combinations of label filters. Each toggles its own filters on or off,
 *  so several can be combined ("IT jobs" + "No German needed"). */
export const QUICK_FILTERS = [
  { name: "IT jobs", labels: ["computer_engineering:yes"] },
  { name: "Entry level", labels: ["seniority:junior"] },
  { name: "No German needed", labels: ["german_required:no"] },
  { name: "Permanent", labels: ["employment_type:permanent"] },
  { name: "Hybrid or remote", labels: ["work_model:hybrid", "work_model:remote"] },
  { name: "Team lead roles", labels: ["people_management:yes"] },
];

/** Quick filters whose questions and answers all exist in the current question set
 *  (questions as in GET /api/labels). */
export function availableQuickFilters(questions) {
  const known = new Set(questions.flatMap((q) => q.options.map((o) => `${q.key}:${o.key}`)));
  return QUICK_FILTERS.filter((f) => f.labels.every((l) => known.has(l)));
}

export function quickFilterActive(labels, filter) {
  return filter.labels.every((l) => labels.includes(l));
}

/** The label filters after clicking a quick filter: off if it was on, else on. */
export function toggleQuickFilter(labels, filter) {
  if (quickFilterActive(labels, filter)) return labels.filter((l) => !filter.labels.includes(l));
  return [...labels, ...filter.labels.filter((l) => !labels.includes(l))];
}

/** The label filters with one question:answer switched on or off. */
export function toggleLabel(labels, value, on) {
  const rest = labels.filter((l) => l !== value);
  return on ? [...rest, value] : rest;
}

export const UNSURE_BELOW = 0.6; // answers less likely than this are shown as unsure

/** Short tags for a job row: the answers that tell jobs apart, not the common defaults
 *  (permanent contract, work model not stated, "no"). null labels: not labelled yet. */
export function labelTags(labels) {
  if (!labels) return [{ text: "not labelled yet", unsure: true, title: "Labelled at the next refresh" }];
  const tags = [];
  const add = (key, text) => {
    const l = labels[key];
    if (!l) return;
    const p = l.probability;
    tags.push({ text, unsure: p !== null && p !== undefined && p < UNSURE_BELOW,
                title: `${questionName(key)}: ${optionName(l.answer)}${p === null || p === undefined ? "" : ` (${Math.round(p * 100)}%)`}` });
  };
  const answer = (key) => labels[key]?.answer;
  if (answer("seniority")) add("seniority", optionName(answer("seniority")));
  if (answer("job_family")) add("job_family", optionName(answer("job_family")));
  if (answer("computer_engineering") === "yes") add("computer_engineering", "computer engineering");
  if (answer("people_management") === "yes") add("people_management", "manages people");
  const contract = answer("employment_type");
  if (contract && contract !== "permanent") add("employment_type", optionName(contract));
  const model = answer("work_model");
  if (model && model !== "not_stated") add("work_model", optionName(model));
  for (const [key, code] of [["french_required", "FR"], ["german_required", "DE"], ["english_required", "EN"]]) {
    if (answer(key) === "yes") add(key, code);
  }
  return tags;
}

/** The job's link if it is a web address; null otherwise (the server already drops
 *  others, this is a second check, as a `javascript:` link would run in our page). */
export function webLink(url) {
  try {
    return ["http:", "https:"].includes(new URL(url).protocol) ? url : null;
  } catch {
    return null;
  }
}

// --- employers -------------------------------------------------------------------

/** [{company, label}] sorted by display name, accents and case ignored ("État" sorts as "Etat"). */
export function sortEmployers(employers) {
  return [...employers].sort((a, b) => a.label.localeCompare(b.label, "fr", { sensitivity: "base" }));
}

/** The dropdown's groups: [{category, label, companies: [{company, label}]}], in config
 *  order, employers sorted by name. Employers without a known category go to "Other"
 *  (category null) at the end; categories only in the URL get an empty group, so the
 *  filter can still be undone. */
export function employerGroups(companies, categories, selectedCategories = []) {
  const known = new Set(categories.map((c) => c.category));
  const groups = [
    ...categories,
    ...selectedCategories.filter((c) => !known.has(c)).map((c) => ({ category: c, label: c })),
  ].map(({ category, label }) => ({
    category, label, companies: sortEmployers(companies.filter((c) => c.category === category)),
  }));
  const other = sortEmployers(companies.filter((c) => !known.has(c.category)));
  if (other.length) groups.push({ category: null, label: "Other", companies: other });
  return groups;
}

/** "all", "some" or "none" of a group's employers selected. */
export function groupState(state, group) {
  if (group.category !== null && state.categories.includes(group.category)) return "all";
  const ticked = group.companies.filter((c) => state.companies.includes(c.company)).length;
  if (ticked === 0) return "none";
  return ticked === group.companies.length && group.category === null ? "all" : "some";
}

/** {companies, categories} after ticking or unticking a whole group. A group with a
 *  category is kept as that category; "Other" ticks its employers one by one. */
export function toggleGroup(state, group, checked) {
  const members = new Set(group.companies.map((c) => c.company));
  const companies = state.companies.filter((c) => !members.has(c));
  let categories = state.categories.filter((c) => c !== group.category);
  if (checked) {
    if (group.category === null) return { companies: [...companies, ...members], categories };
    categories = [...categories, group.category];
  }
  return { companies, categories };
}

/** {companies, categories} after ticking or unticking one employer. Unticking one in a
 *  ticked group keeps the rest of the group ticked; ticking the last one of a group
 *  turns it into the whole group. */
export function toggleCompany(state, groups, company, checked) {
  const group = groups.find((g) => g.companies.some((c) => c.company === company));
  let { companies, categories } = state;
  if (checked) {
    companies = companies.includes(company) ? companies : [...companies, company];
    if (group && group.category !== null && group.companies.every((c) => companies.includes(c.company))) {
      return toggleGroup({ companies, categories }, group, true);
    }
    return { companies, categories };
  }
  if (group && group.category !== null && categories.includes(group.category)) {
    categories = categories.filter((c) => c !== group.category);
    companies = [...companies, ...group.companies.map((c) => c.company).filter((c) => c !== company)];
  }
  return { companies: companies.filter((c) => c !== company), categories };
}

/** The closed dropdown's text: ticked groups by name, then single employers; nothing
 *  ticked means no filter. */
export function employersSummary(state, groups) {
  const groupLabel = Object.fromEntries(groups.map((g) => [g.category, g.label]));
  const companyLabel = Object.fromEntries(groups.flatMap((g) => g.companies.map((c) => [c.company, c.label])));
  const names = [
    ...state.categories.map((c) => groupLabel[c] ?? c),
    ...state.companies.map((c) => companyLabel[c] ?? c),
  ];
  if (!names.length) return "All";
  if (names.length <= 3) return names.join(", ");
  return `${names.slice(0, 2).join(", ")} +${names.length - 2} more`;
}

/** One line for the folded filters on narrow screens, e.g. "1020 · 60 km · IT jobs":
 *  active quick filters by name, other label filters counted. `employers` is the
 *  dropdown's text (employersSummary), "All" meaning no filter. */
export function filtersSummary(state, employers = "All") {
  const parts = [];
  if (state.home) parts.push(state.maxKm ? `${state.home} · ${state.maxKm} km` : state.home);
  if (state.location) parts.push(`in ${state.location}`);
  if (employers && employers !== "All") parts.push(employers);
  const quick = QUICK_FILTERS.filter((f) => quickFilterActive(state.labels, f));
  const covered = new Set(quick.flatMap((f) => f.labels));
  const others = state.labels.filter((l) => !covered.has(l)).length;
  parts.push(...quick.map((f) => f.name));
  if (others) parts.push(`${others} label filter${others === 1 ? "" : "s"}`);
  if (state.includeClosed) parts.push("incl. closed");
  if (state.sort === "distance") parts.push("nearest first");
  return parts.join(" · ") || "none";
}

/** The banner while a refresh is crawling, from /api/status: the employer being
 *  crawled and its position in the run, once the batch has reported one. */
export function crawlingText(s, now = new Date()) {
  const where = s.refresh_current && s.refresh_total
    ? `${s.refresh_current} (${s.refresh_done}/${s.refresh_total})` : "all employers";
  return `Fetching new jobs from ${where}, started ${formatAge(s.refresh_started_at, now)}. ` +
    "New jobs are labelled afterwards; the list updates when it's done.";
}

/** The status line's "where it runs", from /api/status `running.where`. */
export function runtimeText(where) {
  return { kubernetes: "on Kubernetes", container: "in a container", local: "running locally" }[where] ?? where;
}

/** The whole ad as plain text, for the copy button: title, employer and place, link,
 *  then the ad text as shown. */
export function adText(job, description) {
  const head = [job.title, [job.company_label, job.location].filter(Boolean).join(" · "), webLink(job.url)];
  return [...head.filter(Boolean), "", (description || "").trim()].join("\n");
}
