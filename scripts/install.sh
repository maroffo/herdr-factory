#!/usr/bin/env sh
set -eu

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
HC_TEMPLATES_DIR="$CONFIG_HOME/herdr-core/templates"
SKILLS_DIR="$HOME/.agents/skills"

mkdir -p "$HC_TEMPLATES_DIR" "$SKILLS_DIR"

echo "Linking herdr-core templates into $HC_TEMPLATES_DIR"
for tpl in "$REPO_ROOT"/herdr-core/templates/*.md; do
  name=$(basename "$tpl")
  ln -sfn "$tpl" "$HC_TEMPLATES_DIR/$name"
  echo "  + $name -> $tpl"
done

echo "Linking Pi / cross-agent skills into $SKILLS_DIR"
for skill_dir in "$REPO_ROOT"/pi/skills/*; do
  [ -d "$skill_dir" ] || continue
  name=$(basename "$skill_dir")
  ln -sfn "$skill_dir" "$SKILLS_DIR/$name"
  echo "  + $name -> $skill_dir"
done

mkdir -p "$HOME/.local/bin" "$HOME/.pi/agent/extensions"
link_factory() {
  if [ -e "$2" ] || [ -L "$2" ]; then
    [ "$(readlink "$2" || true)" = "$1" ] || echo "Already exists, skipping: $2" >&2
  else
    ln -s "$1" "$2"
  fi
}
link_factory "$REPO_ROOT/scripts/factory" "$HOME/.local/bin/factory"
link_factory "$REPO_ROOT/pi/extensions/factory.ts" "$HOME/.pi/agent/extensions/factory.ts"
for prompt in factory factory-status; do
  old="$HOME/.pi/agent/prompts/$prompt.md"
  if [ "$(readlink "$old" || true)" = "$REPO_ROOT/pi/prompts/$prompt.md" ]; then
    rm "$old"
  fi
done
echo "Run /reload in Pi for /factory and /factory-status."
echo "Done. Run ./scripts/doctor.sh to verify your environment."
