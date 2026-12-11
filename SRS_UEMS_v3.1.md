# University Event Management System (UEMS)
## Software Requirements Specification | Functional & Non-Functional Requirements (v3.1)

**Course:** Software Design and Architecture (Semester Project)  
**Scope:** One university, multiple societies and departments, shared events, registration, attendance, and student engagement. **Publish–Subscribe (Pub/Sub)** is the sole architectural style. All **11 functional feature areas** (`FR-01`–`FR-11`) and **14 non-functional attributes** (`NFR-01`–`NFR-14`) are in scope.  
**Frontend Platform:** Responsive **React** web application (desktop and mobile browsers).  

---

## 1. Functional Requirements

### Authentication and Roles (`FR-01`)
* **FR-01.01** The system shall allow students to create accounts and users to log in and log out via the React web application.
* **FR-01.02** The system shall allow administrators to activate, deactivate, and manage accounts.
* **FR-01.03** The system shall enforce server-side platform, organization, and event permissions on every protected API request.
* **FR-01.04** A user shall be able to hold student status and multiple scoped organizer roles concurrently.

### Organizations and Event Teams (`FR-02`)
* **FR-02.01** Administrators shall create, approve, update, and deactivate societies and departments.
* **FR-02.02** Each active organization shall have a designated lead and may have multiple organizer members.
* **FR-02.03** Organization leads shall invite, remove, and assign roles to members.
* **FR-02.04** Each event shall have at least one authorized manager; additional managers and check-in staff may be assigned.
* **FR-02.05** Authorized managers shall manage assigned events; check-in staff shall only access participant lookup and attendance for assigned events.
* **FR-02.06** The system shall revoke derived access immediately on membership or assignment removal and notify affected users.

### Cross-Society Collaboration (`FR-03`)
* **FR-03.01** Each event shall have one host organization and may have multiple co-host organizations.
* **FR-03.02** Host managers shall invite active organizations to collaborate; invited leads shall accept or decline.
* **FR-03.03** Accepted co-hosts shall assign eligible members to event roles, subject to host authorization.
* **FR-03.04** The host shall retain control of event submission, cancellation, and co-host removal; removal shall revoke permissions derived from that collaboration.

### Event Management and Approval (`FR-04`)
* **FR-04.01** Authorized organizers shall create drafts with title, description, category, venue, start/end time, capacity, and registration deadline.
* **FR-04.02** Host managers shall submit events for administrative approval. Administrators shall approve or reject with a recorded reason.
* **FR-04.03** Only approved and published events shall be visible for registration; material changes to venue, time, or capacity shall pause new registrations and require renewed approval.
* **FR-04.04** Authorized host managers shall update, cancel, or complete events; cancellation shall close registration and invalidate outstanding offers.
* **FR-04.05** Students shall browse, search, and filter published events by date, category, or organization and view seat availability in real time.

### Venue Conflict Detection (`FR-05`)
* **FR-05.01** Administrators shall maintain venues with capacity and availability.
* **FR-05.02** Organizers shall view venue availability and receive conflict feedback and available alternatives.
* **FR-05.03** The system shall reject overlapping confirmed reservations for the same venue and events exceeding venue capacity.
* **FR-05.04** Approval shall atomically confirm the venue reservation; cancellation or approved rescheduling shall release the old reservation.

### Registration Management (`FR-06`)
* **FR-06.01** Students shall register for published events before the deadline and receive a confirmed or waitlisted status.
* **FR-06.02** Students shall cancel active registrations and view registration history.
* **FR-06.03** The system shall prevent duplicate active registrations and capacity violations, including unexpired held seats and pending waitlist promotions.
* **FR-06.04** Authorized event staff shall view participants for assigned events.
* **FR-06.05** The system shall prevent registration after closure, cancellation, or deadline.

### Automatic Waiting List (`FR-07`)
* **FR-07.01** When capacity is full (or eligible queued students are waiting), eligible students shall be able to join or leave a first-in-first-out (FIFO) waiting list.
* **FR-07.02** When a seat becomes free, the system shall reserve it for the next eligible waiting student and issue a time-limited offer (default 15 minutes, or until registration deadline if earlier).
* **FR-07.03** Students shall accept or decline offers; acceptance shall atomically convert the held seat into a confirmed registration.
* **FR-07.04** Expired or declined offers shall release the seat and trigger promotion of the next eligible student, provided registration remains open.
* **FR-07.05** The system shall display waitlist status and offer expiry and notify affected students; no new direct registration shall bypass eligible queued students (enforced atomically at registration time).

