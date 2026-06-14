# LedgerCore — Software Architecture Proposal

**Project:** LedgerCore Invoice & Quote Management API (Core Service).

**Status:** Proposed (guides all implementation)

**Date:** 2026-06-14

**Source of truth:** [`requirements.md`](./requirements.md)

This document is the canonical architectural reference for LedgerCore. All
implementation work must conform to it. Where the requirements specify a concrete
technology or rule (stack, immutability, `Numeric(10,2)`, RBAC), that specification
is binding and reproduced here; where it leaves a choice open, this document makes
and justifies a recommendation.

---

## 1. Architectural Pattern & Rationale

### 1.1 Chosen pattern: Layered Clean Architecture (light) + Ports & Adapters

The requirements (§3.2) mandate a *layered Clean Architecture (light)* to isolate
business logic from infrastructure. We adopt exactly that, sharpened with the
**Ports & Adapters (Hexagonal)** discipline at the boundary between business logic
and infrastructure. Concretely:

- The **domain** (financial calculation engine, the document state machine, the
  invoice-numbering invariant) is pure Python with **zero** imports from FastAPI,
  SQLAlchemy, Celery, Redis, or SendGrid.
- The **application** layer orchestrates use cases and depends only on **port
  interfaces** (abstract repositories, mailer, PDF renderer, event publisher).
- The **infrastructure** layer supplies the **concrete adapters** (SQLAlchemy
  repositories, SendGrid mailer, WeasyPrint renderer, Celery dispatcher) and is the
  only layer permitted to import third-party I/O libraries.
- The **transport/API** layer (FastAPI routers + Pydantic DTOs) is a delivery
  mechanism that depends inward on the application layer.

**The Dependency Rule:** source-code dependencies point inward only.
`api → application → domain` and `infrastructure → application → domain`. The
domain knows nothing about anything outside it.

### 1.2 Why this pattern fits LedgerCore

| Requirement driver | How the pattern serves it |
| :--- | :--- |
| Legal compliance: immutable finalized invoices, sequential numbering (§2.2, §5.2) | These are **business invariants**. Placing them in a framework-free domain layer makes them unit-testable in isolation and impossible to bypass via a controller shortcut. |
| Rich calculation engine: VAT per line, discounts, HT/TTC (§2.3) | Pure functions over `Decimal` value objects — fast, exhaustively unit-tested, no DB or HTTP needed (supports the 80% coverage target, §6.1). |
| State machine for quote/invoice lifecycle (§2.2) | A domain-owned FSM rejects illegal transitions independently of transport, so the rule holds whether triggered by HTTP, a Celery worker, or the reminder cron. |
| Asynchronous processing: PDF, email, reminders (§2.4) | Ports (`PdfRenderer`, `Mailer`, `TaskDispatcher`, `EventPublisher`) let the application enqueue work without knowing it runs in Celery, and let workers reuse the same use cases. |
| Third-party webhooks with HMAC signing (§2.5/§5.3) | An outbound `WebhookPublisher` port with a signing adapter isolates the HMAC-SHA256 contract and makes delivery retryable and testable. |
| 80% coverage + Mypy + Ruff in CI (§6) | A thin domain with no I/O is cheap to cover with fast unit tests; integration tests target only the adapters. |
| Showcase of async architecture & production practices (§1) | The hexagon makes the async seams explicit and reviewable — exactly what a portfolio piece should demonstrate. |

### 1.3 Alternatives considered

