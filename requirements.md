# **Functional and Technical Specifications Document**

## **Project: Invoice & Quote Management API (Core Service)**

This specification defines the functional, technical, and security requirements for developing a REST API for managing invoicing and quotes for freelancers and SMEs. The goal is to design a robust, highly secure, and production-ready service.

## **1\. Project Objectives**

* **Automate** the life cycle of commercial documents (quote → invoice → payment → reminder).  
* **Ensuring legal compliance** (immutability of finalized invoices, sequential numbering).  
* **Offer third-party integration** via a system of Webhooks to allow customers to interconnect their own tools.  
* **To serve as a technical showcase** on a portfolio demonstrating mastery of asynchronous architectures and good backend production practices.

## **2\. Functional Specifications**

### **2.1. User and Role Management (RBAC)**

The application must manage three types of roles with strict permissions:

* **Administrator (Owner):** Full access to company configuration, financial statistics, member management, and billing.  
* **Manager:** Can create, modify (if draft) and send quotes/invoices. No access to critical settings or customer deletion.  
* **Client (External Viewer):** Read-only access via a dedicated space to view and download your own quotes and invoices.

### **2.2. Document Lifecycle (State Machine)**

**Strict business rule:** Once an invoice has been validated and sent, it cannot be modified or deleted. In case of an error, a credit note (correction) must be issued.
```
\[Draft\] ──► \[Sent\] ──┬──► \[Paid\]  
                         └──► \[A retard (Overdue)\]
```
* **Had to:** Draft → Sent → Accepted / Rejected / Expired. A quote*Accepted*must be able to be converted into an invoice in a single API call.  
* **Bill :** Draft → Sent → Paid / Late / Cancelled (Credit).

### **2.3. Financial Calculation Engine**

The API must calculate automatically and accurately with each item modification:

* The total amount excluding taxes (HT).  
* Value Added Tax (VAT) per line (multiple rate management: 20%, 10%, 5.5%, 0% \- VAT exemption).  
* Overall or per-line trade discounts (as a percentage or fixed value).  
* The total amount including all taxes (TTC).

### **2.4. Asynchronous Processing and Automation**

* **PDF generation:** As soon as a document changes to the "Sent" status, a professional PDF is generated in the background from a clean HTML/CSS template.  
* **Sending emails:** Routing documents to clients via the SendGrid API with the PDF as an attachment.  
* **Automatic reminders:** A daily script (Cron job) identifies invoices with the status "Overdue" relative to theirdue\_dateand triggers a follow-up email to the client.

## **3\. Technical Specifications & Architecture**

### **3.1. Stack Technique**

* **Language :** Python 3.11+  
* **Framework API :** FastAPI (Asynchrone, validation via Pydantic)  
* **Database:** PostgreSQL 15 (Relational Persistence and Indexing)  
* **ORM & Migrations :** SQLAlchemy (Async) \+ Alembic  
* **Asynchronous Task Management:** Celery (or ARQ) \+ Redis (Broker & Cache)  
* **Conteneurisation :** Docker & Docker Compose

### **3.2. Software Architecture**

The project will apply a**Architecture en Couches (Clean Architecture light)**to isolate business logic from infrastructure details:

| Layer | Main role | Components |
| :---- | :---- | :---- |
| **Transport / API** | Handles HTTP requests and route exposure. | routers, middlewares |
| **Validation (DTO)** | Validates incoming and outgoing API data. | DiagramsPydantic |
| **Field / Profession** | Contains the calculation rules, the state machine, and the services. | services/, fsm.py |
| **Data Access** | Manages communication with PostgreSQL. | ModelsSQLAlchemy |

## **4\. Main Endpoint Specifications (Excerpt)**

The API must comply with RESTful standards, use cursor (or offset) pagination for data lists, and document each route via OpenAPI (Swagger).

| Method | Route | Description | Protection |
| :---- | :---- | :---- | :---- |
| POST | /api/v1/auth/register | Business account creation | Public |
| POST | /api/v1/auth/login | Login (Returns Access Token \+ Refresh Token) | Public |
| POST | /api/v1/auth/refresh | Access Token renewal via HttpOnly cookie | Public |
| GET | /api/v1/invoices | Filtered and paginated list of invoices (status, client, date) | Authenticated |
| POST | /api/v1/invoices | Creating an invoice in Draft mode | Admin / Manager |
| POST | /api/v1/invoices/{id}/validate | Finalize the invoice, generate the sequential number and the PDF | Admin / Manager |
| GET | /api/v1/invoices/{id}/download | Downloading the PDF file | Authenticated / Customer |
| POST | /api/v1/webhooks/subscriptions | Registering a third-party webhook URL | Admin |

## **5\. Safety and Performance Requirements**

### **5.1. Data Security**

* **Authentication:** Refresh Token stored in a secure cookieHttpOnly, Secure, SameSite=Strictto block XSS attacks. Passwords are hashed using the algorithmArgon2orBcrypt.  
* **Rate Limiting :** Limitation to 100 requests per minute per API/IP key on standard routes, and 5 requests per minute on authentication routes to counter brute-force attacks.  
* **Signature des Webhooks :** Each payload sent to a third-party webhook must include a headerX-Webhook-Signaturecontaining a hashHMAC-SHA256generated from a shared secret key.

### **5.2. Financial Reliability**

* **Amount storage:** Prohibition on using the typeFloatin the database for money calculations to avoid rounding errors. Strict use of the typeNumeric(10, 2\)(or equivalent)Decimala Python).  
* **Invoice numbering:** Implementation of a lock (Database Lock) or a dedicated PostgreSQL sequence during validation to ensure that no invoice has the same number, even in the case of simultaneous queries.

## **6\. Test and Deployment Strategy**

### **6.1. Testing Strategy**

The API must display a minimum code coverage of**80%**.

* **Unit Tests (Pytest):** Isolated validation of VAT calculations, discounts and state machine transitions.  
* **Integration Tests:** Simulation of HTTP requests on an ephemeral PostgreSQL test database (via Docker) to validate the complete behavior of the endpoints (e.g., invoice creation $\\rightarrow$, status verification $\\rightarrow$, security header validation).

### **6.2. CI/CD (DevOps)**

* **Pipeline GitHub Actions :** Triggered at eachPull RequestorPushon the main branch.  
  * Step 1: Static code analysis (Linting withRufforFlake8typing withMypy).  
  * Step 2: Launching the test containers (Postgres, Redis) via Docker Compose.  
  * Step 3: Executing the Pytest test suite.  
* **Deployment :** Packaging the application in a lightweight, multi-stage production Docker image based on a Python-Alpine environment.

