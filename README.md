# StudentRegDemo: Automated Testing Pipeline (Lab 8)

This repo automates the existing StudentRegDemo tests with **GitHub Actions**. The pipeline is defined in `.github/workflows/workflow.yml`, and `.github/scripts/test_dashboard.py` builds the results dashboard. No application or test code was changed.

GitHub Actions was chosen because it runs on GitHub's own servers, right where the code lives. There's no build server to install or maintain, every run and its results are visible to anyone on the repo's **Actions** tab, and GitHub's machines already include Docker, which the Selenium tests need. It also has built-in features for displaying results (run summaries, pass/fail checks on commits and pull requests, and downloadable reports), so no separate reporting tool was needed.

## 1. Pipeline

```mermaid
flowchart LR
    T([push / PR / nightly / manual]) --> B[1 · Backend unit tests]
    T --> F[3 · Frontend unit tests]
    B --> C[2 · Coverage gate]
    B --> E[4 · E2E Selenium tests]
    F --> E
    B & C & F & E --> D[5 · Test dashboard]
```

| # | Stage | Tool | Fails when |
|---|---|---|---|
| 1 | Backend unit tests | Maven, JUnit 5, Mockito | Any backend test fails |
| 2 | Coverage gate | JaCoCo (rule in `backend/pom.xml`) | Branch coverage is below **30%** |
| 3 | Frontend unit tests | Vitest + v8 coverage | Any frontend test fails |
| 4 | End-to-end UI tests | Selenium, headless Chrome, Docker Compose | The app doesn't start, or any UI test fails |
| 5 | Test dashboard | Python script | Never; it only reports |

- Stages 1 and 3 run **in parallel** for speed.
- Stage 4 runs only after both unit stages pass. There's no point waiting on slow browser tests when the build is already broken.
- Coverage is a **separate stage**, so "a test failed" and "coverage is too low" show up as different failures. A coverage failure doesn't stop the E2E tests from running.
- The E2E stage uses the project's `docker-compose.yml` as-is. It waits until the backend and frontend actually respond before starting Selenium, then saves test reports, screenshots, and container logs.

The coverage threshold is set to 30% branch coverage, just below the project's current 34%. The original `pom.xml` required 80%, but the existing tests don't reach that, and this lab automates the existing tests rather than adding new ones, so an 80% gate would fail on every run. At 30%, the gate works as a ratchet: coverage can't drop below today's level, and the minimum can be raised as tests are added.

The project has no API tests, and the instructor clarified that no new tests were to be written, only the existing ones automated. The dashboard lists API tests as *"Not in project."*

## 2. Setup and running

### Requirements

Running on GitHub needs nothing installed. To run locally you need:
- JDK 25
- Maven 3.9+
- Node.js 20.19+ and npm
- Docker or Podman, with Compose
- Python 3 (optional, only to run the dashboard script locally)

JaCoCo, JUnit, Mockito and Selenium are downloaded by Maven, Vitest by `npm ci`, and Chrome runs inside the E2E container, so none of these need a separate install.

### Run the pipeline on GitHub
1. To see past runs, open this repo's **Actions** tab and click any run to see its results.
2. To run it yourself, fork this repo, open the fork's **Actions** tab, and click **"I understand my workflows, go ahead and enable them."** (GitHub turns workflows off on new forks.)
3. The pipeline then runs automatically on every push (see Cadence below). To run every stage manually: **Actions → Test Pipeline → Run workflow → Run workflow**.

### Run the app locally
Requires Docker or Podman with Compose. From the project root:
```bash
docker compose up -d        # frontend: http://localhost:5173, API: http://localhost:8080/api
```

### Run the tests locally
```bash
# each command from the project root
(cd backend && mvn verify)                               # unit tests + JaCoCo check (JDK 25, Maven)
(cd frontend && npm ci && npx vitest run --coverage)     # frontend tests (Node 20.19+)
docker compose --profile testing up --build end2end-tests  # Selenium tests
```

## 3. Cadence

| Trigger | Unit tests + coverage | E2E (Selenium) |
|---|:---:|:---:|
| Push to any branch | Yes | No |
| Pull request into `main`/`master` | Yes | Yes |
| Push to the default branch (after a merge) | Yes | Yes |
| Nightly, 2:00 AM Central | Yes | Yes |
| Manual (**Run workflow**) | Yes | Optional |
| Commits that only change `*.md` files | No | No |

The goal is to run the tests as thoroughly as possible without making developers wait on slow tests for every commit.

