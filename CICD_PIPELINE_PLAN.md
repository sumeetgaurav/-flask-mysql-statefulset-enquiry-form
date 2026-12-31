# CI/CD Pipeline Plan — GitHub Actions

Status: **planning only — nothing implemented yet**.
Scope: this document covers the pipeline described below. Writing real `pytest` tests is a separate follow-up step (tracked at the end of this doc) that must land *before* the workflow goes live, since the lint+test stage will otherwise fail on "no tests collected."

## 1. Trigger

- `push` to `main` → full pipeline, ending in Docker Hub push.
- `pull_request` targeting `main` → same pipeline minus the final `docker push` step (build + scan only), so PRs get full feedback without publishing images.

## 2. Pipeline stages (in order)

```
Developer: git push to main
     │
     ▼
1. Secret Scanning (Gitleaks)
     │
     ▼
2. Trivy Filesystem Scan (repo + deps CVEs)
     │
     ▼
3. Lint + Test — Ruff + pytest (Python 3.12 / 3.13 / 3.14 matrix)
     │
     ▼
4. SonarCloud Scan (SAST / code quality)
     │
     ▼
5. Docker Build
     │
     ▼
6. Trivy Image Scan (CRITICAL/HIGH fixable CVEs fail the build)
     │
     ▼
7. Docker Push to Docker Hub
```

Each stage is a separate GitHub Actions job, chained with `needs:` so a failure anywhere stops the pipeline before the next stage runs (fail fast — no wasted SonarCloud minutes if a secret leaked, no image push if the scan fails).

Stage 5–7 (build, scan, push) live inside **one job** as sequential steps rather than three jobs. Reason: keeping the built image in the same job's local Docker daemon avoids exporting it to a tarball and re-importing it across job boundaries just to scan and push it — simpler and faster. `docker push` is the last step and only runs if the Trivy image-scan step before it succeeded.

## 3. Job-by-job detail

### Job 1 — `secret-scan`
- Action: `gitleaks/gitleaks-action@v2`
- Runs on full checkout (`fetch-depth: 0` so history is scanned too, not just the latest commit).
- Fails the job on any detected secret. No license needed for the OSS scanner.

### Job 2 — `trivy-fs`
- Action: `aquasecurity/trivy-action@master`, `scan-type: fs`, `scan-ref: .`
- Scans the repo filesystem and `requirements.txt` for known CVEs in dependencies.
- `severity: CRITICAL,HIGH`, `exit-code: 1` to fail the build; `ignore-unfixed: true` so CVEs with no available patch don't block indefinitely.

### Job 3 — `lint-test`
- Matrix: `python-version: [3.12, 3.13, 3.14]`, `fail-fast: false` (so all three legs report even if one fails, instead of killing the rest the moment one fails — more useful signal, same gate).
- Steps: `actions/setup-python` → `pip install -r requirements-dev.txt` → `ruff check .` → `pytest`.
- Pip caching via `actions/setup-python`'s built-in `cache: pip` to speed up repeat runs.
- `requirements-dev.txt` (new) pulls in `requirements.txt` plus `ruff`, `pytest`, `pytest-cov`.
- `pyproject.toml` (new) configures pytest to run with coverage and fail the build if branch coverage drops below 80% (`--cov-fail-under=80`), plus `filterwarnings = ["error"]` so silent deprecation warnings surface as failures.
- Tests live in `tests/test_validators.py` (input validation: name/email/phone/city/question) and `tests/test_routes.py` (Flask routes: form GET/POST, `/validate`, `/cities`), with `conftest.py` providing a `client` fixture and a `no_side_effects` fixture that stubs out the real DB/SMTP calls so tests never touch a live MySQL instance or send real email. Currently 33 tests, 85% coverage, verified passing on Python 3.14 locally.

### Job 4 — `sonarcloud`
- Action: `SonarSource/sonarcloud-github-action@v2` (or `sonarsource/sonarqube-scan-action` v5+, which replaced the dedicated SonarCloud action — confirm current recommended action at setup time).
- Needs `SONAR_TOKEN` repo secret + a `sonar-project.properties` file at repo root (project key, organization, source paths).
- Requires a SonarCloud account/org — not yet set up for this repo. See §5.

