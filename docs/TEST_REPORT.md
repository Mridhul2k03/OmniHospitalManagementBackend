# OMNI HMOS — Final Automated Test Report (Segment 14)

## 1. Baseline vs. Final Comparison

| Metric | Segment 01 Baseline | Segment 14 Final | Notes |
| :--- | :--- | :--- | :--- |
| **Total Automated Tests Collected** | `43` | `113` | `+70` new security, isolation, financial, operations, real-time, contract, & hardening tests |
| **Passed** | `43` | `113` | `100%` pass rate in final run |
| **Failed** | `0` | `0` | Zero failures |
| **Skipped** | `0` | `0` | Zero skipped assertions |
| **Execution Time** | — | `29.98s` | SQLite in-memory + Channels `InMemoryChannelLayer` + eager Celery |

---

## 2. Final Verification Command Outputs

- `.\env\Scripts\python.exe manage.py check`: `System check identified no issues (0 silenced).`
- `.\env\Scripts\python.exe manage.py check --deploy --settings=config.settings.production`: Completed cleanly with `7` warnings (`3` `drf_spectacular.W001` shared enum-name notices + `4` expected `hmos.W001`–`W004` development `.env` warnings).
- `.\env\Scripts\python.exe manage.py makemigrations --check --dry-run`: `No changes detected`.
- `.\env\Scripts\python.exe manage.py spectacular --validate --file schema.yml`: `Errors: 0 (0 unique)`, `Warnings: 3 (3 unique)` across `264` OpenAPI paths.
- `.\env\Scripts\python.exe -m pytest -v`: **`113 passed, 0 failed, 3 warnings in 29.98s`** (after all final application code edits).

---

## 3. Test Suite Coverage Inventory

| Test File | Tests | Scope Covered |
| :--- | :---: | :--- |
| `tests/test_accounts.py` | `15` | JWT login/logout, HttpOnly cookies, CSRF double-submit, token rotation/revocation, OTP email/phone registration & cooldown/attempt limits, password reset & complexity, privilege escalation guards |
| `tests/test_api_contracts_and_schema.py` | `4` | OpenAPI `/api/schema/`, Swagger UI, ReDoc, `schema.yml` parity, `400`/`401`/`403`/`404` envelopes, `X-Correlation-ID`, pagination, filtering/searching/ordering, casing compatibility, `/auth/me/` & `/auth/permissions/` |
| `tests/test_billing_and_financial_architecture.py` | `6` | `Decimal` rounding (`USD`/`JPY`/`KWD`), unified folio posting, idempotency, voids, discounts/adjustments RBAC, split payments, over-refund guards, financial immutability (`405`), night audit, GL CSV export |
| `tests/test_channels_and_hr.py` | `4` | OTA channel config vs external integration boundary (`501`), property/rate-plan mapping guards, HR employee property membership, duplicate `on_duty` prevention, attendance transitions, PII masking, reporting |
| `tests/test_corporate_pricing_loyalty.py` | `4` | Region-scoped KPIs, RevenueMix (`POSTED` `ChargeEvent`s), empty states, Board Pack PDF, Shareholder `authorized_properties` & certified filings/vouchers, deterministic pricing priority/conflicts, loyalty validations |
| `tests/test_dining_and_kitchen.py` | `3` | Multi-station KOT routing, item-to-order rollup, cancel recalculation, duplicate-free dining folio posting, property/RBAC/WS channel checks |
| `tests/test_final_security_and_readiness.py` | `4` | Mass-assignment prevention (`Property`, `GuestProfile`, `Room`), upload extension/size/traversal validation, SQL injection search safety, OTP `429` throttling, `/health/` & `/ready/` probes, production settings invariants |
| `tests/test_hmos_specification_endpoints.py` | `14` | Backward-compatibility suite for pricing, loyalty, walk-in, digital check-in, folios, dining, KOT, housekeeping, maintenance, transport, security, cloakroom, inventory, spa, banquets, OTA channels, corporate/shareholder |
| `tests/test_housekeeping_and_maintenance.py` | `3` | Housekeeping & maintenance workflows, assign/claim RBAC, room assignability guards (`OUT_OF_ORDER`/`MAINTENANCE_BLOCKED`), turnover handoffs |
| `tests/test_inventory_and_procurement.py` | `3` | Stock adjustments, idempotency, negative-stock prevention, PO goods receipt, departmental `consume` RBAC, concurrent stock consumption safety |
| `tests/test_operations_persistence.py` | `3` | Baseline persistence, KOT event replay, authoritative room updates |
| `tests/test_pms_lifecycle_and_concurrency.py` | `4` | End-to-end guest stay lifecycle, reservation modification re-locking, group bookings, guest ID masking, concurrent booking double-booking prevention |
| `tests/test_property_isolation.py` | `8` | Cross-tenant header spoofing (`403`), SuperAdmin fail-closed & audited switch, single/multi-property isolation, Celery/cache/storage isolation, WebSocket UUID authorization |
| `tests/test_rbac_authorization.py` | `6` | 20-role boundaries, department least privilege, action-level void/refund, shareholder read-only & PII masking, guest self-service, `UserRoleAssignment`, `/auth/permissions/` |
| `tests/test_realtime_and_events.py` | `6` | Production Redis/Celery checks, transactional outbox rollback/idempotency/redaction/retry/dead-letter, Celery tenant tasks, room/frontoffice/exec events, WS auth modes/revocation/isolation/replay/ack |
| `tests/test_reservations.py` | `4` | Availability search, inventory lock, idempotency key deduplication, cancellation release |
| `tests/test_spa_and_events.py` | `2` | Spa therapist overlap, event capacity/date/venue conflict locking, BEO folio posting, isolation |
| `tests/test_subscriptions_and_platform.py` | `4` | Starter/Pro/Enterprise module & quota limits, upgrades, blocked over-quota downgrades, suspended/trial-expired blocking & recovery, live MRR/ARR & audit logs |
| `tests/test_tenancy.py` | `3` | Tenant A/B property isolation and shareholder perimeter |
| `tests/test_transport_security_cloakroom.py` | `2` | Fleet/driver dispatch & folio billing, security gate & cloakroom PII masking & isolation |

---

## 4. Environment Limitations & Unexecuted Live Infrastructure Tests

- **PostgreSQL Live Concurrency Tests**: NOT EXECUTED on the Windows development host because the installed `psycopg==3.3.5` package lacks `psycopg_binary` and Windows lacks `libpq` on `PATH` (`ImportError: no pq wrapper available`). Concurrency safety under `SELECT ... FOR UPDATE` was verified via SQLite thread-pool tests, and staging PostgreSQL execution via `docker-compose.yml` (`Dockerfile` installs `libpq5`/`libpq-dev`) is required prior to production cutover.
- **Live Redis PubSub & Multi-Worker Celery Tests**: Automated tests ran with `InMemoryChannelLayer` and `CELERY_TASK_ALWAYS_EAGER=True`; live Redis/Daphne/Celery worker integration must be smoke-tested in Docker staging.
