# jobseeker

This is JobSeeker, a job search app for select Swiss based jobs with local AI categorization and geo-location.

I built this project with Claude Code, following an architecture I am familiar with and guiding the implementation accordingly. I had a few goals in mind. I wanted a job search engine for my personal use, focused on the companies and areas I am interested in. I wanted something efficient that doesn't hammer the job sites with too many requests. I wanted a local AI model supporting it and no dependency on a paid API at runtime (Claude is only used as an evaluation baseline). Finally I wanted a full stack app, backend, frontend, database, the local model, and a Kubernetes deployment, just for my own benefit to see how this would run on my hardware.

Technically, I wanted Python, FastAPI and a SQLite database because these are the things I most recently developed on myself. I can check the data directly with SQL outside the app. I settled on a simple UI with no framework because it seemed most readable to me and I wanted to keep the code manageable. I have the app working in a docker sandbox because that is where I'm developing for security reasons. The local model runs on the host, but in the long run I will move it to its own sandbox. 

There are several aspects to the application. One is obviously the job search. The second is ad categorization by local AI, using Kev. Kev is a decision model similar to TypeSafe Jev, except that it's free and runs on local hardware. The third aspect is model evaluation. I wanted to pit Kev against Claude and see how close the performance would be. It turns out a few thresholds needed to be tuned, but in the end the agreement with Claude is around 95% which isn't bad for a small local model. 

There are a few obvious limitations of course. Most of the connectors are API based, but some are just web page scrapers. Both can and will break if the site changes. That's fine for personal use, not for a commercial product. The distance to location is straight line, not a proper public transport calculation. Even within Lausanne or Geneva commute time depends on proximity to the actual train station, so straight-line is good enough. Finally the Kubernetes deployment may be overkill for the setup, however the purpose here is learning.



## Setup

Python 3.11+.

```bash
python -m venv .venv            # in this sandbox: python3 -m venv --copies .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/pip install --no-deps -e .
```

This installs the exact, tested dependency versions, the `jobseeker` command
(`python -m jobseeker` works too) and pytest.

The versions are locked in `requirements.txt` (the app; the Docker image uses it)
and `requirements-dev.txt` (plus the test tools), each with the packages' hashes.
`pyproject.toml` keeps the loose requirements. After changing those, or to take
newer versions, regenerate both files:

```bash
uv pip compile pyproject.toml --python-version 3.14 --generate-hashes --universal -o requirements.txt
uv pip compile pyproject.toml --extra dev --python-version 3.14 --generate-hashes --universal -o requirements-dev.txt
```

CI (`.github/workflows/ci.yml`) runs the tests and checks the locked versions for
known vulnerabilities with `pip-audit`, also weekly. GitHub's Dependabot alerts and
security updates are on as well: they propose a fix only when a locked version has a
published vulnerability. Routine version updates are done by hand, on purpose: a
release that is only days old is where a hijacked package would show up.

