# M6.8b: CI pipeline

## Architecture

The push and pull-request workflow has three independent Ubuntu jobs, each
with a timeout. Concurrency groups cancel obsolete runs for the same workflow,
event and ref; push and pull-request runs remain separate. The only workflow
permission is `contents: read`, checkout does not persist credentials, and
there is no AWS authentication, deployment or `pull_request_target`.

- **Python:** Python 3.12 and uv install the committed lockfile, with uv's
  dependency cache. Ruff, mypy and the full pytest suite run with Mock/local
  settings and EC2 metadata credential discovery disabled.
- **Docker:** builds the existing Dockerfile without publishing, starts a
  Mock/local container on loopback, checks non-root execution, bounded
  readiness, a completed Mock mission and its report. Failure diagnostics
  contain container status and exit metadata, not application logs. An
  `always()` cleanup removes the temporary container; a lost runner can
  still prevent cleanup.
- **Terraform:** installs Terraform 1.17.2, initializes with `-backend=false`
  and `-lockfile=readonly`, then checks formatting and validates. It does
  not read the developer's local state, use variables, or run a plan.

Actions are pinned to full commit SHAs: checkout v6.0.2, setup-uv v10.4.2
and setup-terraform v4.0.1. Their pinned manifests use Node 24. uv is pinned
to 0.9.18, Python to 3.12, Terraform to 1.17.2 and the AWS provider to the
committed 6.66.0 lockfile. Version pinning does not establish a reproducible
Docker image: the base images are tag-pinned but not digest-pinned. The
setup-terraform action's release download does not independently verify the
downloaded Terraform archive's checksum; review this supply-chain limitation
when hardening CI.

Dependencies, actions, Terraform providers and Docker base images require
network or cached copies at setup time. Application runtime tests use Mock
and do not require external inference or AWS. Pytest loopback subprocess tests
still need local socket access. uv's cache contains dependency downloads, not
state, private datasets or credentials; do not cache those.

## Local validation

On Windows, an isolated LF checkout at the base commit was used with the
candidate workflow and attributes, separate from the protected Terraform
state and the user's unrelated changes:

- `uv sync --locked --all-groups`, Ruff lint, exact Ruff format check, mypy
  and full pytest: passed. Pytest emitted two upstream deprecation warnings.
- Terraform backend-free locked initialization, recursive formatting check
  and validation: passed in the isolated checkout; no plan or AWS access.
- actionlint 1.7.12: passed for the workflow.
- Git diff check and a targeted scan of the changed files for common
  credential and sensitive infrastructure identifier patterns: passed.
  Pattern scans cannot rule out every possible secret.
- Docker build and equivalent local container smoke: passed after Docker
  Desktop was started. The test verified non-root execution, loopback health,
  a completed Mock mission and its report, then removed its test container.
  The local smoke used PowerShell rather than executing the workflow's Bash
  step, and no image was published.

The focused `.gitattributes` applies LF to Python, shell, YAML and Terraform
files on future checkouts. It does not silently rewrite an existing Windows
checkout. Existing tracked files were found to be LF in the Git index.

## GitHub validation and limitations

These are local results, not a remote CI run. After an explicitly authorized
push and PR, inspect the Actions run for all three jobs, including checkout,
dependency/provider downloads, Docker cleanup and absence of Node 20 warnings.
M6.8b stays open until all three jobs pass on GitHub. GitHub-hosted runner
network and action versions remain external dependencies; pin updates need
review. Bedrock live inference remains blocked and is not required by CI.
