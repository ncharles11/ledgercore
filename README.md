# LedgerCore

> Invoice and quote management REST API for freelancers and SMEs — built with Python 3.11, FastAPI, PostgreSQL, and Celery.

LedgerCore is a production-ready backend service for automating the complete lifecycle of commercial documents (invoices, quotes, credit notes). It enforces financial compliance through immutable finalized documents, gap-free sequential numbering, and a finite-state machine for document transitions. The system is designed to be deployed as a containerized service with asynchronous background processing.

**Key highlights:**
- Clean Architecture + Ports & Adapters (Hexagonal) — domain logic is framework-free
- Comprehensive financial calculations (VAT per line, discounts, HT/TTC)
- Automatic PDF generation and email delivery via SendGrid
- Webhook subscriptions with HMAC-SHA256 signatures
- Rate limiting and JWT authentication (access + refresh tokens)
- PostgreSQL with async SQLAlchemy and atomic numbering locks
- Celery + Redis for background tasks and scheduled reminders
- 340 tests (305 unit, 14 integration, 21 E2E) — 80%+ coverage

---

## Tech Stack

| Component | Technology | Version |
|-----------|-----------|---------|
| **Language** | Python | 3.11+ |
| **Web Framework** | FastAPI | ≥ 0.111 |
| **Database** | PostgreSQL | 15+ |
| **ORM** | SQLAlchemy | ≥ 2.0 (async) |
| **Migrations** | Alembic | ≥ 1.13 |
| **Task Queue** | Celery | ≥ 5.4 |
| **Broker** | Redis | ≥ 5.0 |
| **PDF Rendering** | WeasyPrint | ≥ 62.0 |
| **Email** | SendGrid | ≥ 6.11 |
| **Auth** | JWT (Pyjwt) + Argon2 | ≥ 2.8 + ≥ 23.1 |
| **HTTP Client** | httpx | ≥ 0.27 |
| **Validation** | Pydantic | ≥ 2.7 |
| **Server** | Uvicorn | ≥ 0.30 |
| **Container** | Docker & Docker Compose | Latest |

---

## Prerequisites

- **Python 3.11+** (with pip or uv)
- **Docker & Docker Compose** (for local development and production deployment)
- **PostgreSQL 15** (or rely on Docker Compose)
- **Redis 7** (or rely on Docker Compose)
- *(Optional)* **SendGrid API key** (for email delivery in production)

For local development without Docker, you can use SQLite in-memory for integration tests (no PostgreSQL needed).

---

## Installation

### Option 1: Docker Compose (Recommended)

Clone the repository and start all services:

```bash
git clone https://github.com/yourusername/ledgercore.git
cd ledgercore
docker compose up --build
```

This spins up:
- **PostgreSQL 15** (port 5432)
- **Redis 7** (port 6379)
- **FastAPI API** (port 8000)
- **Celery Worker** (background tasks)
- **Celery Beat** (scheduled tasks at 07:00 UTC daily)

The API will be available at `http://localhost:8000`.

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

### Option 2: Local Development (Python 3.11+)

Install dependencies:

```bash
pip install -e ".[dev]"
```

Start the API (requires local PostgreSQL and Redis):

```bash
uvicorn ledgercore.api.main:app --reload
```

Start Celery worker (in a separate terminal):

```bash
celery -A ledgercore.infrastructure.tasks.celery_app worker --loglevel=info
```

Start Celery Beat (in a separate terminal):

```bash
celery -A ledgercore.infrastructure.tasks.celery_app beat --loglevel=info
```

---

## Configuration

LedgerCore reads configuration from environment variables (or a `.env` file in the project root).

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://ledgercore:ledgercore@localhost:5432/ledgercore` | Async PostgreSQL DSN. Must use `asyncpg` driver. |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string for task broker and rate-limit cache. |
| `SECRET_KEY` | `changeme-in-production` | JWT signing key. **Must be ≥32 bytes in production.** |
| `SENDGRID_API_KEY` | `` | SendGrid API key for email delivery. Leave empty to disable email. |
| `SENDGRID_FROM_EMAIL` | `noreply@example.com` | Sender email address for transactional emails. |

### Example `.env` file

```bash
DATABASE_URL=postgresql+asyncpg://ledgercore:ledgercore@localhost:5432/ledgercore
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=your-secret-key-at-least-32-bytes-long
SENDGRID_API_KEY=SG.xxxxxxxxxxxx
SENDGRID_FROM_EMAIL=invoices@yourcompany.com
```

