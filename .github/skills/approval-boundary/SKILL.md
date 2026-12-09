---
name: approval-boundary
description: "Use for approval boundary work in this repository. Before any mutation verify persisted approval ID, approver identity, expiry, exact action and scope, and idempotency key."
---

# Approval boundary
Before any mutation verify persisted approval ID, approver identity, expiry, exact action and scope, and idempotency key. Deny missing/expired/mismatched approvals. Audit decision; never allow model-generated state to substitute for approval.