### QR-Based Attendance (`FR-08`)
* **FR-08.01** The system shall generate a unique, unpredictable QR credential for each confirmed registration and display it in the React web UI.
* **FR-08.02** Authorized check-in staff shall scan QR credentials using the web browser camera (or enter/look up participants manually as a fallback) for assigned events.
* **FR-08.03** The system shall validate the active registration, event identity, authorized staff, and check-in window before recording attendance.
* **FR-08.04** The system shall prevent duplicate check-ins and invalidate credentials on registration or event cancellation.
* **FR-08.05** Authorized managers shall correct attendance with a recorded reason; students shall view their attendance history.

### Notifications and Personalized Subscriptions (`FR-09`)
* **FR-09.01** Students shall follow or unfollow societies and event categories and manage announcement preferences.
* **FR-09.02** The system shall notify matching followers when an event is published, without duplicate notifications for overlapping subscriptions.
* **FR-09.03** The system shall send registration confirmations, cancellations, waitlist offers, and reminders to affected users regardless of promotional subscriptions.
* **FR-09.04** Registered students shall receive event change and cancellation alerts; organizers shall receive approval and collaboration updates.
* **FR-09.05** Users shall view in-app notifications in the React web UI (updated via live transport or polling) and mark them as read.

### Reporting and Live Dashboard (`FR-10`)
* **FR-10.01** Authorized organizers shall view registration totals, held seats, waitlist counts, check-ins, and attendance percentages for assigned events.
* **FR-10.02** Live dashboards in the React web UI shall update automatically (via SSE/WebSockets) as registration, offer, and attendance events occur.
* **FR-10.03** Organization leads shall view aggregate statistics for their organization; administrators shall view university-wide statistics.
* **FR-10.04** Authorized organizers shall export participant and attendance reports; access shall follow event permissions.
* **FR-10.05** Reports shall identify their last refresh time and avoid double-counting collaborative events in university totals.

### Student Activity Passport (`FR-11`)
* **FR-11.01** The system shall build a private student profile of verified event attendance and completed, verified event organizer assignments.
* **FR-11.02** The passport shall display activity dates, categories, organization names, and participation roles.
* **FR-11.03** Students shall view and export their own activity history from the web UI.
* **FR-11.04** Attendance corrections and revoked organizer participation shall update the passport; cancelled or merely registered events shall not count as attendance.
* **FR-11.05** Upon event completion, host event managers or administrators shall be able to verify or revoke organizer contributions for assigned team members, triggering passport updates via domain events.

---

## 2. Non-Functional Requirements

| ID / Attribute | Requirement / Acceptance Target |
| :--- | :--- |
| **NFR-01 Performance** | 95% of ordinary API requests complete within 2 seconds under 50 concurrent users. |
| **NFR-02 Scalability** | Support 50 concurrent users; subscriber workers can scale independently without publisher code changes. |
| **NFR-03 Security** | Hash passwords securely; enforce current scoped permissions for all protected operations; enforce TLS (HTTPS) in deployment (required for browser camera QR scanning). |
| **NFR-04 Reliability** | Persist domain events atomically with state changes (transactional outbox); use durable queues and manual acknowledgements after successful processing. |
| **NFR-05 Maintainability** | Document module responsibilities, data ownership boundaries, and versioned event contracts; automated tests cover critical workflows. |
| **NFR-06 Extensibility** | A new independent subscriber can be introduced without modifying existing publisher logic. |
| **NFR-07 Usability** | Responsive React web interface usable on desktop and mobile browsers; clear success, validation, waiting-list, and error states. |
| **NFR-08 Data Integrity** | Transactions and database constraints prevent overbooking, duplicate attendance, duplicate active registrations, waitlist bypasses, and overlapping venue bookings. |
| **NFR-09 Fault Isolation** | A failed reporting, passport, or notification subscriber shall not block authoritative registration or check-in operations. |
| **NFR-10 Recoverability** | Bounded retries, dead-letter queues (DLQs), and authorized replay; repeated message delivery shall not duplicate effects (idempotent consumers). |
| **NFR-11 Auditability** | Record actor, action, target, timestamp, and reason for approvals, role changes, cancellations, contribution verifications, and attendance corrections. |
| **NFR-12 Freshness** | 95% of live dashboard and passport updates appear within 5 seconds under normal operating conditions; display last refresh timestamp. |
| **NFR-13 Privacy** | Expose passport and participant data only to authorized users; avoid sensitive personal data in broker payloads. |
| **NFR-14 Observability** | Record correlation IDs and processing errors; monitor queue backlog and failed/dead-lettered messages. |

> **Note on Targets:** Proposed targets and rules—50 concurrent users, 2-second API latency, 5-second projection lag, and a configurable 15-minute waitlist offer—are design targets for evaluation, not measured production benchmarks.