### Job 5 — `docker-build-scan-push`
- `docker/setup-buildx-action` → `docker/build-push-action` with `push: false, load: true` (build locally, don't push yet).
- `aquasecurity/trivy-action`, `scan-type: image`, `image-ref: <repo>:<tag>`, same severity/ignore-unfixed/exit-code settings as the fs scan.
- Final step: `docker/login-action` + `docker push` (or re-run `build-push-action` with `push: true` using the already-built cache) — only reached if the scan step didn't fail the job.
- Tags: `:latest` and `:sha-<short-sha>` on every push to `main`, so later canary work can reference an exact image instead of a floating tag.

## 4. Secrets to configure in GitHub (Settings → Secrets and variables → Actions)

| Secret | Used by | Source |
|---|---|---|
| `DOCKERHUB_USERNAME` | Job 5 login | Your Docker Hub account username |
| `DOCKERHUB_TOKEN` | Job 5 login | Docker Hub → Account Settings → Security → New Access Token (not your password) |
| `SONAR_TOKEN` | Job 4 | Generated after SonarCloud project setup, see §5 |

No secret needed for Gitleaks OSS or Trivy (both free/open-source actions).

## 5. SonarCloud setup (not done yet — needs to happen before Job 4 can run)

1. Go to https://sonarcloud.io → sign in with GitHub.
2. Create a new Organization (free tier, "Individual" plan) if one doesn't exist for this account.
3. "Analyze a new project" → pick this repo (`EnquiryForm-db-frontend`) from GitHub — this requires granting SonarCloud's GitHub App access to the repo.
4. Choose analysis method: **GitHub Actions** (not automatic analysis) — SonarCloud will show the exact `organization` and `projectKey` values to use.
5. Create `sonar-project.properties` at repo root:
   ```
   sonar.projectKey=<from step 4>
   sonar.organization=<from step 4>
   sonar.sources=.
   sonar.python.version=3.12,3.13,3.14
   ```
6. Generate a token: My Account → Security → Generate Token → save as `SONAR_TOKEN` GitHub secret.
7. Set the project's Quality Gate (default "Sonar way" is fine to start) — this is what Job 4 fails against.

## 6. Docker Hub target

Repo: `sumeetgaurav/statefulset-enquiry-form`

Tagging strategy (two tracks, same repo):
- `:latest` + `:v1-canary` — the current/stable version (today's v1 UI). Every push to `main` updates both.
- `:v2-canary` — the canary track (v2, new UI / same backend logic). Built and pushed on every push to the `canary` branch.
- `:sha-<short-sha>` — pushed alongside the above on every build (`main` or `canary`), so a specific commit's image can always be pinned/rolled back to regardless of which floating tag it's wearing.

Implemented: `.github/workflows/ci-cd.yml` triggers on push to `main` **and** `canary`; `.github/workflows/docker.yml` picks its tag set from `github.ref_name` — `main` pushes `latest` + `v1-canary` + `sha-<sha>`, `canary` pushes `v2-canary` + `sha-<sha>`. The Kubernetes Deployments in §8 reference `v1-canary`/`v2-canary` directly.

## 7. Follow-up required before this goes live

- [x] **Write real pytest tests for `app.py`** — 33 tests added (`tests/test_validators.py`, `tests/test_routes.py`), 85% branch coverage, enforced via `--cov-fail-under=80` in `pyproject.toml`. Verified passing locally on Python 3.14.
- [x] Confirm Docker Hub namespace/repo name — see §6.
- [x] `sonar-project.properties` created at repo root (projectKey `sumeetgaurav_-flask-mysql-statefulset-enquiry-form`, org `sumeetgaurav`).
- [ ] Add `SONAR_TOKEN`, `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` as GitHub Actions repo secrets (Settings → Secrets and variables → Actions) — not done by Claude since it has no GitHub write access; values were shared in chat and should be added manually, then consider rotating them since they passed through this conversation.
- [ ] Decide branch protection rule on `main` (recommended: require this workflow to pass before merge, once it's stable).

## 8. Canary deployment — implemented (replica-ratio, no ingress)

Goal: run two versions of the app — v1 (current UI) and v2 (new UI, same backend logic) — with canary traffic shifting between them.

Chosen approach: **replica-ratio canary**, no nginx/ingress controller, no Argo Rollouts — matches the pattern from `k8s-learning-challenge/Day-6` (two version-labeled Deployments sharing one Service whose selector carries only the shared label, so it load-balances across both; traffic split is approximated by replica count ratio, shifted live via `kubectl scale`).

- `v1-canary-deployment.yml` — `app-v1`, labels `app: flask, version: v1`, image `sumeetgaurav/statefulset-enquiry-form:v1-canary`, 4 replicas (≈80%).
- `v2-canary-deployment.yml` — `app-v2`, labels `app: flask, version: v2`, image `sumeetgaurav/statefulset-enquiry-form:v2-canary`, 1 replica (≈20%).
- `service.yml` — unchanged; its selector was already just `app: flask` (no `version` key), which is exactly what's required for it to balance across both Deployments.
- Shift traffic with `kubectl scale deploy/app-v1 --replicas=<n>` / `deploy/app-v2 --replicas=<n>` — the Service selector never changes.
- The old single `deployment.yml` was removed in favor of the two files above, so there's no third Deployment also matching `app: flask`.

Not pursued (documented for future reference, if a more precise/automated split is ever needed):
- **Ingress-based weighted canary** — `canary-weight` annotation on an NGINX ingress controller, for precise percentage splitting. Deliberately skipped — no ingress controller in this cluster and none wanted.
- **Argo Rollouts** — purpose-built progressive-delivery controller with automated steps and metric-based promotion/rollback. More capable but adds a new controller; not needed for this project's scale.