---

## Usage

### Running Tests

All 340 tests are split into three categories:

```bash
# Run all tests (unit + integration + E2E)
pytest

# Run only unit tests (305 tests, no I/O)
pytest tests/unit -v

# Run only integration tests (14 tests, hit SQLite in-memory DB)
pytest tests/integration -v

# Run only E2E tests (21 tests, full async HTTP via ASGI transport)
pytest tests/e2e -v

# Run with coverage report
pytest --cov=src/ledgercore --cov-report=html
```

**Integration tests against PostgreSQL** are skipped by default. To run them, set:

```bash
export INTEGRATION_DB_URL="postgresql+asyncpg://ledgercore:ledgercore@localhost:5432/ledgercore_test"
pytest tests/integration -m postgres
```

### Project Structure

```
src/ledgercore/
├── domain/                      # Business logic — zero external deps
│   ├── documents/               # Invoice, Quote, CreditNote entities; FSM; calculation
│   ├── identity/                # User, Role, RBAC
│   ├── shared/                  # Money (Decimal), VatRate, domain errors
│   └── events.py                # EventType, WebhookSubscription
│
├── application/                 # Use-case orchestration + Ports
│   ├── invoices/                # CreateInvoice, ValidateInvoice use cases
│   ├── quotes/                  # CreateQuote, ConvertQuoteToInvoice use cases
│   ├── ports/                   # Abstract repositories, Clock, Mailer, PdfRenderer, TaskDispatcher
│   └── errors.py                # ApplicationError hierarchy
│
├── infrastructure/              # Concrete adapters
│   ├── db/                      # SQLAlchemy models, mappers, repositories, numbering
│   ├── clock.py                 # SystemClock adapter
│   ├── tasks/                   # Celery app, dispatcher, background jobs
│   ├── pdf/                     # WeasyPrintRenderer adapter
│   └── email/                   # SendGridMailer adapter
│
├── api/                         # FastAPI transport layer
│   ├── routers/v1/              # auth, invoices, quotes, webhooks routers
│   ├── schemas/                 # Pydantic v2 DTOs
│   ├── middleware/              # Error handlers, rate limiting
│   ├── deps.py                  # FastAPI dependency injection
│   ├── composition.py           # Wires use-cases with concrete adapters
│   └── main.py                  # Application factory + lifespan
│
└── config.py                    # Settings (pydantic-settings)

tests/
├── unit/                        # Domain + Application unit tests (no I/O)
├── integration/                 # ORM roundtrips against in-memory SQLite
└── e2e/                         # Full HTTP end-to-end tests (ASGI transport)
```

---

## API Reference

All endpoints are under `/api/v1` and require authentication (except `/auth/register` and `/auth/login`).

### Authentication

#### `POST /api/v1/auth/register`

Create a new account + company.

**Request:**
```json
{
  "email": "owner@company.com",
  "password": "SecurePassword123"
}
```

