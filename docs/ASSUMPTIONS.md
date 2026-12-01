# Assumptions

Decisions made without asking, per the brief ("make a sensible call, write it down, keep going").
Newer entries are appended as the build progresses.

## Environment / inputs

1. **`notes/` was not in the empty repo at first.** Candidates found on the machine:
   `~/Downloads/notes` (36 files, original mtimes, messy names such as `scratch.md`, `untitled.md`, a `.txt`)
   and `~/actiontrack/notes` (34 files produced by a generator script from an earlier attempt).
   A `notes (1).zip` later appeared in the repo root and matched `~/Downloads/notes` byte-for-byte in size/listing.
   **Decision:** the Downloads set is the canonical `notes/`. It is committed unmodified and treated as read-only.
   The zip is git-ignored (`*.zip`).
2. **Python 3.11+ was not installed** (system Python is 3.9). Installed Python 3.12 in user space via `uv`
   and used `.venv/`. `requires-python = ">=3.11"`.
3. **`gh` is not installed and no GitHub login exists on this machine**, although the brief says it is. See the
   final report for how the publish step was handled.
4. `mcp` (the Python SDK) must be installed from wheels on this machine (`--only-binary :all:`) because its
   `cryptography` dependency fails to build from source.
