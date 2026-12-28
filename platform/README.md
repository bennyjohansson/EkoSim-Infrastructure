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

The simulation pauses when no logged-in person has used EkoSim for 15 minutes
(`SIMULATION_IDLE_SECONDS`) and continues within seconds of the next use.
`/health/simulation` then reports `paused` with 200.

All services have finite memory/swap/CPU/PID limits and rotated logs. The simulator,
API and PostgreSQL have no host publications and share only EkoSim's internal
network. Only the frontend also joins an app-owned gateway network so Docker's
host port mapping is reachable; no private service joins that network. The sole gateway is `127.0.0.1:8083`. The host's separately approved
HTTPS listener uses `https://ekosim.bennyjohansson.dev/ekosim-app/`, strips the prefix when
proxying, and passes only EkoSim's own session and login cookies.
Its own hostname provides a distinct browser origin; never mount this app on another
app's hostname. The API accepts this one origin only, so logins from the earlier
`https://35.226.113.17:8443` address are refused.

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


### Existing authenticated GCP access and offline images

When repository-specific deployment SSH secrets are absent, the operator may
use existing authenticated GCP/IAP SSH to stage and execute the same protected
worker. This does not provision new credentials or weaken the owner/release
approval. The successful main-push publish run produces the `offline-release-images`
artifact containing `images.tar.gz` and `offline-images.json`. Its metadata binds
the infrastructure/component commits, all four published registry digests, the
four exact Docker image IDs, and the compressed archive SHA-256.

Before staging, verify the exact publish run succeeded on the accepted main
commit, the metadata matches its component source lock and published digest
artifact, and the archive matches its SHA-256. Extend the ordinary release
manifest with the complete set `archive_sha256`, `engine_image_id`, `api_image_id`,
`frontend_image_id`, `postgres_image_id`; the existing canonical manifest hash
and `APPROVE <sha256>` now bind those fields too. Partial archive fields fail.
Do not hand-edit or relabel another image to satisfy these identities.

Stage the accepted `platform` and `scripts/platform` git objects under a new
root-owned mode-755 `/var/lib/ekosim-platform-releases/<numeric-run-id>` directory.
Install `release.json` and `images.tar.gz` there as root-owned mode-600 regular
files. Execute the staged `worker.sh start <stage> '<exact approval>' /opt/ekosim
<manifest fingerprint>` through the existing authenticated GCP/IAP connection
with stdin closed. Archive mode verifies the protected archive hash and needs no
registry login. The detached worker, per-app lock, input fingerprint, failed-run
no-retry behavior and outcome record are identical to the registry path.

The adapter verifies archive bytes before loading, exact image IDs plus all
source/component labels before Compose, and actual runtime image IDs/resources,
private networks/ports and data mounts afterward. Actual private/gateway network
internal flags, bridge drivers and exact endpoint full IDs are inspected; a
foreign endpoint or a reused noninternal private network fails acceptance. The environment file hash is
checked before preparation, immediately before Compose mutation and before the
final release record. Root coordinates host operations; preparation or artifact
publication alone is not live acceptance.
