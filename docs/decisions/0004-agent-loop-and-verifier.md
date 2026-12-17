# 0004: Hand-written agent loop and verifier

## Decision

Implement the tool-calling loop by hand with temperature 0, 12 tool-call and 120-second limits, `run_python` retries up to 3 times, a citation/number verifier with one correction round, and persisted run logs/traces.

## Why

The brief requires a readable, testable loop without an agent framework. Deterministic checks enforce evidence rules even when the model drifts.

## Consequences

Verifier failures are sent back to the model once; a second failure is returned with `verifier_passed=false`. Number checking ignores citation markers such as `[1]` and normalizes Vietnamese dotted numbers.
