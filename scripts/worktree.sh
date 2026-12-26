#!/usr/bin/env sh
# Manage per-job git worktrees under <main checkout>/.worktrees/.
set -eu

usage() {
  cat <<'USAGE'
Usage: worktree.sh <command>

  create <job-id> [base]  Create .worktrees/<job-id> on branch factory/<job-id>
                          from base (default: HEAD) and print its path
  remove <job-id>         Remove the worktree; refuses if it has uncommitted or
                          untracked files. The branch is kept.
  list                    List git worktrees
  -h, --help              Show this help
USAGE
}

die() {
  echo "worktree.sh: $*" >&2
  exit 1
}

usage_error() {
  usage >&2
  exit 2
}

check_job_id() {
  case "$1" in
    "" | -* | .* | *[!A-Za-z0-9._-]*) die "invalid job id: '$1'" ;;
  esac
  git check-ref-format "refs/heads/factory/$1" || die "invalid job id: '$1'"
}

# The main checkout is always listed first, so worktrees never nest when this
# script is run from inside another worktree.
main_root() {
  list=$(git worktree list --porcelain) || exit 1
  printf '%s\n' "$list" | sed -n '1s/^worktree //p'
}

[ "$#" -ge 1 ] || usage_error
cmd=$1
shift

case "$cmd" in
  -h | --help | help)
    usage
    ;;
  create)
    [ "$#" -ge 1 ] && [ "$#" -le 2 ] || usage_error
    check_job_id "$1"
    root=$(main_root)
    base=${2:-HEAD}
    # Resolve here so that HEAD means the caller's HEAD.
    commit=$(git rev-parse --verify --quiet --end-of-options "$base^{commit}") ||
      die "unknown base: '$base'"
    path="$root/.worktrees/$1"
    git worktree add -b "factory/$1" "$path" "$commit" >&2
    printf '%s\n' "$path"
    ;;
  remove)
    [ "$#" -eq 1 ] || usage_error
    check_job_id "$1"
    root=$(main_root)
    # No --force: git refuses to discard modified, untracked or locked work.
    git worktree remove "$root/.worktrees/$1"
    ;;
  list)
    [ "$#" -eq 0 ] || usage_error
    git worktree list
    ;;
  *)
    usage_error
    ;;
esac
