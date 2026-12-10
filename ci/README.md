# CI workflow (pending activation)

`ci/check.yml` is the lightweight GitHub Actions workflow (runs `python3 tests/check_repo.py` on PRs and pushes to main).
It lives here because the tokens used to seed the repo lack the `workflow` scope. To activate it, a maintainer with
that scope moves it: `git mv ci/check.yml .github/workflows/check.yml` in a PR.
Until then, run the check locally: `pip install pyyaml && python3 tests/check_repo.py`.