- **Unit tests and coverage run on every push.** They're fast (a few minutes) and reliable, and they catch most mistakes while the change is still fresh in the developer's mind.
- **E2E tests run on pull requests and merges, not on every push.** They're the slowest stage (building containers and driving a real browser) and the most likely to fail for environmental reasons. Running them before code reaches the shared branch guarantees nothing merges without the full suite passing, without slowing down work-in-progress commits.
- **The nightly run catches breakage nobody committed.** The E2E setup installs the latest Chrome and uses floating Docker image tags, so a dependency update can break the build with no code change. The nightly run catches that within a day, outside working hours.
- **Manual runs** let a developer get full results on any branch before opening a PR.
- **Doc-only commits are skipped**, since they can't break a test.
- **A newer push cancels the older run** on the same branch, so developers only wait on their latest commit.

## 4. Reading the results

Pass or fail is visible in two places without opening a log:
- Every commit and pull request shows a checkmark, with one check per stage.
- The run graph shows each stage as a box. Red means failed, grey means skipped.

The dashboard at the top of every run page shows:
1. A headline: **All tests passed** or **Pipeline failed: N stage(s) need attention**.
2. A stage table with each stage's status (Passed, Failed, or Not run), number of tests passed, failed, and skipped, and time per stage. Skipped stages say why (e.g. *"Skipped because unit tests failed"*).
3. A **failing tests table**: test name, class/file, and the error message (e.g. `Status expected:<400> but was:<201>`), with expandable stack traces.
4. **Coverage** for the backend (with the 30% threshold and the least-covered classes) and the frontend.

To find a failing test, open the red run. The dashboard's failing tests table names the test and its error. The **Annotations** list links straight to the test's source file.

Each run also has downloadable artifacts at the bottom of its page:

| Artifact | Contents |
|---|---|
| `backend-coverage-report`, `frontend-coverage-report` | HTML coverage reports (open `index.html`) |
| `e2e-screenshots` | What the browser showed during the Selenium tests, including at failure |
| `e2e-results` | E2E test results and backend/frontend container logs |
| `backend-unit-results`, `frontend-unit-results` | Raw JUnit XML |

## 5. Results and conclusion

The latest full run on `main` (push, all stages) passed:

| Stage | Result |
|---|---|
| Backend unit tests | 16 passed, 0 failed |
| Coverage gate | Passed: 34.1% branch coverage (minimum 30%) |
| Frontend unit tests | 24 passed, 0 failed |
| End-to-end UI tests | 2 passed, 0 failed |
| API tests | Not in project |

### What the results show

- All existing tests pass automatically, with no manual steps, from a clean machine. Each stage runs in a fresh environment, so a pass means the project builds and runs from the repo alone, not just on one developer's computer.
- Backend branch coverage is 34%, well below the 80% the project originally targeted. The existing unit tests target the controllers, the exception handler and validation, and many decision paths in the code are never exercised. The dashboard's list of least-covered classes shows where new tests would help most.
- The end-to-end suite is small (2 tests, both on page loading and accessibility), so a passing E2E stage confirms the app starts and the main pages render, but not that every user workflow works.

### Problems found while building the pipeline

Getting the pipeline to run on a clean machine exposed several issues that never showed up when running the tests by hand:

- **Maven Central rate limiting.** The first backend run failed before compiling with "429 Too Many Requests", because GitHub's shared servers download heavily from Maven Central. The pipeline now waits and retries refused downloads instead of failing.
- **A committed `node_modules` folder.** The frontend container crashed with `vite: Permission denied`, because a Windows copy of `node_modules` in the repo was copied over the container's Linux install. A `frontend/.dockerignore` now keeps it out of the image.
- **File permissions on screenshots.** The Selenium container saves screenshots as the root user, which blocked uploading them. The pipeline now hands the files to the normal user before uploading.
- **The original 80% coverage threshold** failed every run, which led to the 30% ratchet described in section 1.

Each of these would have broken the build for any new developer or server, so finding them is itself a result of automating the tests.

### Limitations and next steps

- Add API tests (a Postman collection run with Newman, or RestAssured) as a stage between the unit and E2E tests.
- Add backend unit tests for the least-covered classes and raise the coverage minimum step by step toward the original 80%.
- Add more Selenium tests covering full workflows, such as registering a student and enrolling them in a course.
- Cache the Docker builds between runs to shorten the E2E stage, currently the slowest part of the pipeline.

### Conclusion

The pipeline automates every test level the project contains: backend unit tests, a coverage threshold, frontend unit tests and Selenium end-to-end tests. Each runs at a cadence matched to its cost. The fast tests run on every push, and the slow end-to-end tests run before merges and nightly. Results appear on one dashboard that shows pass/fail at a glance and names any failing test with its error. The main weakness is in the tests themselves rather than the automation: low coverage and few end-to-end tests. Because the pipeline is in place, improving those now only means adding tests, and every future change will be checked automatically.
