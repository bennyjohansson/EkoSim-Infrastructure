# EkoSim independent platform release

The source lock `sources.json` pins the stable engine and Web commits. The
publish workflow checks out those exact public repositories, builds four images
from the reviewed infrastructure commit, runs engine/source/full-stack tests,
and publishes `ghcr.io/bennyjohansson/ekosim-{engine,api,frontend,postgres}` only
on main. The artifact records immutable image digests. A push never deploys.

The production manifest binds `infra_commit`, `engine_commit`, `web_commit`,
`engine_image`, `api_image`, `frontend_image`, `postgres_image`, `env_sha256` and
`previous`. `previous` is `initial` only for the first activation with no existing
containers, names, release record or database volume. Later it is a comma-joined
list of the exact current engine, API, frontend and PostgreSQL image IDs, in that
order. All values are strings. Approval is `APPROVE <sha256>`, where SHA-256 is
computed over sorted compact Python JSON serialization of this complete manifest.

The owner-only manual release requires successful exact-source publication and
source/image labels. An authenticated SSH connection stages immutable scripts
and configuration into a root-owned per-run directory. A detached worker binds
staged content, manifest and canonical `/opt/ekosim` directory, records durable
outcomes and prevents duplicate application on rerun. It retains execution after
SSH/client cancellation; the exact same run reconnects. Failed/interrupted or
changed requests require diagnosis and a newly reviewed dispatch. Registry tokens
travel only on stdin to a scoped private Docker config removed by the worker.

Canonical PostgreSQL is the only data store. The independent named volume is
`ekosim_postgres_data`; production images contain no default user/admin accounts.
The existing development sample seed is deliberately replaced in the database
image by the production seed. New auth and PostgreSQL secrets belong only to
EkoSim and must be distinct random values of at least 32 characters in a root-owned
mode-600 `/opt/ekosim/.env`. No email sending flow is introduced. There is no
SQLite persistence or cross-application authentication dependency.

All services have finite memory/swap/CPU/PID limits and rotated logs. The simulator,
API and PostgreSQL have no host publications and share only EkoSim's internal
network. The sole gateway is `127.0.0.1:8083`. The host's separately approved
HTTPS listener uses `https://35.226.113.17:8443/ekosim-app/`, strips the prefix when
proxying, and strips cookies so HomeApp cookies cannot be forwarded between ports.
Port 8443 provides a distinct browser origin; never mount this app on HomeApp's
443 origin. No new domain or paid infrastructure is required.

Before activation, independently verify the exact image/config candidate,
production JWT/auth and cross-country denial, persisted signup, simulation
progress, enforced limits, private service boundaries and neighbor continuity.
The workflow's disposable full-stack test uses synthetic users and no production
secrets. The live release repeats synthetic auth/cross-country denial, database
readiness and bounded progress. No sustained capacity or 12-hour soak is claimed;
that remains future operational validation. A failed check stops further mutation
and records the actual result; no backup/export, cleanup, reset or automatic
rollback is included for the current disposable hobby data.

The deployment repository at `/opt/ekosim/repository` is read-only source input
for staging; `/opt/ekosim/.env` is outside it. GitHub SSH secrets are
`GCP_VM_HOST`, `GCP_VM_USER`, `GCP_SSH_KEY`, `GCP_SSH_KNOWN_HOSTS`. The known host key
must come from independently authenticated GCP access, never an unverified scan.
Older development/prod deployment helpers do not implement this approval contract
and must not be used for the platform deployment.

Neighbor checks retain all non-EkoSim listed container identities, including
stopped workloads. The one pre-existing dead Financial Copilot Nginx metadata
record is represented by its exact full ID/name/image/dead state even if Docker
cannot inspect it. A new uninspectable object, a changed record, an unhealthy
running neighbor or any baseline change still stops the release. This preserves
that unrelated defect without claiming it is repaired or safe to start.