`data/` is not in git. `data/jobs.db` is created on the first `jobseeker run`.
For distance search, download swisstopo's official locality register
(*Amtliches Ortschaftenverzeichnis*, CSV, LV95) from
[swisstopo](https://www.swisstopo.admin.ch/de/amtliches-ortschaftenverzeichnis)
and save it as `data/AMTOVZ_CSV_LV95.csv`.

## Layout

```
config.toml              employers and settings (hand-edited)
places.toml              location aliases and regions (hand-edited)
labels.toml              labelling question sets and backends (hand-edited)
data/                    generated / downloaded files
  jobs.db                the job database
  AMTOVZ_CSV_LV95.csv    swisstopo locality register
jobseeker/
  __main__.py            CLI
  db.py                  storage (shared)
  places.py              locations and distance (shared)
  crawler/               fetching jobs
    runner.py            list -> diff -> fetch new, per employer
    http.py, html_text.py
    sources/             one module per career-site platform
  api/                   web API (FastAPI): app.py, refresh.py
  labeling/              question sets, /v1/systemone client, label runs, comparison
  config.py              config.toml and derived paths (shared)
tests/                   mirrors the package: tests/crawler/, tests/api/, test_places.py
frontend/
  src/                   index.html, style.css, app.js (page), lib.js (pure logic)
  tests/                 lib.test.js – `npm test` in frontend/ (Node 18+, no dependencies)
```

## How it works

1. **List** – query each site's search API with the configured filter
   (cheap: titles + IDs only, paginated).
2. **Diff** – compare listing IDs with `data/jobs.db`; known jobs just get `last_seen` bumped.
3. **Fetch** – download the full description only for new jobs, and store them.

| Company      | Platform                          | Access              |
|--------------|-----------------------------------|---------------------|
| Salesforce   | Workday                           | JSON API            |
| Philip Morris| Phenom (join.pmicareers.com)      | JSON API            |
| Nestlé       | SAP SuccessFactors Career Site    | HTML (no JSON API)  |
| Logitech     | Workday                           | JSON API            |
| Vaudoise     | vaudoise.ch list + Softgarden     | HTML + JSON-LD      |
| État de Vaud | Oracle Recruiting Cloud           | JSON API            |
| BCV          | SAP SuccessFactors (newer site)   | JSON API + HTML     |
| Salt         | JobCloud company list             | embedded JSON + HTML|
| Cisco        | Phenom (careers.cisco.com)        | JSON API            |
| Swisscom     | Workday                           | JSON API            |
| Crédit Agricole | groupecreditagricole.jobs (WordPress) | HTML + JSON-LD |
| Pictet       | SAP SuccessFactors classic portal | XML feed + HTML     |
| Lombard Odier | Workday                          | JSON API            |
| Piguet Galland | Johdi Suite                     | JSON API            |
| Mirabaud     | SmartRecruiters                   | JSON API            |
| Swissquote   | SmartRecruiters                   | JSON API            |
| UBP          | Oracle Recruiting Cloud           | JSON API            |
| Edmond de Rothschild | Oracle Recruiting Cloud     | JSON API            |
| J.P. Morgan  | Oracle Recruiting Cloud           | JSON API            |
| Ville de Lausanne | lausanne.ch job search (Elasticsearch) | JSON API |
| Trafigura    | Workday                           | JSON API            |
| Vitol        | SmartRecruiters                   | JSON API            |
| Gunvor       | Workday                           | JSON API            |
| Temenos      | Workday                           | JSON API            |
| BCGE         | jobs.bcge.ch (own portal, API Platform) | JSON API      |
| Deutsche Bank | Workday                          | JSON API            |
| JTI          | SAP SuccessFactors Career Site    | HTML (no JSON API)  |
| P&G          | Phenom (pgcareers.com)            | JSON API            |
| HSBC Private Bank | SAP SuccessFactors Career Site (tiles) | HTML (no JSON API) |
| Assura       | assura.ch (Cockpit CMS)           | JSON API (Markdown ads) |
| J. Safra Sarasin | Umantis (jsafrasarasin.umantis.com) | HTML (no JSON API) |
| Cargill      | Radancy (careers.cargill.com), Switzerland location page | HTML + JSON-LD |
| TotalEnergies | Avature (jobs.totalenergies.com), Country filter | HTML (no JSON API) |
| Microsoft    | Eightfold (apply.careers.microsoft.com), location search | JSON API |
| SICPA        | SAP SuccessFactors Career Site (jobs.sicpa.com), location filter | HTML (no JSON API) |
| Nexthink     | SmartRecruiters                   | JSON API            |
| IATA         | Cornerstone OnDemand (iata.csod.com), country filter | JSON API |
| IOC          | SAP SuccessFactors (ioc.jobs.hr.cloud.sap), sitemap | XML sitemap + HTML |
| Generali     | Prospective career centre (jobs.generali.ch) | HTML + JSON-LD |
| CHUV         | Hireserve (recrutement.chuv.ch)   | JSON feed + HTML    |
| EPFL         | SAP SuccessFactors Career Site (careers.epfl.ch) | HTML (no JSON API) |
| Groupe Mutuel | Cornerstone OnDemand (groupemutuel.csod.com) | JSON API |
| Alpiq        | alpiq.com (TYPO3)                 | HTML (no JSON API)  |
| BCVs         | bcvs.ch (TYPO3)                   | HTML (no JSON API)  |
| CERN         | SmartRecruiters                   | JSON API            |
| État de Genève | ge.ch job offers (Drupal)       | HTML + JSON-LD      |
| Ville de Genève | geneve.ch job offers (Drupal)  | HTML (no JSON API)  |
| EVAM         | Teamtailor                        | RSS feed            |
| Unisanté     | emploi.unisante.ch                | HTML + JSON-LD      |
| CCVD (Caisse AVS Vaud) | caisseavsvaud.ch        | HTML list + PDF ads (pypdf) |
| Bunge        | SAP SuccessFactors Career Site    | HTML (no JSON API)  |
| ADM          | IBM Kenexa BrassRing              | JSON API            |
| ECOM         | Teamtailor                        | RSS feed            |
| QoQa         | Teamtailor                        | RSS feed            |

Adding a company on a supported platform is just a config entry (with a
`category`, so it shows in its group on the page). Other
platforms need a new class in `jobseeker/crawler/sources/` with `list_jobs()`
and `fetch_detail()`.

## Usage

```bash
jobseeker run                    # all companies
jobseeker run salesforce         # just one
jobseeker facets salesforce      # Workday filter IDs (country, category, ...)
jobseeker list --since 2026-10-01 [--company nestle] [--full | --json]
pytest                           # Python tests
(cd frontend && npm test)        # JavaScript tests
```

Filters live in `config.toml`: `search` (server-side), `facet_filters` such as
`{ Country = ["Switzerland"] }` (Workday, server-side, matched by display name
on each run; an unknown name aborts that company's run rather than fetching
everything), and `[company.filter]` include/exclude keywords (client-side,
whole words, also matching plural/feminine endings -e, -s, -es).

## Searching by distance

```bash
jobseeker near 1020                   # all jobs, nearest first, from postcode 1020
jobseeker near "Renens VD" --max-km 15
jobseeker places --unresolved         # location strings that need places.toml
```

Job locations are turned into points with swisstopo's official locality
register (`data/AMTOVZ_CSV_LV95.csv`, LV95 coordinates in metres) and the
hand-edited `places.toml`:

- **Towns** are looked up by name, ignoring case, accents and ü/ue
  (Zürich = Zurich = Zuerich). Canton codes, postcodes and country words in the
  string are hints. A locality that spills into a neighbouring municipality goes
  to the one with most of its addresses.
- **Municipality names** are only used together with a canton code ("Oron, VD"):
  on its own, "Riviera" would match the Ticino municipality.
- **Aliases** in `places.toml` cover other names ("Thoune" = Thun) and true
  ambiguities ("Romont" = Romont FR, "Biel" = Biel/Bienne).
- **Regions** in `places.toml` are lists of member localities ("Riviera").
- **Cantons**: a canton code ("VS"), a list of canton names in any national
  language or English ("Berne, Argovie, Soleure"), or a lone canton name that
  is not also a town ("Graubünden") stands for all localities of those cantons.
  A lone name that is also a town ("Zurich") is the town.
- **Country-only** strings ("Suisse") and the `ignore` list have no point.
- **Default place:** a company can set `default_place` in `config.toml`, usually
  its head office (BCV, Vaudoise and État de Vaud: Lausanne; Edmond de
  Rothschild: Genève). Jobs whose location has no point are measured to it, and
  the page marks the distance as a guess: "≈ 52.3 km, Genève (assumed)". The
  stored location stays what the employer wrote.
- Jobs still without a point are shown as "distance unknown". A distance
  filter keeps them, at the end when sorting by distance: an ad that doesn't
  say where may well be near.

A job's distance is the straight-line distance to its nearest location, so a
region or canton is at 0 km when the starting point is one of its localities;
`near` then shows the match as e.g. `[Zürich, via cantons BE, AG, SO, ZH]`.
`run` reports new location strings that don't resolve.

The register is updated monthly by swisstopo; refreshing it about once a year
is enough (municipality mergers).

## Labelling with decision models

`labels.toml` defines **question sets** (e.g. `v1`: seniority, job family,
computer engineering, employment type, required languages, work model...) and
**backends**: any server speaking the `/v1/systemone` API (KEV's own server,
llama.cpp / llama.app with a KEV GGUF, the TypeSafe Jev API).

```bash
jobseeker labels run kev4b                       # label all stored jobs
jobseeker labels run kev4b --company salt --note "salt only"
jobseeker labels import claude.json --model claude-opus-5-5   # answers without probabilities
jobseeker labels runs                            # list runs
jobseeker labels compare 3 1                     # agreement per question, run 3 vs run 1
jobseeker labels show 3 --company salt
```

Every run records the backend, a snapshot of the model it served (`/v1/models`),
the question set and the **input recipe** (`full`: title, location and the whole
description; a shortened text was tried and dropped, since requirements such as
languages usually come at the end of an ad). Runs are only compared
within the same question set. A question set is frozen once used: edit it under
a new name (`v2`), otherwise `labels run` refuses.

Answers are stored with their probabilities; "unknown" is decided when reading,
from a probability threshold, so it can change without relabelling. `compare`
also shows agreement for answers above probability thresholds (0.5 / 0.7 / 0.9).

## Web page and API

```bash
jobseeker serve                        # http://127.0.0.1:8090
jobseeker serve --host 0.0.0.0         # reachable from outside (e.g. from the sandbox host)
```

- **`/`** – the job list (plain JavaScript in `frontend/src/`, no build step).
  Filter by starting point and distance, location text, employer and closed
  jobs. Employers are grouped by category (banks, trading houses, …; the
  `[[category]]` list in `config.toml`); ticking a group selects every employer
  in it, including ones added later; sort by date or distance; click a row for the description. Filters are
  kept in the page URL. When the data is older than 24 h, opening the page starts
  the update in the background and the list reloads when it's done.
  Outside Kubernetes (a local or test server) the header shows a red TEST tag.
- **`/docs`** (Swagger UI) and `/redoc` – interactive API documentation.

From the sandbox host, publish the port first:
`sbx ports <sandbox-name> --publish 8090:8090`.

| Endpoint | |
|---|---|
| `GET /api/jobs` | Jobs, newest first. `home` (postcode or locality) adds `distance_km`; `max_km`, `sort=distance`, `company` (repeatable), `category` (repeatable; with `company`, jobs of either), `location` (text, ignores case/accents), `include_closed`, `limit`/`offset` |
| `GET /api/jobs/{company}/{job_id}` | One job with its description (URL-encode the id: Workday ids contain `/`) |
| `GET /api/status` | Last update, whether it's older than 24 h, refresh state, last run and category per company, the category list |
| `POST /api/refresh` | Start the batch in the background if the data is older than 24 h (`force=true`: always). One run at a time; returns immediately |

A job is **open** when it was seen in its company's latest successful run;
closed jobs stay in the database and are listed with `include_closed=true`.

Run a single server process: the refresh lock doesn't reach across several
workers.

The API has no login: it's meant for one person on their own machine. Against
other websites open in the same browser:

- `POST` requests need an `X-Jobseeker` header (any value), which a page on
  another site can't send. From the command line:
  `curl -X POST -H 'X-Jobseeker: 1' 'http://127.0.0.1:8090/api/refresh?force=true'`
- The app only answers to `localhost` and `127.0.0.1` (protection against DNS
  rebinding). To reach it by another name or address, list them under
  `allowed_hosts` in `config.toml`, or (to keep them out of the repository)
  in the environment variable `JOBSEEKER_ALLOWED_HOSTS`, comma-separated, which
  adds to the list (Kubernetes: `deploy/local.env`, not in git).
- The page may only load its own scripts and styles, and can't be shown in a
  frame on another site; job links are kept only if they are `http(s)` addresses.

## Daily schedule

```cron
0 7 * * * cd /path/to/jobseeker && .venv/bin/jobseeker run >> run.log 2>&1
```

`run` exits non-zero if any company failed; each run is also logged in the
`runs` table.

## Kubernetes (minikube in the sandbox)

The image (`Dockerfile`) runs `python -m jobseeker serve`; the data (`jobs.db` and the swisstopo
register) lives on a volume at `/app/data`. One pod only: SQLite and the background
refresh allow no second copy. Manifests: `deploy/k8s/jobseeker.yaml`.

```bash
deploy/minikube-network.sh   # after every `minikube start`: lets pods out (see below)
deploy/minikube-deploy.sh    # build, load into minikube, apply; first time: seed from data/
deploy/minikube-deploy.sh --seed   # replace the pod's database with a copy of data/jobs.db
deploy/minikube-backup.sh          # copy the pod's database to data/backups/jobs-<time>.db
deploy/minikube-backup.sh --update-local   # ... and make it data/jobs.db (old one kept in data/backups/)
```

The page is then on sandbox port 8090 (on the host: `sbx ports <sandbox> --publish
8090:8090`, http://localhost:8090). The Service has the fixed node port 30090, and
`minikube-network.sh` relays sandbox port 8090 to it, so the page stays reachable
across pod restarts and redeploys. `JOBSEEKER_PORT=8091 deploy/minikube-network.sh`
picks another port, e.g. while a local `jobseeker serve` has 8090.

Networking in the sandbox needs two fixes (besides the web relay), all lost when minikube restarts:
the node's `FORWARD` chain defaults to `DROP` (left by Docker in minikube's node
image), which blocks every connection out of a pod, DNS included; and pods can't
reach the sandbox proxy. `minikube-network.sh` sets the policy to `ACCEPT` and
relays the proxy on `192.168.49.1:3128` (socat), which the pod uses as
`HTTPS_PROXY`/`HTTP_PROXY`, for the career sites and for KEV.

The pod's database is its own copy: crawls and labels there don't reach `data/jobs.db`.
When the pod is where jobseeker runs, its volume holds the only current data (`minikube
delete` erases it): back it up with `minikube-backup.sh`, and don't `--seed` from a stale
`data/jobs.db`.

## Storage

`data/jobs.db` (SQLite):

- `jobs` – keyed by `(company, job_id)`; title, location, url, description
  (text + HTML), raw API payload, `first_seen`, `last_seen`.
- `runs` – one row per company per run with counts and errors.

A job whose `last_seen` stops advancing has been taken down (or no longer
matches your filter).

## Credits

- Labels by [Kev-4B](https://huggingface.co/jaredpalmer/kev-4b)
  ([jaredpalmer/kev](https://github.com/jaredpalmer/kev), Apache-2.0), run locally.
- Locality data: swisstopo's
  [official register of localities](https://www.swisstopo.admin.ch/de/amtliches-ortschaftenverzeichnis).