- **Plain MVC / flat router→service→model.** Rejected: the calculation engine,
  FSM, and numbering lock are too invariant-heavy to leave entangled with ORM
  models. It would also make the Celery workers and the cron reentry into business
  logic awkward (controllers can't be reused by workers).
- **Full canonical Clean Architecture with rigid interactor/boundary objects.**
  Rejected as over-engineered for a single bounded context; the requirements
  explicitly say *light*. We keep the dependency rule but avoid ceremonial
  request/response boundary objects — Pydantic DTOs at the edge and dataclasses in
  the domain suffice.
- **Microservices (split auth / billing / notifications).** Rejected for v1: one
  bounded context, one team, one deployable. The async boundaries (Celery tasks,
  webhook events) already give us the seams to extract services later without
  reworking the domain.

---

## 2. High-Level System Overview

LedgerCore is a single deployable FastAPI service backed by PostgreSQL, with
Redis-brokered Celery workers handling all background work and a Celery Beat
scheduler driving the daily overdue-reminder job. The API process never blocks on
PDF rendering or email; it commits state changes and enqueues tasks.

```mermaid
flowchart LR
    Client[Web / Mobile Client]
    ExtTool[Third-party Tool]

    subgraph Edge
        RL[Rate Limiter\n100/min · 5/min auth]
    end

    subgraph API["FastAPI API process"]
        Routers[Routers + Pydantic DTOs]
        App[Application use cases]
        Domain[(Domain: FSM,\nCalc engine, Numbering)]
    end

    subgraph Workers["Celery workers"]
        PDFTask[PDF generation]
        MailTask[Email sending]
        HookTask[Webhook delivery]
    end

    Beat[Celery Beat\ndaily cron]
    PG[(PostgreSQL 15)]
    RD[(Redis broker + cache)]
    SG[SendGrid API]

    Client --> RL --> Routers
    ExtTool -. signed payload .-> HookTask
    Routers --> App --> Domain
    App --> PG
    App -- enqueue --> RD
    RD --> PDFTask & MailTask & HookTask
    Beat -- scan overdue --> PG
    Beat -- enqueue reminders --> RD
    PDFTask --> PG
    MailTask --> SG
    HookTask -. X-Webhook-Signature .-> ExtTool
```

**Request/response path (synchronous):** Client → rate limiter → router →
Pydantic DTO validation → use case → domain logic → repository (commit) →
DTO out → Client.

**Side-effect path (asynchronous):** use case → enqueue task on Redis →
worker re-runs a use case → updates DB / calls SendGrid / signs and POSTs webhook.

---

## 3. Directory / Module Structure

```text
ledgercore/
├── pyproject.toml                # deps, Ruff, Mypy, pytest config (single source)
├── alembic.ini
├── docker-compose.yml            # api, worker, beat, postgres, redis (healthchecks)
├── Dockerfile                    # multi-stage, python:3.11-alpine, non-root
├── .dockerignore
├── .env.example                  # placeholders only — never real secrets
├── .github/workflows/ci.yml      # lint → type-check → spin up pg+redis → pytest
├── migrations/                   # Alembic revisions
│
├── src/ledgercore/
│   │
│   ├── domain/                   # PURE business logic — no framework imports
│   │   ├── shared/
│   │   │   ├── money.py          # Money value object over Decimal; rounding policy
│   │   │   ├── vat.py            # VatRate enum (20/10/5.5/0), exemption
│   │   │   └── errors.py         # DomainError hierarchy (base for all rule breaks)
│   │   ├── documents/
│   │   │   ├── entities.py       # Quote, Invoice, LineItem, CreditNote (dataclasses)
│   │   │   ├── value_objects.py  # DocumentStatus, DiscountSpec, DocumentNumber
│   │   │   ├── calculation.py    # HT, per-line VAT, discounts, TTC — pure functions
│   │   │   ├── state_machine.py  # allowed transitions; immutability enforcement
│   │   │   └── numbering.py      # sequential numbering policy (invariant only)
│   │   ├── identity/
│   │   │   ├── entities.py       # User, Company, Role
│   │   │   └── rbac.py           # Role → permission matrix (Owner/Manager/Client)
│   │   └── events.py             # DomainEvent types (DocumentSent, InvoicePaid…)
│   │
│   ├── application/              # use cases + PORT interfaces (abstractions only)
│   │   ├── ports/
│   │   │   ├── repositories.py   # InvoiceRepo, QuoteRepo, UserRepo, WebhookRepo (ABCs)
│   │   │   ├── unit_of_work.py    # transactional boundary abstraction
│   │   │   ├── pdf_renderer.py    # PdfRenderer port
│   │   │   ├── mailer.py          # Mailer port
│   │   │   ├── task_dispatcher.py # TaskDispatcher port (enqueue background work)
│   │   │   ├── event_publisher.py # EventPublisher / WebhookPublisher ports
│   │   │   └── clock.py           # Clock port (injectable time → testable cron)
│   │   ├── invoices/
│   │   │   ├── create_invoice.py
│   │   │   ├── validate_invoice.py   # number + lock + freeze + enqueue PDF
│   │   │   ├── issue_credit_note.py
│   │   │   └── list_invoices.py      # filtering + pagination
│   │   ├── quotes/
│   │   │   ├── create_quote.py
│   │   │   └── convert_quote_to_invoice.py
│   │   ├── notifications/
│   │   │   ├── send_document_email.py
│   │   │   └── run_overdue_reminders.py
│   │   ├── webhooks/
│   │   │   ├── subscribe_webhook.py
│   │   │   └── deliver_webhook.py    # HMAC-SHA256 signing contract
│   │   └── auth/
│   │       ├── register.py
│   │       ├── login.py              # issue access + refresh
│   │       └── refresh.py
│   │
│   ├── infrastructure/           # CONCRETE adapters — only layer touching I/O libs
│   │   ├── db/
│   │   │   ├── models.py         # SQLAlchemy ORM (Numeric(10,2), not Float)
│   │   │   ├── mappers.py        # ORM row ↔ domain entity at the boundary
│   │   │   ├── repositories.py   # implements application/ports/repositories.py
│   │   │   ├── unit_of_work.py   # async SQLAlchemy session UoW
│   │   │   └── numbering.py      # PG sequence / SELECT … FOR UPDATE lock
│   │   ├── pdf/weasyprint_renderer.py    # HTML/CSS template → PDF
│   │   ├── email/sendgrid_mailer.py
│   │   ├── tasks/
│   │   │   ├── celery_app.py
│   │   │   ├── dispatcher.py      # implements TaskDispatcher port
│   │   │   ├── jobs.py            # @task wrappers that invoke use cases
│   │   │   └── beat_schedule.py   # daily overdue reminder cron
│   │   ├── webhooks/hmac_publisher.py    # X-Webhook-Signature: HMAC-SHA256
│   │   ├── security/
│   │   │   ├── password_hasher.py # Argon2 (preferred) / Bcrypt
│   │   │   └── jwt.py             # access + refresh token codec
│   │   └── clock.py              # SystemClock implements Clock port
│   │
│   ├── api/                      # transport — FastAPI delivery mechanism
│   │   ├── main.py               # app factory, lifespan, router include, middleware
│   │   ├── deps.py               # FastAPI dependency wiring → composition root
│   │   ├── middleware/
│   │   │   ├── rate_limit.py     # 100/min standard, 5/min auth
│   │   │   └── error_handler.py  # DomainError → HTTP status mapping
│   │   ├── security/cookies.py   # refresh token: HttpOnly, Secure, SameSite=Strict
│   │   ├── schemas/              # Pydantic request/response DTOs (versioned)
│   │   └── routers/v1/
│   │       ├── auth.py
│   │       ├── invoices.py
│   │       ├── quotes.py
│   │       └── webhooks.py
│   │
│   ├── config.py                # Pydantic Settings — all config via env vars
│   └── composition.py           # composition root: build adapters, inject ports
│
└── tests/
    ├── unit/                    # domain: VAT, discounts, FSM, numbering policy
    ├── integration/             # adapters against ephemeral PG/Redis (Docker)
    ├── e2e/                     # HTTP flow incl. security headers
    └── factories.py             # test data builders (factory pattern)
```

### 3.1 Layer responsibilities

| Layer | Directory | Responsibility | May import |
| :--- | :--- | :--- | :--- |
| **Transport / API** | `api/` | HTTP routing, DTO (de)serialization, auth extraction, rate limiting, error→status mapping, cookie handling | `application`, `domain`, FastAPI, Pydantic |
| **Application** | `application/` | Orchestrate use cases; define ports; manage transactions via UoW; enqueue async work | `domain`, own `ports` (abstractions only) |
| **Domain** | `domain/` | Calculation engine, state machine, numbering invariant, RBAC matrix, entities/value objects, domain events | **stdlib only** (`decimal`, `dataclasses`, `enum`) |
| **Infrastructure** | `infrastructure/` | Concrete adapters: SQLAlchemy, Celery, Redis, SendGrid, WeasyPrint, Argon2, JWT, HMAC | `application.ports`, `domain`, third-party libs |
| **Composition root** | `composition.py` + `api/deps.py` | The *only* place that knows concrete types; binds adapters to ports | everything (by design) |

The boundaries are enforced mechanically, not by convention — see §5.6.

---

## 4. Data Flow Between Layers

### 4.1 Example: `POST /api/v1/invoices/{id}/validate` (the critical path)

This route carries the legal invariants (sequential numbering + immutability) and
the async PDF trigger, so it is the worked example.

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router (api)
    participant UC as ValidateInvoice use case (application)
    participant D as Domain (FSM + numbering)
    participant UoW as UnitOfWork (infra/db)
    participant Seq as PG sequence/lock (infra)
    participant Q as TaskDispatcher → Redis
    participant W as Celery worker

    C->>R: POST /invoices/{id}/validate (Bearer token)
    R->>R: authn + RBAC check (Admin/Manager)
    R->>UC: execute(invoice_id, actor)
    UC->>UoW: begin()
    UoW-->>UC: invoice (mapped to domain entity)
    UC->>D: state_machine.validate(Draft→Sent)
    D-->>UC: ok (or DomainError → 409)
    UC->>Seq: next sequential number (FOR UPDATE / sequence)
    Seq-->>UC: invoice number (gap-free, unique)
    UC->>D: freeze invoice (now immutable)
    UC->>UoW: persist + commit (atomic)
    UC->>Q: enqueue generate_pdf(invoice_id) + DocumentSent event
    UC-->>R: InvoiceValidatedDTO
    R-->>C: 200 {number, status: Sent}
    Note over W: later — out of request path
    Q->>W: generate_pdf
    W->>W: render HTML/CSS → PDF, store, then enqueue email + webhook
```

Key flow guarantees:

1. **Validation is a single atomic transaction.** Number allocation, freeze, and
   persistence commit together; the PDF/email are enqueued only after commit (no
   "email sent for an uncommitted invoice").
2. **Numbering correctness under concurrency** is the infrastructure adapter's job
   (PG sequence or row lock), but the *policy* (gap-free, per-company, per-year
   reset if required) lives as a domain invariant the adapter satisfies.
3. **Immutability** is enforced in the domain: once an invoice is `Sent`, any
   mutating use case raises `DomainError`; corrections only via `issue_credit_note`.

### 4.2 Example: daily overdue-reminder cron (§2.4)

```text
Celery Beat (beat_schedule) ──fires daily──► run_overdue_reminders use case
   → InvoiceRepo.find_overdue(now=Clock.now())     # Clock port → testable
   → for each: FSM marks Overdue (if not already)
   → enqueue send_document_email task
   → SendGrid adapter sends reminder with PDF attachment
```

The use case receives `now` via the injected `Clock` port, so the cron logic is
unit-testable without waiting for real time.

### 4.3 Mapping discipline

- **API ↔ Application:** Pydantic DTOs in, Pydantic DTOs out. Use cases never
  receive a FastAPI `Request` or return an ORM object.
- **Application ↔ Domain:** plain domain dataclasses / value objects.
- **Infrastructure ↔ Domain:** `mappers.py` converts SQLAlchemy rows
  (`snake_case` columns) to/from domain entities. Money columns are
  `Numeric(10,2)` mapped to the `Money`/`Decimal` value object — `Float` is
  forbidden end to end (§5.2).

---

## 5. Key Design Decisions & Trade-offs

### 5.1 Money as a value object over `Decimal` (binding, §5.2)
All monetary amounts are a `Money` value object backed by `Decimal`, persisted as
`Numeric(10,2)`. A single rounding policy (e.g. `ROUND_HALF_UP`) lives in
`domain/shared/money.py`. **Trade-off:** more boilerplate than raw floats, but it
structurally eliminates floating-point rounding errors and centralizes VAT/discount
rounding rules — non-negotiable for a billing system.

### 5.2 Sequential numbering via DB-level guarantee (binding, §5.2)
Recommendation: a dedicated **PostgreSQL sequence per company** (fast, no
contention) when strict gap-freeness is *not* legally required, or
`SELECT … FOR UPDATE` on a per-company counter row when **gap-free** numbering is
mandatory. **Trade-off:** sequences can leave gaps on rollback; the locked-counter
approach is gap-free but serializes validations per company. We default to the
**locked counter** because legal compliance (§2.2) favors gap-free numbering, and
validation throughput per single company is low.

### 5.3 Immutability enforced in the domain, not just the DB
The FSM rejects mutation of finalized invoices. A DB-level guard (trigger /
`updated_at` check) is recommended as defense-in-depth but the authoritative rule
is in code so it is unit-testable and transport-agnostic.

### 5.4 Async via Celery + Redis with idempotent tasks (binding stack, §3.1)
PDF, email, and webhook delivery run as Celery tasks. **Tasks carry only IDs, not
domain objects**, and re-load state through a use case, so retries are safe.
Webhook delivery uses exponential backoff. **Trade-off:** Celery adds operational
surface (broker, worker, beat) vs. FastAPI `BackgroundTasks`; chosen because the
requirements mandate it and because cron + retries + at-least-once delivery are
first-class needs. ARQ is an acceptable lighter substitute if the team prefers
fewer moving parts — both sit behind the `TaskDispatcher` port, so the domain and
use cases are unaffected by the choice.

### 5.5 Auth: short-lived access token + refresh in HttpOnly cookie (binding, §5.1)
Access token (JWT, ~15 min) returned in body for the Authorization header; refresh
token in an `HttpOnly; Secure; SameSite=Strict` cookie. Passwords hashed with
**Argon2id** (preferred over Bcrypt per §5.1). RBAC permission checks live in the
domain matrix and are applied as a FastAPI dependency at the router.

### 5.6 Mechanically enforced dependency rule (load-bearing)
The inward-only rule is enforced in CI, not by reviewer vigilance:
- **`import-linter`** contracts in `pyproject.toml` forbidding `domain` from
  importing `application`/`infrastructure`/`api`, and forbidding `application` from
  importing `infrastructure`/`api`.
- A focused check that `domain/**` imports neither `fastapi`, `sqlalchemy`,
  `celery`, nor `pydantic`.
This mirrors the team's established practice of treating the inward-dependency lint
rule as load-bearing rather than optional.

### 5.7 Single composition root (explicit DI, no service locator)
`composition.py` builds the concrete adapters once; `api/deps.py` exposes them as
FastAPI dependencies, and Celery jobs build the same graph. **Trade-off:** explicit
wiring is more verbose than a global container, but it keeps dependencies visible,
testable (swap a port for a fake), and avoids hidden global state.

### 5.8 Rate limiting (binding, §5.1)
Redis-backed limiter: 100 req/min/IP on standard routes, 5 req/min/IP on
`/auth/*`. Implemented as middleware/dependency reusing the existing Redis
instance — no new infrastructure.

---

## 6. Technology Stack

The requirements fix most of the stack (§3.1); recommendations fill the gaps and
are marked accordingly.

| Concern | Choice | Source |
| :--- | :--- | :--- |
| Language | Python 3.11+ | requirements §3.1 |
| API framework | FastAPI | requirements §3.1 |
| Validation / DTO | Pydantic v2 | requirements §3.2 |
| Database | PostgreSQL 15 | requirements §3.1 |
| ORM / migrations | SQLAlchemy 2.x (async) + Alembic | requirements §3.1 |
| Async tasks / broker | Celery + Redis (ARQ acceptable alt) | requirements §3.1 |
| Cache / rate-limit store | Redis | requirements §3.1 |
| Containerization | Docker + Docker Compose | requirements §3.1 |
| **Async DB driver** | `asyncpg` | recommended |
| **PDF generation** | WeasyPrint (HTML/CSS → PDF) | recommended (§2.4) |
| **Email** | SendGrid API client | requirements §2.4 |
| **Password hashing** | Argon2id (`argon2-cffi`) | requirements §5.1 (Argon2 preferred) |
| **JWT** | `pyjwt` | recommended |
| **Config** | `pydantic-settings` (env only) | recommended |
| **Linting / typing** | Ruff + Mypy (strict) | requirements §6.2 |
| **Testing** | Pytest + pytest-asyncio; testcontainers/Compose for PG+Redis | requirements §6.1 |
| **Boundary enforcement** | `import-linter` | recommended (§5.6) |
| **CI/CD** | GitHub Actions | requirements §6.2 |
| **Base image** | `python:3.11-alpine`, multi-stage, non-root | requirements §6.2 |

> Note on Alpine: WeasyPrint needs native libs (cairo, pango, gdk-pixbuf). If the
> Alpine build proves brittle, fall back to `python:3.11-slim` for the runtime
> stage. This is the one place the mandated Alpine base may need revisiting — flag
> during implementation rather than fighting the toolchain.

---

## 7. Cross-Cutting Concerns

- **Error handling:** a `DomainError` hierarchy in `domain/shared/errors.py`
  (e.g. `IllegalTransition`, `ImmutableDocument`, `NumberingConflict`,
  `PermissionDenied`). A single global handler in `api/middleware/error_handler.py`
  maps each to an HTTP status (409 for illegal transition / immutability, 403 for
  RBAC, 422 for validation). Use cases never raise HTTP exceptions; the domain
  never knows about HTTP.
- **Configuration:** every value (DB URL, Redis URL, SendGrid key, JWT secret,
  cookie flags, rate limits, webhook signing secret) comes from environment via
  `pydantic-settings`. `.env.example` ships placeholders only; no real secret is
  ever committed.
- **Webhook signing (§5.3):** outbound payloads carry
  `X-Webhook-Signature: sha256=<HMAC>` computed from a per-subscription shared
  secret. Signing is isolated in `infrastructure/webhooks/hmac_publisher.py`.
- **Observability:** structured JSON logging with a request/correlation id
  propagated from API into enqueued tasks (recommended for the "production
  practices" showcase goal, §1).
- **OpenAPI:** every route documented via FastAPI's generated schema (§4); DTOs
  double as the contract.

---

## 8. Testing Strategy Mapping (§6.1 — 80% coverage target)

| Test type | Target | Lives in | Notes |
| :--- | :--- | :--- | :--- |
| Unit | Domain: VAT rates, discounts (% and fixed), HT/TTC, FSM transitions, numbering policy, RBAC matrix | `tests/unit/` | No DB/HTTP — fast, the bulk of coverage |
| Integration | Adapters: repositories, numbering lock under concurrency, HMAC signer, SendGrid client (mocked transport) | `tests/integration/` | Ephemeral PostgreSQL + Redis via Docker (§6.1) |
| E2E | Full HTTP flow: create → validate → status check → security-header assertions | `tests/e2e/` | Asserts `HttpOnly/Secure/SameSite` cookie + rate-limit behavior |

Ports make unit-testing use cases trivial: inject a fake `Mailer`/`PdfRenderer`/
`Clock`/`TaskDispatcher` to verify orchestration without real I/O.

---

## 9. CI/CD Pipeline (§6.2)

```mermaid
flowchart LR
    A[PR / push to main] --> B[Ruff lint]
    B --> C[Mypy strict type-check]
    C --> D[import-linter boundary contracts]
    D --> E[docker compose up: postgres + redis]
    E --> F[pytest --cov ≥ 80%]
    F --> G[Build multi-stage Alpine image, run as non-root]
```

Order is deliberate: cheap static gates (lint, types, architecture boundaries)
fail fast before the slower container-backed test stage.

---

## 10. Open Questions to Resolve Before Implementation

1. **Numbering scheme:** per-company yearly reset (`2026-0001`) or a single global
   monotonic sequence? Affects §5.2 and the locking choice. Default assumed:
   per-company, gap-free.
2. **Quote → invoice conversion:** does conversion snapshot the quote's line items
   (recommended, for immutability) or reference them live? Default assumed:
   snapshot copy.
3. **Multi-tenancy isolation:** is row-level company scoping enforced in every
   repository query (recommended) — confirm no cross-company data leakage path.
4. **Credit note model:** separate document type linked to the original invoice
   (recommended) vs. a negative-amount invoice. Default assumed: separate linked
   `CreditNote`.
5. **WeasyPrint on Alpine** native-deps viability (see §6 note).

These do not change the layering; they refine domain rules and should be confirmed
with the product owner during the first implementation milestone.
```
