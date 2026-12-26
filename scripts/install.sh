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

echo ""
echo "Done. Run ./scripts/doctor.sh to verify your environment."
