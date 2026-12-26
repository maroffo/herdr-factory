#!/usr/bin/env sh
set -eu

CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
HC_TEMPLATES_DIR="$CONFIG_HOME/herdr-core/templates"
SKILLS_DIR="$HOME/.agents/skills"

check_bin() {
  name="$1"
  label="$2"
  required="$3"
  if command -v "$name" >/dev/null 2>&1; then
    path=$(command -v "$name")
    ver=$("$name" --version 2>/dev/null | head -n 1 || true)
    printf "[OK]   %-14s %s (%s)\n" "$label" "$path" "${ver:-installed}"
  else
    if [ "$required" = "yes" ]; then
      printf "[MISS] %-14s not found on PATH (required)\n" "$label"
    else
      printf "[OPT]  %-14s not found on PATH (optional)\n" "$label"
    fi
  fi
}

echo "=== Binaries ==="
check_bin pi "pi" yes
check_bin hc "herdr-core" yes
check_bin git "git" yes
check_bin gh "gh" no
check_bin hkai "hikma-bridles" no
check_bin openshell "openshell" no

if [ -d "$HOME/Applications/Herdr.app" ] || [ -d "/Applications/Herdr.app" ]; then
  printf "[OK]   %-14s installed\n" "herdr-app"
else
  printf "[OPT]  %-14s not installed (optional desktop UI)\n" "herdr-app"
fi

echo ""
echo "=== herdr-core templates ($HC_TEMPLATES_DIR) ==="
for name in factory-orchestrator.md factory-planner.md factory-advisor.md factory-writer.md factory-subworker.md factory-reviewer.md factory-judge.md factory-merger.md factory-scout.md; do
  if [ -e "$HC_TEMPLATES_DIR/$name" ]; then
    printf "[OK]   %s\n" "$name"
  else
    printf "[MISS] %s (run ./scripts/install.sh)\n" "$name"
  fi
done

echo ""
echo "=== Skills ($SKILLS_DIR) ==="
for name in factory-orchestrate skill-deliver; do
  if [ -e "$SKILLS_DIR/$name/SKILL.md" ]; then
    printf "[OK]   %s\n" "$name"
  else
    if [ "$name" = "skill-deliver" ]; then
      printf "[OPT]  %s (from hikma-bridles)\n" "$name"
    else
      printf "[MISS] %s (run ./scripts/install.sh)\n" "$name"
    fi
  fi
done
