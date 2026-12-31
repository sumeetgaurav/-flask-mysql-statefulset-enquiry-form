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
- `:latest` — the current/stable version (today's v1 UI). Every push to `main` updates this.
- `:live` — the canary track (v2, new UI / same backend logic). Built and pushed from whatever branch/workflow you designate for the canary track once phase 2 starts.
- `:sha-<short-sha>` — pushed alongside either of the above on every build, so a specific commit's image can always be pinned/rolled back to regardless of which floating tag it's wearing.

Today (phase 1), only `:latest` (+ `:sha-<short-sha>`) is pushed — `:live` is reserved for when the canary Deployment (§8) is introduced, at which point the Kubernetes `app-v2`/canary Deployment manifest would reference `sumeetgaurav/statefulset-enquiry-form:live`.

## 7. Follow-up required before this goes live

- [x] **Write real pytest tests for `app.py`** — 33 tests added (`tests/test_validators.py`, `tests/test_routes.py`), 85% branch coverage, enforced via `--cov-fail-under=80` in `pyproject.toml`. Verified passing locally on Python 3.14.
- [x] Confirm Docker Hub namespace/repo name — see §6.
- [x] `sonar-project.properties` created at repo root (projectKey `sumeetgaurav_-flask-mysql-statefulset-enquiry-form`, org `sumeetgaurav`).
- [ ] Add `SONAR_TOKEN`, `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` as GitHub Actions repo secrets (Settings → Secrets and variables → Actions) — not done by Claude since it has no GitHub write access; values were shared in chat and should be added manually, then consider rotating them since they passed through this conversation.
- [ ] Decide branch protection rule on `main` (recommended: require this workflow to pass before merge, once it's stable).

## 8. Phase 2 (future, not building now) — Canary deployment

Goal: run two versions of the app — v1 (current UI) and v2 (new UI, same backend logic) — with canary traffic shifting between them.

Current infra is plain Kubernetes manifests (`deployment.yml`, `service.yml`, no Istio/Argo Rollouts). Options when that phase starts:

- **Simplest — replica-ratio canary**: two `Deployment`s (`app-v1`, `app-v2`) sharing one `Service`/label selector; traffic split is approximated by replica count ratio (e.g. 9 v1 pods : 1 v2 pod ≈ 90/10 split). No new tooling required, but it's coarse-grained and not request-aware.
- **Ingress-based weighted canary**: if/when an ingress controller (e.g. NGINX ingress) is introduced, its `canary-weight` annotation gives precise percentage-based traffic splitting between two Ingress objects pointing at v1/v2 services.
- **Argo Rollouts**: purpose-built progressive-delivery controller, gives automated canary steps, metric-based promotion/rollback, and traffic shaping — the most capable option but adds a new controller to the cluster.

Pipeline implication for whichever option: the CI/CD pipeline from this document would need to be parameterized to build/tag/push to a specific track (v1 or v2) rather than assuming a single deployment target — to be designed when this phase starts.
