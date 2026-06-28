#!/bin/bash
# install.sh - Help script to initialize/update AGENTS.md, CLAUDE.md and skills for different harnesses

set -e

# Resolve the directory where this script is located
SRC_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"

# Check if target path argument is provided
if [ -z "$1" ]; then
    echo "Error: Target path argument is missing."
    echo "Usage: $0 <target_root_path>"
    exit 1
fi

TARGET_DIR_INPUT="$1"

# Create the target directory if it does not exist
mkdir -p "$TARGET_DIR_INPUT"

# Resolve target path to an absolute path
TARGET_DIR="$(cd "$TARGET_DIR_INPUT" && pwd)"

# Safety check: ensure target directory is not the same as the source directory
if [ "$SRC_DIR" = "$TARGET_DIR" ]; then
    echo "Error: Target directory cannot be the same as the source directory ($SRC_DIR)."
    exit 1
fi

echo "Initializing/updating AGENTS.md, CLAUDE.md, and skills..."
echo "Source directory: $SRC_DIR"
echo "Target directory: $TARGET_DIR"

# 1. Copy (and overwrite) AGENTS.md/CLAUDE.md
echo "Updating AGENTS.md..."
cp "$SRC_DIR/AGENTS.md" "$TARGET_DIR/AGENTS.md"

echo "Updating CLAUDE.md..."
cp "$SRC_DIR/AGENTS.md" "$TARGET_DIR/CLAUDE.md"

# 2. Create skills directories if they do not exist
mkdir -p "$TARGET_DIR/.agents/skills"
mkdir -p "$TARGET_DIR/.claude/skills"

# 3. Copy (and overwrite) each skill directory
for harness in ".agents/skills" ".claude/skills"; do
    if [ -d "$SRC_DIR/skills" ]; then
        for skill_path in "$SRC_DIR/skills"/*; do
            if [ -d "$skill_path" ]; then
                skill_name=$(basename "$skill_path")
                dest_path="$TARGET_DIR/$harness/$skill_name"
                echo "Updating skill '$skill_name' in $harness..."
                rm -rf "$dest_path"
                cp -R "$skill_path" "$dest_path"
            fi
        done
    fi
done

# 4. Replace references in AGENTS.md, CLAUDE.md and the copied skills
# We use Python to do the replacements to be cross-platform (macOS/Linux) and robust.
echo "Updating path references..."

python3 -c '
import os, sys

target_dir = sys.argv[1]

# 1. Replace in AGENTS.md (skills/ -> .agents/skills/)
agents_md = os.path.join(target_dir, "AGENTS.md")
if os.path.exists(agents_md):
    with open(agents_md, "r", encoding="utf-8") as f:
        content = f.read()
    new_content = content.replace("skills/", ".agents/skills/")
    with open(agents_md, "w", encoding="utf-8") as f:
        f.write(new_content)
    print("Updated AGENTS.md path references.")

# 2. Replace in CLAUDE.md (skills/ -> .claude/skills/)
claude_md = os.path.join(target_dir, "CLAUDE.md")
if os.path.exists(claude_md):
    with open(claude_md, "r", encoding="utf-8") as f:
        content = f.read()
    new_content = content.replace("skills/", ".claude/skills/")
    with open(claude_md, "w", encoding="utf-8") as f:
        f.write(new_content)
    print("Updated CLAUDE.md path references.")

# 3. Replace in the respective skills folders
harnesses = [
    (".agents/skills", ".agents/skills/"),
    (".claude/skills", ".claude/skills/")
]

for harness_dir, replace_prefix in harnesses:
    full_harness_path = os.path.join(target_dir, harness_dir)
    if os.path.exists(full_harness_path):
        for root, dirs, files in os.walk(full_harness_path):
            for file in files:
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        content = f.read()
                    if "skills/" in content:
                        new_content = content.replace("skills/", replace_prefix)
                        with open(filepath, "w", encoding="utf-8") as f:
                            f.write(new_content)
                except Exception:
                    pass
print("All path references successfully updated!")
' "$TARGET_DIR"

echo "Initialization/update complete!"
