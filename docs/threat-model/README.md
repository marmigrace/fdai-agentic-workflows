# Threat model status

Review required before implementation. Threats: forged/replayed approval, scope escalation, duplicate mutation, prompt injection in runbooks, untrusted tool output, secret leakage, and unbounded model/tool calls. MVP tools are simulated; no production identities or cluster write permissions.