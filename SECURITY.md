# Security

Report suspected vulnerabilities privately to the repository maintainers through GitHub's **Report a vulnerability** action if enabled. Otherwise, request a private maintainer channel before sharing reproduction details. Share a minimal sanitized reproduction and affected version. Keep secrets, raw journals, and exploit details out of public issues.

GoodBot is experimental. Run it as an ordinary user in a disposable development checkout with a trusted host, trusted interpreter and dependencies, and a trusted local Ollama service.

## Boundaries

- The durable worker proposes one new `examples/*.py` path. The supervisor checks the proposal against the recorded base and allowed path. It never applies the candidate to the source checkout.
- Verification uses fresh per-case Bubblewrap workspaces. The workspace and selected runtime mounts are read-only, the environment is cleared, and the generated program runs in an isolated network namespace under resource limits.
- Protected expected outputs and the supervisor journal stay outside the candidate sandbox. Model output, retrieved lessons, and specialist diagnoses are reference data. Only the independent verifier can produce a verified receipt.
- The interactive CLI has its own mode and confirmation controls. Always inspect workspace actions and use a disposable environment.

## Known limits

Bubblewrap depends on the Linux kernel and the trusted mounted runtime. Workspace path checks assume a trusted workspace root and are not a race-free transaction against another hostile host process. The same-account Git, journal, and logs are inside the trust boundary. The inference lock covers cooperating GoodBot clients, and server-side teardown after a killed client has not been measured. Acceptance cases check stated behavior only. Administrator review still governs deployment.