**Response:**
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "expires_in": 900
}
```

Also sets a `refresh_token` cookie (HttpOnly, Secure, SameSite=Strict).

#### `POST /api/v1/auth/login`

Log in with email and password.

**Request:**
```json
{
  "email": "owner@company.com",
  "password": "SecurePassword123"
}
```

**Response:** (same as register)

#### `POST /api/v1/auth/refresh`

Refresh access token using the refresh cookie.

**Request:** (no body; refresh_token from cookie)

**Response:**
```json
{
  "access_token": "eyJ0eXAiOiJKV1QiLCJhbGc...",
  "expires_in": 900
}
```

### Invoices

#### `GET /api/v1/invoices`

List invoices for the current company. Supports filtering and pagination.

**Query Parameters:**
- `status` (optional): Filter by status (`draft`, `sent`, `paid`, `cancelled`)
- `client_id` (optional): Filter by client UUID
- `skip` (default: 0): Pagination offset
- `limit` (default: 10): Items per page

**Response:**
```json
[
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "company_id": "550e8400-e29b-41d4-a716-446655440001",
    "client_id": "550e8400-e29b-41d4-a716-446655440002",
    "status": "draft",
    "number": null,
    "issue_date": "2026-06-25",
    "due_date": "2026-07-25",
    "lines": [
      {
        "id": "550e8400-e29b-41d4-a716-446655440003",
        "description": "Consulting services",
        "quantity": "1",
        "unit_price": {
          "amount": "1000.00",
          "currency": "EUR"
        },
        "vat_rate": "STANDARD",
        "discount": null
      }
    ],
    "totals": {
      "net_amount": "1000.00",
      "vat_amount": "200.00",
      "gross_amount": "1200.00"
    }
  }
]
```

#### `POST /api/v1/invoices`

Create a new draft invoice.

**Request:**
```json
{
  "client_id": "550e8400-e29b-41d4-a716-446655440002",
  "issue_date": "2026-06-25",
  "due_date": "2026-07-25",
  "currency": "EUR",
  "lines": [
    {
      "description": "Consulting services",
      "quantity": "1",
      "unit_price": {
        "amount": "1000.00",
        "currency": "EUR"
      },
      "vat_rate": "STANDARD",
      "discount": {
        "type": "percentage",
        "value": "10"
      }
    }
  ],
  "global_discount": null
}
```

**Response:** (same structure as list response)

#### `GET /api/v1/invoices/{id}`

Retrieve a specific invoice by ID.

#### `POST /api/v1/invoices/{id}/validate`

Transition an invoice from `draft` to `sent`. This:
1. Assigns a sequential document number (per company per year)
2. Enqueues PDF generation (async)
3. Enqueues email delivery (async)
4. Publishes webhook events

**Request:** (no body)

**Response:**
```json
{
  "success": true,
  "invoice": { /* full invoice object */ },
  "tasks": {
    "pdf_generation_id": "task-uuid",
    "email_delivery_id": "task-uuid"
  }
}
```

### Quotes

#### `GET /api/v1/quotes`

List quotes for the current company. Same filtering as invoices.

#### `POST /api/v1/quotes`

Create a new draft quote. Request structure is similar to invoices.

#### `GET /api/v1/quotes/{id}`

Retrieve a specific quote by ID.

#### `POST /api/v1/quotes/{id}/convert`

Convert an `accepted` quote to a draft invoice in a single call.

**Request:**
```json
{
  "issue_date": "2026-06-25",
  "due_date": "2026-07-25"
}
```

**Response:**
```json
{
  "success": true,
  "invoice": { /* newly created invoice */ }
}
```

### Webhooks

#### `POST /api/v1/webhooks`

Subscribe to document events.

**Request:**
```json
{
  "url": "https://your-app.com/webhooks/ledgercore",
  "events": ["invoice.sent", "invoice.paid", "quote.accepted"],
  "active": true
}
```

**Response:**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "url": "https://your-app.com/webhooks/ledgercore",
  "events": ["invoice.sent", "invoice.paid", "quote.accepted"],
  "active": true,
  "secret": "wh_secret_xxxxxxxxxxxx"
}
```

#### `GET /api/v1/webhooks`

List all active webhook subscriptions for the company.

#### `DELETE /api/v1/webhooks/{id}`

Delete a webhook subscription.

**Webhook Signature Verification:**

All webhook payloads are signed with HMAC-SHA256:

```
Header: X-LedgerCore-Signature = "sha256=" + base64(HMAC-SHA256(secret, payload))
```

Verify in your receiver:
```python
import hmac
import hashlib
import base64

signature = request.headers.get("X-LedgerCore-Signature", "").replace("sha256=", "")
expected = base64.b64encode(
    hmac.new(
        secret.encode(),
        request.body,
        hashlib.sha256
    ).digest()
).decode()
assert hmac.compare_digest(signature, expected)
```

---

## Architecture

LedgerCore is structured using **Layered Clean Architecture** with **Hexagonal (Ports & Adapters)** discipline. The design ensures:

- **Zero framework coupling in the domain** — pure Python dataclasses and functions
- **Explicit async boundaries** — all I/O is async-aware and testable via ports
- **Legal compliance** — immutability of finalized documents and atomic numbering are enforced in the domain
- **Testability** — domain unit tests run in milliseconds; adapters are isolated and mockable

