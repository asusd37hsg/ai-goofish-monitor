---
name: verify
description: Run backend tests and frontend type checking to verify the project builds and passes all checks.
---

Run the following verification steps in order. Stop at the first failure and report the error.

## Backend Tests

```bash
cd $PROJECT_ROOT
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -v --tb=short
```

## Frontend Type Check

```bash
cd $PROJECT_ROOT/web-ui
npx vue-tsc -b --noEmit
```

## Ruff Lint Check

```bash
cd $PROJECT_ROOT
ruff check .
```

Report a summary of results: how many tests passed, any type errors, any lint issues.
