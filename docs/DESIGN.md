# Design decisions and acceptance criteria

## Scope

The MVP is a single-user, provider-independent monitoring engine. SQLite is chosen over PostgreSQL to minimize cost and operations. It is not a multi-tenant SaaS and does not collect other students' credentials. The original OBS bot is not used as a state writer by this project.

## Invariants

- No event for the initial snapshot or unchanged grades.
- Stable assessment IDs distinguish repeated assessment names.
- Validation failure never overwrites the last known good snapshot.
- Snapshot and events are written in the same database transaction.
- Failed delivery remains pending, including after restart; retry is at least once.
- Demo and real delivery modes cannot share a database accidentally.
- API data is protected by Basic authentication; deployment must use a private transport or HTTPS.

## Live SABİS integration (read-only adapter implemented; live access unverified)

Use only an authorized data source or an ordinary browser session on a private VM. A human must complete security checks when requested. Never use stealth tooling, challenge token reuse, CAPTCHA solvers or unauthorized access. A persistent profile is sensitive; keep it on private storage. The adapter should expose explicit authentication-required and partial-data errors. Do not enable production polling until a real login, OIDC callback, grade parse, repeat session check and valid snapshot are verified. Test notification and persistence with an isolated state store before using actual grades.

## Deployment acceptance checklist

1. CI passes on the supported Python versions.
2. Container build and persistent volume survive restart.
3. Real login and second independent poll are verified by the account owner.
4. Unchanged grades do not send messages; an isolated controlled grade change sends one notification.
5. A delivery failure retains its event and retries after restart.
6. Login/parse failure preserves the baseline; authentication alert is rate limited.
7. A 15-minute worker runs while the personal computer is off; cloud quota and cost are checked.
8. Security review confirms no public grade data, secret leaks or exposed remote browser ports.