### High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Delivery["Delivery Layer (FastAPI)"]
        Routes["HTTP Routers<br/>(auth, invoices, quotes, webhooks)"]
        Middleware["Middleware<br/>(Auth, Rate Limit, Error Handling)"]
        Schemas["Pydantic v2 Schemas<br/>(DTOs)"]
    end

    subgraph Application["Application Layer (Use Cases)"]
        UC["Use Cases<br/>(CreateInvoice, ValidateInvoice,<br/>CreateQuote, ConvertQuote, ...)"]
        Ports["Ports (Abstract)<br/>(Repositories, Clock, Mailer,<br/>PdfRenderer, TaskDispatcher)"]
    end

    subgraph Domain["Domain Layer (Business Logic)"]
        FSM["State Machine<br/>(Invoice/Quote Lifecycle)"]
        Calc["Calculation Engine<br/>(VAT, Discounts, Totals)"]
        Entities["Entities & Value Objects<br/>(Invoice, Quote, Money,<br/>VatRate, User)"]
        Invariants["Business Invariants<br/>(Sequential Numbering,<br/>Immutability)"]
    end

    subgraph Infrastructure["Infrastructure Layer (Adapters)"]
        DB["SQLAlchemy<br/>PostgreSQL + Async"]
        Tasks["Celery<br/>Redis Broker"]
        PDF["WeasyPrint<br/>PDF Renderer"]
        Email["SendGrid<br/>Email Adapter"]
        Clock["SystemClock"]
    end

    subgraph External["External Services"]
        SendGrid["SendGrid<br/>Email API"]
        PG["PostgreSQL<br/>15"]
        Redis["Redis<br/>7"]
        Webhooks["Webhook<br/>Subscribers"]
    end

    Routes --> Schemas
    Middleware --> Routes
    Routes --> UC
    UC --> Ports
    UC --> Domain
    Ports --> Infrastructure
    Infrastructure --> External
    DB --> PG
    Tasks --> Redis
    Email --> SendGrid
