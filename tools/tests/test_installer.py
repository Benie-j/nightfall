#!/usr/bin/env python3
"""Tests de apply_phase1_yopougon.sh (depots git temporaires, HOME temporaire). Necessite bash, git, sha256sum.
Ignores automatiquement dans un depot ou l'installateur n'est pas present (il vit a la racine du ZIP de livraison)."""
import hashlib
import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "apply_phase1_yopougon.sh"
MANIFEST = ROOT / "PHASE1_MANIFEST.sha256"
BRANCH = "feat/unity-migration"
JSON_REL = "UnityProject/Assets/Nightfall/Resources/Data/yopougon_unity.json"
READY = INSTALLER.is_file() and MANIFEST.is_file() and shutil.which("git") and shutil.which("bash") and shutil.which("sha256sum")


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def snapshot(root):
    out = {}
    for p in sorted(pathlib.Path(root).rglob("*")):
        if ".git" in p.parts or not p.is_file():
            continue
        out[str(p.relative_to(root))] = sha(p)
    return out


@unittest.skipUnless(READY, "installateur/manifeste/git absents de cet arbre : tests ignores (executes depuis le ZIP de livraison)")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"; self.home.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", PYTHONDONTWRITEBYTECODE="1")

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo)] + list(args), env=self.env, capture_output=True, text=True, check=True).stdout

    def make_repo(self, branch=BRANCH, files=None, commit=True):
        repo = self.tmp / "repo"
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        base = {"project.godot": "godot", ".gitignore": ".godot/\nbuild/\n",
                "UnityProject/Assets/Nightfall/Scripts/Keep.cs": "// base\n"}
        base.update(files or {})
        for rel, text in base.items():
            p = repo / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
        self.git(repo, "add", "-A"); self.git(repo, "commit", "-qm", "base")
        if branch != "main":
            self.git(repo, "checkout", "-q", "-b", branch)
        return repo

    def run_installer(self, repo, *flags, bundle=None, env=None):
        script = (bundle or ROOT) / "apply_phase1_yopougon.sh"
        return subprocess.run(["bash", str(script), str(repo)] + list(flags), env=env or self.env, capture_output=True, text=True)

    def manifest_entries(self):
        return [l.split() for l in MANIFEST.read_text().splitlines() if l.strip()]

    # ------------------------------------------------------------------ refus
    def test_refuses_main_and_other_branches(self):
        for branch in ("main", "dev"):
            shutil.rmtree(self.tmp / "repo", True)
            repo = self.make_repo(branch=branch)
            before = snapshot(repo)
            r = self.run_installer(repo)
            self.assertNotEqual(r.returncode, 0, branch)
            self.assertEqual(snapshot(repo), before, "le depot ne doit pas changer")
            self.assertIn("main" if branch == "main" else BRANCH, r.stderr)

    def test_refuses_uncommitted_changes_in_target_file(self):
        repo = self.make_repo(files={".github/workflows/unity-ci.yml": "v1\n"})
        (repo / ".github/workflows/unity-ci.yml").write_text("modifie localement\n")
        before = snapshot(repo)
        r = self.run_installer(repo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("non commitees", r.stderr)
        self.assertEqual(snapshot(repo), before)

    def test_any_entry_no_longer_overwrites_tracked_json(self):
        """Correctif ANY : un JSON suivi par Git, propre, different de la version auditee est refuse."""
        repo = self.make_repo(files={JSON_REL: '{"mon": "fichier"}'})
        before = snapshot(repo)
        r = self.run_installer(repo)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("suivi par Git", r.stderr)
        self.assertIn("Refus d'ecraser", r.stderr)
        self.assertEqual(snapshot(repo), before)               # JSON intact ET aucun autre fichier installe
        self.assertFalse((repo / "tools/fetch_osm_yopougon.py").exists())

    def test_untracked_different_json_is_refused_too(self):
        repo = self.make_repo()
        p = repo / JSON_REL; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("{}")
        r = self.run_installer(repo, "--allow-dirty")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("non suivi par Git", r.stderr)
        self.assertEqual(p.read_text(), "{}")

    def test_manifest_with_any_is_rejected(self):
        b = self.fake_bundle({"tools/a.txt": "x"}, origs={"tools/a.txt": "ANY"})
        repo = self.make_repo()
        r = self.run_installer(repo, bundle=b)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("interdite", r.stderr)

    def test_corrupted_bundle_is_refused_before_any_write(self):
        b = self.tmp / "bundle"; b.mkdir()
        shutil.copy(INSTALLER, b); shutil.copy(MANIFEST, b); shutil.copy(ROOT / ".gitignore", b)
        for _, _, rel in self.manifest_entries():
            (b / rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy(ROOT / rel, b / rel)
        (b / "tools/osm_to_unity.py").write_text("# corrompu\n")
        repo = self.make_repo(); before = snapshot(repo)
        r = self.run_installer(repo, bundle=b)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("corrompu", r.stderr)
        self.assertEqual(snapshot(repo), before)

    # ------------------------------------------------------------------ succes
    def test_dry_run_writes_nothing(self):
        repo = self.make_repo(); before = snapshot(repo)
        r = self.run_installer(repo, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(snapshot(repo), before)
        self.assertFalse((self.home / "nightfall_backups").exists())

    def test_install_idempotence_and_godot_untouched(self):
        repo = self.make_repo()
        r = self.run_installer(repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for new, _, rel in self.manifest_entries():
            self.assertEqual(sha(repo / rel), new, rel)
        self.assertEqual((repo / "project.godot").read_text(), "godot")
        gi = (repo / ".gitignore").read_text()
        self.assertTrue(gi.startswith(".godot/\nbuild/\n"))
        self.assertIn("UnityProject/Library/", gi)
        self.assertEqual(gi.count("__pycache__/"), 1)
        self.assertFalse(list(repo.rglob("__pycache__")))
        self.assertFalse(list(repo.rglob("*.nightfall-new")))
        self.assertTrue(list((self.home / "nightfall_backups").glob("phase1_yopougon_*/.gitignore")))
        again = self.run_installer(repo)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("deja a jour", again.stdout)
        self.assertEqual(self.git(repo, "branch", "--show-current").strip(), BRANCH)
        self.assertEqual(self.git(repo, "log", "--oneline").count("\n"), 1)     # rien n'est commite

    def test_rollback_restores_exact_state_on_post_check_failure(self):
        repo = self.make_repo(); before = snapshot(repo)
        stub = self.tmp / "stubbin"; stub.mkdir()
        py = stub / "python3"; py.write_text("#!/bin/sh\nexit 1\n"); py.chmod(py.stat().st_mode | stat.S_IEXEC)
        env = dict(self.env, PATH=str(stub) + os.pathsep + self.env["PATH"])
        r = self.run_installer(repo, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("retour arriere", r.stderr)
        self.assertEqual(snapshot(repo), before)

    # ------------------------------------------------------------------ faux paquet : versions auditees
    def fake_bundle(self, payload, origs):
        b = self.tmp / "fakebundle"; shutil.rmtree(b, True); b.mkdir()
        shutil.copy(INSTALLER, b)
        payload = dict(payload)
        payload.setdefault("tools/validate_yopougon_unity.py", "print('VALIDE')\n")
        payload.setdefault("tools/tests/test_stub.py", "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n")
        lines = []
        for rel, text in payload.items():
            (b / rel).parent.mkdir(parents=True, exist_ok=True); (b / rel).write_text(text)
            lines.append("%s  %s  %s" % (sha(b / rel), origs.get(rel, "NEW"), rel))
        (b / "PHASE1_MANIFEST.sha256").write_text("\n".join(lines) + "\n")
        (b / ".gitignore").write_text("x/\n")
        return b

    def test_audited_version_is_replaced_with_backup_and_list_of_shas(self):
        old_a, old_b = "version A\n", "version B\n"
        for installed, expected_ok in ((old_a, True), (old_b, True), ("inconnue\n", False)):
            shutil.rmtree(self.tmp / "repo", True)
            repo = self.make_repo(files={"tools/a.txt": installed})
            sha_a = hashlib.sha256(old_a.encode()).hexdigest(); sha_b = hashlib.sha256(old_b.encode()).hexdigest()
            b = self.fake_bundle({"tools/a.txt": "nouvelle\n"}, origs={"tools/a.txt": sha_a + "," + sha_b})
            r = self.run_installer(repo, bundle=b)
            if expected_ok:
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual((repo / "tools/a.txt").read_text(), "nouvelle\n")
                backups = list((self.home / "nightfall_backups").glob("phase1_yopougon_*/tools/a.txt"))
                self.assertEqual(backups[-1].read_text(), installed)
            else:
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual((repo / "tools/a.txt").read_text(), "inconnue\n")
            shutil.rmtree(self.home / "nightfall_backups", True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
