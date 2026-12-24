# Case study status

First slice implemented (FDAI-04) against simulated tools. Not ready to publish: there are no measured results beyond test counts, and the gateway and evaluation interfaces are stubs.

What exists: a durable governed workflow that waits for a human approval before one mock action, with tests for restart, rejection, expiry, replay, cancellation, concurrency, tool allow-list and injection. See the [solution overview](../architecture/solution-overview.md) and [threat model](../threat-model/README.md).

Still needed before a case study: the business problem and constraints write-up, real FDAI-01 and FDAI-02 integration, measured task and evidence results through FDAI-02, an independent review, and the optional single-agent versus specialist comparison. Never claim unmeasured outcomes.