```

### Domain-Driven Design: Entity Relationships

```mermaid
erDiagram
    USER ||--o{ INVOICE : owns
    USER ||--o{ QUOTE : owns
    COMPANY ||--|{ USER : has
    INVOICE ||--o{ LINE_ITEM : contains
    QUOTE ||--o{ LINE_ITEM : contains
    INVOICE ||--o{ CREDIT_NOTE : references
    QUOTE ||--o{ INVOICE : converts_to
    WEBHOOK_SUBSCRIPTION ||--o{ WEBHOOK_EVENT : triggers
```

### Request Flow Example: Validate Invoice (Draft → Sent)

```mermaid
sequenceDiagram
    Client->>+API: POST /invoices/{id}/validate
    API->>+UseCase: ExecuteValidateInvoice
    UseCase->>+Domain: invoice.transition_to_sent()
    Domain->>+Domain: FSM validates state
    Domain-->>-UseCase: ✓ Valid
    UseCase->>+NumberAllocator: Allocate next number
    NumberAllocator->>+DB: SELECT FOR UPDATE (lock)
    DB-->>-NumberAllocator: Number (e.g. INV-2026-0001)
    NumberAllocator-->>-UseCase: Number assigned
    UseCase->>+UnitOfWork: commit()
    UnitOfWork->>+DB: Persist invoice (state + number)
    DB-->>-UnitOfWork: ✓ Committed
    UnitOfWork-->>-UseCase: ✓ Persisted
    UseCase->>+TaskDispatcher: Enqueue PDF generation
    TaskDispatcher->>+Redis: Push task
    Redis-->>-TaskDispatcher: ✓ Queued
    TaskDispatcher-->>-UseCase: Task ID
    UseCase->>+TaskDispatcher: Enqueue email
    TaskDispatcher->>+Redis: Push task
    Redis-->>-TaskDispatcher: ✓ Queued
    TaskDispatcher-->>-UseCase: Task ID
    UseCase-->>-API: Success + task IDs
    API-->>-Client: 200 OK
    
    par Background Processing
        Celery->>+Worker: PDF generation task
        Worker->>+PdfRenderer: render(invoice)
        PdfRenderer->>+Disk: Write PDF
        Disk-->>-PdfRenderer: ✓ Saved
        PdfRenderer-->>-Worker: PDF path
        Worker-->>-Celery: ✓ Complete
        
        Celery->>+Worker: Email delivery task
        Worker->>+Mailer: send(invoice)
        Mailer->>+SendGrid: POST /mail/send
        SendGrid-->>-Mailer: 202 Accepted
        Mailer-->>-Worker: ✓ Sent
        Worker-->>-Celery: ✓ Complete
    end
```

---

## Deployment

### Docker Compose (Development & Production)

Build and start all services:

```bash
docker compose up --build
```

For production, override environment variables:

```bash
SECRET_KEY=your-long-secret-key \
SENDGRID_API_KEY=SG.xxx \
docker compose -f docker-compose.yml up -d
```

### Database Migrations

LedgerCore uses Alembic for schema management. To run migrations:

```bash
# Inside the container or with local Python:
alembic upgrade head
```

To create a new migration after schema changes:

```bash
alembic revision --autogenerate -m "add new column"
alembic upgrade head
```

### Health Checks

All services include health checks in Docker Compose:

```bash
# Check API health
curl http://localhost:8000/docs

# Check database
docker compose exec postgres pg_isready -U ledgercore -d ledgercore

# Check Redis
docker compose exec redis redis-cli ping
```

---

## Running Tests

### Local Test Execution

```bash
# Install dev extras
pip install -e ".[dev]"

# Run all tests
pytest

# Run with coverage
pytest --cov=src/ledgercore --cov-report=term-missing
```

### Test Categories

**Unit Tests (305 tests)** — No I/O, sub-millisecond execution:
- Domain: FSM transitions, calculation engine, value objects, errors
- Application: Use-case logic, port mocking, error handling

**Integration Tests (14 tests)** — SQLAlchemy ORM roundtrips:
- Repository layer: CRUD operations, atomic numbering, filtering
- Mapper layer: Entity ↔ ORM model transformations

**E2E Tests (21 tests)** — Full HTTP async testing:
- Authentication: register, login, token refresh, authorization
- Invoice workflow: create, list, retrieve, validate, error cases
- Quote workflow: create, list, retrieve, convert
- Webhook subscriptions: CRUD operations

### Test Framework

- **Test Runner**: pytest with pytest-asyncio
- **Database**: SQLite in-memory (async via aiosqlite) for integration/E2E
- **HTTP Client**: httpx with ASGI transport (no network calls)
- **Mocking**: Hand-written fakes (no mocking library) for cleaner tests

---

## Development Workflow

### Code Quality

LedgerCore uses strict linting and type checking:

```bash
# Run Ruff linter
ruff check src/ tests/

# Run Mypy type checker (strict mode)
mypy src/ledgercore

# Format code (if allowed by Ruff)
ruff format src/ tests/
```

### Python Version

All code targets **Python 3.11+** with:
- Type hints on every function (strict Mypy)
- No deprecated features
- Dataclasses instead of attrs for frozen domains

### Async Model

All I/O is async:
- FastAPI + Uvicorn (async request handling)
- SQLAlchemy with asyncpg (non-blocking database)
- httpx (async HTTP client for webhooks)
- Pydantic v2 (async validators if needed)

---

## Contributing

1. **Fork** the repository
2. **Create a feature branch**: `git checkout -b feature/your-feature`
3. **Write tests first** (TDD)
4. **Implement the feature** in the appropriate layer (domain, application, infrastructure, or API)
5. **Run the full test suite**: `pytest`
6. **Check code quality**: `ruff check` + `mypy src/ledgercore`
7. **Commit with a clear message**: `git commit -m "feat(domain): add credit note support"`
8. **Push** and **open a pull request**

### Branch Naming Conventions

- `feature/...` — New features
- `fix/...` — Bug fixes
- `refactor/...` — Code refactoring
- `docs/...` — Documentation updates
- `test/...` — Test additions

### Commit Message Format

Follow conventional commits:
- `feat(layer): add new feature` — New feature
- `fix(layer): resolve issue` — Bug fix
- `refactor(layer): improve code` — Code improvement
- `test(layer): add tests` — Test additions
- `docs: update readme` — Documentation

Example:
```
feat(domain): implement credit note state machine

Add support for credit notes as a form of invoice correction.
Credit notes are tied to original invoices and follow
a similar lifecycle (draft → sent → completed).

Closes #42
```

---

## License

This project is licensed under the **MIT License** — see the `LICENSE` file for details.

---

## Support & Contact

For issues, feature requests, or questions, please open an issue on the GitHub repository or contact the maintainer at **ndiaye.charles@proton.me**.

---

## Acknowledgments

- **Architecture Inspiration**: Domain-Driven Design (Eric Evans), Clean Architecture (Robert C. Martin)
- **Technologies**: FastAPI, SQLAlchemy, Celery, WeasyPrint, SendGrid
- **Testing Philosophy**: Hexagonal Architecture (Alistair Cockburn)
