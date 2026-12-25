# Tests in a sandbox

Node: `lab --image node:22-slim --project . --copy --setup "npm ci" --time 15m -- npm test`
Python: `lab --image python:3.13-slim --project . --copy --setup "pip install --no-cache-dir -r requirements.txt" -- python -m pytest -q`
Go: `lab --image golang:1.26 --project . --copy --memory 4g --setup "go mod download" --env GOPATH=/work/.go -- go test ./...`

- `--setup` runs with the network in a container of its own; the result becomes an image that is removed at the end. What it writes under `/tmp`, also the home folder, is not kept: install into the system or into `/work`.
- With `--copy`, .git, node_modules and .venv stay out. A test that needs git history: `--project` without `--copy`, or make a repository in `/work`.
- Reports: let the test write to `/out` and add `--out ./report`. Files that are there already are kept unless `--force`.
- Not trusted code: never `--net`, `--with-secrets` or `--gpus`. A container shares the kernel of Docker's Linux: it is a strong fence, not a wall for hostile experts.
- Too slow (124) or out of memory (137) is an answer about the limits, not about the code. Raise them once, then look for the cause.
- Several versions: put `repro python 3.10-3.14` in place of `lab --image ...`.
- The database of the test: see database.md.
