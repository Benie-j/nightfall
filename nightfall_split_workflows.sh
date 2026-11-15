#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

BRANCH="feat/unity-migration"
cd "$HOME/nightfall"

echo "=== NIGHTFALL : séparation Godot / Unity ==="

# Vérifier la branche
if [ "$(git branch --show-current)" != "$BRANCH" ]; then
  echo "ERREUR : bascule d'abord sur $BRANCH"
  exit 1
fi

# Ne pas écraser de modifications suivies
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "ERREUR : des modifications Git sont en attente."
  git status --short
  exit 1
fi

# Récupérer les derniers changements du dépôt
git fetch origin "$BRANCH"
git merge --ff-only "origin/$BRANCH"

# Sauvegarder les workflows
BACKUP="workflow-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP"
cp .github/workflows/build.yml "$BACKUP/"
cp .github/workflows/unity-ci.yml "$BACKUP/"

echo "Sauvegardes créées dans $BACKUP"

# Godot : ne se déclenche que sur les sources Godot
cat > .github/workflows/build.yml <<'YAML'
name: Godot - APK

on:
  push:
    paths:
      - '*.gd'
      - '*.tscn'
      - '*.tres'
      - '*.godot'
      - 'project.godot'
      - 'export_presets.cfg'
      - '**/*.gd'
      - '**/*.tscn'
      - '**/*.tres'
      - '**/*.godot'
      - 'data/**'
      - 'assets/**'
      - 'models/**'
      - 'tex/**'
      - 'audio/**'
      - 'android-host/**'
      - 'tools/build_yopougon_map.py'
  workflow_dispatch:

jobs:
  build:
    runs-on: ubuntu-latest
    container: barichello/godot-ci:4.3
    steps:
      - uses: actions/checkout@v4

      - name: Setup Godot Android
        run: |
          mkdir -p ~/.local/share/godot/export_templates ~/.config/godot build
          mv /root/.local/share/godot/export_templates/4.3.stable ~/.local/share/godot/export_templates/ || true
          keytool -genkeypair -v -keystore ~/debug.keystore -storepass android -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
          cat > ~/.config/godot/editor_settings-4.tres <<EOF
          [gd_resource type="EditorSettings" format=3]
          [resource]
          export/android/android_sdk_path = "/usr/lib/android-sdk"
          export/android/java_sdk_path = "/usr/lib/jvm/java-17-openjdk-amd64"
          export/android/debug_keystore = "/root/debug.keystore"
          export/android/debug_keystore_user = "androiddebugkey"
          export/android/debug_keystore_pass = "android"
          EOF

      - name: Export Godot Android
        run: |
          godot --headless --import || true
          godot --headless --export-debug "Android" build/nightfall.apk

      - name: Upload Godot APK
        uses: actions/upload-artifact@v4
        with:
          name: nightfall-godot-apk
          path: build/nightfall.apk
          if-no-files-found: error
YAML

# Unity : contrôles statiques sur push, tests Unity sur lancement manuel
python3 - <<'PY'
from pathlib import Path

p = Path(".github/workflows/unity-ci.yml")
s = p.read_text(encoding="utf-8")

old = """on:
  workflow_dispatch:
"""
new = """on:
  push:
    paths:
      - 'UnityProject/**'
      - 'tools/check_csharp_static.py'
      - 'tools/verify_unity_project.py'
      - 'tools/osm_to_unity.py'
      - 'tools/tests/test_osm_to_unity.py'
      - '.github/workflows/unity-ci.yml'
      - '.github/workflows/unity-android.yml'
  workflow_dispatch:
"""

if old not in s:
    raise SystemExit("Bloc de déclenchement Unity inattendu : arrêt sans écriture.")

s = s.replace(old, new, 1)

old_job = """  unity-tests:
    name: Tests Unity ${{ matrix.mode }}
"""
new_job = """  unity-tests:
    if: github.event_name == 'workflow_dispatch'
    name: Tests Unity ${{ matrix.mode }}
"""

if old_job not in s:
    raise SystemExit("Job unity-tests introuvable : arrêt sans écriture.")

s = s.replace(old_job, new_job, 1)
p.write_text(s, encoding="utf-8")
print("Workflow Unity modifié.")
PY

# Contrôles avant commit
echo
echo "=== Vérification des déclencheurs ==="

grep -nE '^(name:|on:|  push:|  workflow_dispatch:|  unity-tests:|    if:)' \
  .github/workflows/build.yml \
  .github/workflows/unity-ci.yml

echo
echo "=== Tests Python ==="
python3 tools/check_csharp_static.py UnityProject/Assets
python3 tools/verify_unity_project.py UnityProject
python3 tools/tests/test_osm_to_unity.py

echo
echo "=== Vérification Git ==="
git diff --check
git status --short
git diff -- .github/workflows/build.yml .github/workflows/unity-ci.yml

# Commit et push des deux workflows uniquement
git add .github/workflows/build.yml .github/workflows/unity-ci.yml
git commit -m "ci: separate Godot and Unity workflows"
git push origin HEAD:refs/heads/feat/unity-migration

echo
echo "CORRECTIF POUSSE SUR $BRANCH"
echo "Sauvegardes : $BACKUP"
