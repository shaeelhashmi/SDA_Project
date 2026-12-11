# University Event Management System (UEMS)
## Architecture Design Document (v3.2)

**Course:** Software Design and Architecture (Semester Project)  
**Companion SRS:** [SRS_UEMS_v3.2.md](./SRS_UEMS_v3.2.md)

---

## 1. Architectural Style & Justification

UEMS uses a **Hybrid Architecture**:
1. **Client–Server (REST + SSE):** A responsive **React** web frontend communicates with a **Python / FastAPI** backend over HTTPS.
2. **Layered Modular Monolith:** The backend is organized into cohesive domain modules (`identity`, `organizations`, `venues`, `events`, `registration`, `attendance`, `notifications`, `reporting`, `passport`, `audit`), each with clear **Facade**, **Service**, and **Repository** layers and strict table/schema ownership (`NFR-05`).
3. **Event-Driven Publish–Subscribe (Primary Inter-Module Style):** Cross-module side effects (notifications, live dashboard projections, Activity Passport updates, audit logging, and pluggable extensions like certificate generation) communicate exclusively via domain events through a **RabbitMQ** topic exchange using the **Transactional Outbox** pattern.

### Quality-Attribute Trade-Offs
* **Strong Consistency (ACID):** Used for seat capacity, synchronous FIFO waitlist promotion, venue conflict detection, and QR check-in validation so double-booking is impossible.
* **Eventual Consistency (≤ 5s):** Used for dashboards, notifications, and Activity Passport projections via Pub/Sub, providing **fault isolation** (`NFR-09`) and **extensibility** (`NFR-06`) at the cost of slight projection lag and operational complexity.

---

## 2. Design Pattern Mapping

| Design Pattern | Where Applied in UEMS | Purpose |
| :--- | :--- | :--- |
| **Observer / Pub–Sub** | `EventBus` + RabbitMQ topic exchange + subscriber workers | Decouples publishers from reporting, notifications, passport, and audit consumers. |
| **State** | `EventStateMachine` & `RegistrationStateMachine` | Enforces valid lifecycle transitions (`Draft → Submitted → Approved → Published → Completed/Cancelled`). |
| **Strategy** | `NotificationChannel` (`InAppChannel`, `EmailChannel`) & `ReportExporter` (`CSVExporter`, `PDFExporter`) | Allows swapping or adding delivery/export formats without modifying callers. |
| **Factory** | `DomainEventFactory` | Standardizes creation of versioned event envelopes (`eventId`, `correlationId`, `occurredAt`, `payload`). |
| **Repository** | Per-module `Repository` classes | Isolates SQLAlchemy queries and enforces per-module data ownership. |
| **Facade** | Per-module `Service` / `Facade` classes | Exposes a clean public interface for each module while hiding internal helpers. |
| **Singleton** | App `Settings` & `BrokerConnectionManager` | Reuses configuration and RabbitMQ/SSE connection pools. |

---

## 3. UML & Architectural Diagrams

### 3.1 Component & Pub/Sub Architecture
```mermaid
flowchart LR
    React["React Web App (Desktop & Mobile)"] -->|REST / HTTPS| API["FastAPI Modular Monolith"]
    API -->|SSE Stream| React

    subgraph Backend Modules
        Auth["Identity & Organizations"]
        Ev["Events & Venues"]
        Reg["Registration & Sync Waitlist"]
        Att["QR Attendance"]
        Outbox[("Transactional Outbox")]
    end

    API --> Auth & Ev & Reg & Att
    Auth & Ev & Reg & Att --> Outbox
    Outbox -->|Relay| RMQ(("RabbitMQ Topic Exchange"))

    RMQ --> Notif["Notification Worker (In-App + Email)"]
    RMQ --> Rep["Reporting Projection Worker"]
    RMQ --> Pass["Activity Passport Worker"]
    RMQ --> Audit["Audit Log Worker"]
    RMQ -.->|"Pluggable Extension (NFR-06)"| Cert["Certificate Worker"]

    DB[("PostgreSQL (Per-Module Schemas)")]
    Auth & Ev & Reg & Att --> DB
    Notif & Rep & Pass & Audit --> DB
```

### 3.2 Event Lifecycle State Diagram
```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Submitted : submitForApproval()
    Submitted --> Approved : approve(admin)
    Submitted --> Draft : reject(admin, reason)
    Approved --> Published : publish()
    Published --> Submitted : materialChange()
    Published --> Completed : complete()
    Draft --> Cancelled : cancel()
    Submitted --> Cancelled : cancel()
    Approved --> Cancelled : cancel()
    Published --> Cancelled : cancel()
```

### 3.3 Sequence Diagram: Synchronous Waitlist Promotion + Async Notification
```mermaid
sequenceDiagram
    actor S1 as Student 1 (Confirmed)
    actor S2 as Student 2 (Waitlist #1)
    participant API as Registration Facade
    participant DB as PostgreSQL
    participant RMQ as RabbitMQ
    participant NW as Notification Worker

    S1->>API: DELETE /registrations/{id}
    API->>DB: BEGIN TRANSACTION
    API->>DB: Lock Event capacity row (FOR UPDATE)
    API->>DB: Mark S1 Registration = Cancelled
    API->>DB: Pop S2 from FIFO Waitlist, create SeatOffer (2h hold)
    API->>DB: Insert OutboxEvent(RegistrationCancelled, SeatOffered)
    API->>DB: COMMIT
    API-->>S1: 200 OK (Cancelled)

    Note over DB,RMQ: Outbox Relay publishes events
    RMQ->>NW: Deliver SeatOffered
    NW->>DB: Check ProcessedEvent (Idempotency)
    NW->>DB: Save In-App Notification + Send Email
    NW-->>S2: Email & Live SSE Alert ("Seat Offered - 2h to accept")
```

### 3.4 Deployment Diagram
```mermaid
flowchart TB
    Browser["User / Staff Browser (React SPA)"] -->|HTTPS| Nginx["Reverse Proxy / Static Server"]
    Nginx -->|/api/*| FastAPI["FastAPI Backend Container"]
    FastAPI --> PG[("PostgreSQL 16")]
    FastAPI --> RMQ["RabbitMQ 3"]
    Worker["Subscriber & Scheduler Worker Container"] --> PG
    Worker --> RMQ
```

---

## 4. Database Schema Ownership

Each module owns its tables (mapped to separate PostgreSQL schemas in production):
* `identity`: `users`, `user_roles`, `organizations`, `memberships`
* `events`: `venues`, `venue_reservations`, `events`, `event_organizations`, `event_team_members`, `approvals`
* `registration`: `registrations`, `waitlist_entries`, `seat_offers`
* `attendance`: `qr_credentials`, `attendances`
* `notifications`: `categories`, `subscriptions`, `notifications`
* `reporting`: `event_metrics`
* `passport`: `activity_entries`
* `shared_infra`: `outbox_events`, `processed_events`, `audit_logs`
