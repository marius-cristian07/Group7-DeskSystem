# Backend HTTP contract

With the local backend running, open its generated API reference for request bodies, response fields and status codes. [Local OpenAPI](http://127.0.0.1:8080/docs)

- `GET /api/health` checks HTTP liveness. Group and cleaning settings expose runtime availability separately.
- `GET /api/desks` reads the live catalogue within a shared deadline. One failed detail read returns 502. A successful empty list means no desks were reported. Detail includes signed speed, health, individual fault flags, fault codes and ordered simulator errors. Unknown desk detail returns 404.
- `GET /api/stored-desks` reads PostgreSQL independently. Desk history and command endpoints accept inclusive timezone-aware time bounds and a bounded limit. Unknown saved desks return 404. Readings are newest first with errors in reading order. Legacy command statuses remain readable.
- `POST /api/desks/{desk_id}/height` accepts a whole-number target in range. A validated attempt returns delivery status, optional command ID, observed outcome, fault codes, last position/speed and separate storage or follow-up errors. A lost acknowledgement is uncertain. The API never replays an attempt.
  Optional `recover_collision: true` requests explicit simulator collision recovery. A fresh preflight must show a stationary desk with `Collision` status, anti-collision active, and all other fault flags false. The target must differ from the current height by at most 10 mm; otherwise the request returns 409 without sending. Recovery uses the same reservation, command recording and observed-result handling as single movements. Acceptance alone does not establish recovery. Normal single and group requests still reject active faults.
- Group creation reserves all requested desks, then warns before dispatch. A dashboard acknowledgement requires a visible warning and cancel control. Physical acknowledgements travel over USB. History has an offset cursor. [Group operations](group-operations.md)
- Cleaning schedules use saved desk IDs. Runs expose linked raise and return results. Use the run cancellation endpoint between phases. [Cleaning](s5-2-cleaning.md)
- Incidents, unresolved items and paged review records support inspection and explicit review. Review responses list all three kinds of resolved subject. [Review workflow](s6-3-review-workflow.md)

[Simulator input contract](desk-data-contract.md) · [Database installation](../database/SETUP.md)
