# Service health dashboard

A small operations dashboard for reviewing service reliability, latency, and cost. The page uses the latest date in the dataset as its reference date, defaults to the most recent 14 days, and shows trends and cleaning notes alongside the service metrics.

## Run with Docker

From the project root:

```sh
docker compose up --build
```

Open [http://localhost:8001](http://localhost:8001). Docker builds the Vue app and serves its static files and the FastAPI API from one container.

## Run locally

Start the API in one terminal:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload --port 8001
```

Start the frontend in another terminal:

```sh
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The local API command above and the Vite proxy both use port **8001**.

## Dashboard behavior

- The header reports the latest dataset date. The date controls default to the latest 14 days.
- The service table is initially in API order and can be sorted by service, error rate, p95 latency, or cost per 1,000 requests. Missing values remain at the bottom.
- Search matches service names and regions. Selecting one service filters the table and displays its daily error-rate and p95 chart.
- Changes are shown with an arrow and signed percentage. Red means the metric worsened; green means it improved.
- “Needs attention” flags an error-rate increase above 50% or a p95 latency increase above 30% versus the immediately preceding comparison period. Cost changes are displayed but do not trigger an attention card.
- The collapsed Data notes section lists cleaning actions and missing service/date pairs.

The dashboard metrics are calculated as follows:

- **Error rate:** total errors divided by total requests in the selected period.
- **p95 latency:** arithmetic mean of available daily p95 values; missing values are excluded.
- **Cost per 1,000 requests:** sum of known costs divided by total requests, multiplied by 1,000; null costs are excluded from the cost sum.
- **Change:** current selected period compared with the immediately preceding period of equal length. The default dashboard window is 14 days. A percentage change is unavailable if the comparison value is missing or zero.

## Why these three numbers

- **Error rate** shows reliability while accounting for differences in request volume.
- **p95 latency** surfaces slow responses in the tail, which averages can hide.
- **Cost per 1,000 requests** makes service spend easier to compare across services with different traffic levels.

Together, these help an operations lead spot customer impact, performance degradation, and spend changes quickly.

## API

The API is served under `/api`:

| Endpoint | Purpose |
| --- | --- |
| `GET /api/services` | Returns the normalized service names. |
| `GET /api/usage` | Returns daily records. Optional query parameters: `service`, `from`, and `to`. |
| `GET /api/summary` | Returns the dataset `as_of` date, selected and comparison periods, and per-service metric values and percentage changes. Accepts the same filters. With no dates, it summarizes the latest 7 days. |
| `GET /api/data-notes` | Returns cleaning notes, optionally filtered by `service`, `from`, and `to`. |

Dates use `YYYY-MM-DD`. Invalid date ranges return HTTP 400. FastAPI’s interactive API documentation is available at `/docs`.

## Data and cleaning

The application reads `backend/data/service-usage.json`. The original take-home inputs under `sources/` are ignored by Git; the runtime dataset is kept separately under `backend/data/`.

On load, the cleaner:

1. Validates each row’s exact field shape and value types. Invalid rows are skipped and noted.
2. Normalizes service names to lowercase. If a differently cased name collides with the lowercase service on the same date, the variant row is set aside and noted rather than attributed to the service.
3. Coerces `cost_usd` to a float. Negative costs become null and are excluded from cost sums.
4. Keeps one copy of exact duplicate rows and records a note for each skipped copy.
5. Keeps null `p95_ms` values as null; they are excluded from latency calculations and never treated as zero.
6. Adds a note for each missing date/service pair in the cleaned dataset’s date range. No synthetic usage rows are created.

One ambiguous row stands out: the quarantined `Payments-API` record is dated October 19, the same day `web-gateway` has no record. Its `ap-south-1` region and traffic/cost profile look consistent with `web-gateway`, so it may explain that gap. That is suggestive rather than conclusive; the row remains set aside and is not attributed to either service.

Each note contains `date`, `service`, `field`, `problem`, and `action`. Notes are generated when the data is loaded and returned by `/api/data-notes`.

## Tests

Install backend and test dependencies from `backend/requirements.txt`, then run:

```sh
python -m pytest backend/tests
```

The tests cover row validation, cleaning and notes, metrics, filtering, and the API endpoints.

## What I’d change

Compare each service against its own normal week-to-week variation instead of one fixed 50%/30% threshold for all services. Thirty days is too little history to estimate that reliably, which is why fixed thresholds are used here.

## Where I stopped

The API, dashboard, Docker setup, data-cleaning notes, search, date range, service chart, sorting, and threshold-based attention cards are implemented. The ambiguous October 19 row is visible in Data notes and is not included in service metrics. Tests and the Docker build were run: 16 backend tests pass, and `docker compose up --build` serves the page with search flagged. There are no frontend tests yet.
