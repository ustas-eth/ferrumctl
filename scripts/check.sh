#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
PYTHON=${PYTHON:-python3}
UV=${UV:-uv}

cd "$ROOT"

run() {
  printf '\n==> %s\n' "$*"
  "$@"
}

run_rollout_tests() {
  run env PYTHONPATH="$1" "$UV" run --no-project --python "$PYTHON" \
    --with "backports.zstd>=1,<2; python_version < '3.14'" \
    --with 'websockets>=15,<16' python -m unittest discover -s tests -v
}

run "$PYTHON" scripts/sync-skill-references.py --check
run "$UV" run scripts/check_skills.py
run "$PYTHON" scripts/check_release_versions.py
printf '\n==> %s\n' "$PYTHON -m json.tool scripts/skill-references.json"
"$PYTHON" -m json.tool scripts/skill-references.json >/dev/null
run bash -n scripts/check.sh
run bash -n scripts/codex-smoke.sh
run sh -n .githooks/commit-msg
run "$PYTHON" -m unittest discover -s tests -v
run "$PYTHON" scripts/update-local.py --help
run test -x scripts/check.sh
run test -x scripts/codex-smoke.sh
run test -x .githooks/commit-msg
run cmp LICENSE packages/codex-goalctl/LICENSE
run cmp LICENSE packages/codex-limitctl/LICENSE
run cmp LICENSE packages/codex-memoryctl/LICENSE
run cmp LICENSE packages/streamctl/LICENSE
run cmp LICENSE packages/codex-wakectl/LICENSE
run cmp LICENSE packages/codex-threadctl/LICENSE
run git diff --check

(
  cd packages/codex-goalctl
  run env PYTHONPATH=src "$PYTHON" -m unittest discover -s tests -v
)

(
  cd packages/codex-limitctl
  run_rollout_tests src
)

(
  cd packages/codex-memoryctl
  run_rollout_tests src:../codex-threadctl/src
)

(
  cd packages/streamctl
  run env PYTHONPATH=src "$PYTHON" -m unittest discover -s tests -v
)

(
  cd packages/codex-threadctl
  run_rollout_tests src
)

(
  cd packages/codex-wakectl
  run env PYTHONPATH=src:../codex-threadctl/src "$PYTHON" -m unittest discover -s tests -v
)

(
  package_root=$(mktemp -d "${TMPDIR:-/tmp}/ferrumctl-package-check.XXXXXX")
  trap 'rm -rf -- "$package_root"' EXIT
  tool_dir="$package_root/tools"
  bin_dir="$package_root/bin"
  export UV_TOOL_DIR="$tool_dir"
  export UV_TOOL_BIN_DIR="$bin_dir"
  export UV_CACHE_DIR="$package_root/cache"
  export UV_LINK_MODE=copy
  export PATH="$bin_dir:$PATH"

  for project in packages/*/pyproject.toml; do
    package_dir=${project%/*}
    name=${package_dir##*/}
    run "$UV" tool install "./$package_dir"
    version=$("$tool_dir/$name/bin/python" -c \
      'import sys; from importlib.metadata import version; print(version(sys.argv[1]))' "$name")
    reported=$("$bin_dir/$name" --version)
    if [[ "$reported" != "$name $version" ]]; then
      printf 'Installed %s %s but --version reported %s\n' "$name" "$version" "$reported" >&2
      exit 1
    fi
    printf '%s\n' "$reported"
  done
  run "$UV" pip check --python "$tool_dir/codex-memoryctl/bin/python"
  run "$UV" pip check --python "$tool_dir/codex-wakectl/bin/python"
)

printf '\nchecks passed\n'
