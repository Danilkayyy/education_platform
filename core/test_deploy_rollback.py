import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless


@skipUnless(os.name == "posix", "Deployment requires Bash on Linux")
class DeploymentRollbackTests(TestCase):
    def run_deployment(self, fail=""):
        script = Path(__file__).resolve().parents[1] / "ops/deploy/update_server.sh"
        harness = r'''
source "$DEPLOY_SCRIPT"
docker() {
  printf 'docker %s\n' "$*" >> "$CALLS"
  [[ -z "$FAIL_MATCH" || "docker $*" != *"$FAIL_MATCH"* ]]
}
systemctl() {
  printf 'systemctl %s\n' "$*" >> "$CALLS"
  if [[ "$1" == show ]]; then
    echo success
  fi
  [[ -z "$FAIL_MATCH" || "systemctl $*" != *"$FAIL_MATCH"* ]]
}
compose=(docker compose)
deploy_release
'''
        with TemporaryDirectory() as directory:
            calls = Path(directory) / "calls"
            result = subprocess.run(
                ["bash", "-c", harness],
                env={**os.environ, "DEPLOY_SCRIPT": str(script), "CALLS": str(calls), "FAIL_MATCH": fail},
                capture_output=True, text=True, timeout=10,
            )
            return result, calls.read_text(encoding="utf-8").splitlines()

    def test_success_checks_worker_and_web(self):
        result, calls = self.run_deployment()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("check_ai_worker" in call for call in calls))
        self.assertTrue(any("healthcheck.py" in call for call in calls))
        self.assertFalse(any("--no-deps" in call for call in calls))

    def test_failed_health_check_restores_previous_image(self):
        result, calls = self.run_deployment("check_ai_worker")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("docker tag digital-textbook:rollback digital-textbook:server", calls)
        self.assertTrue(any("up --no-build --no-deps" in call for call in calls))

    def test_failed_backup_never_switches_containers(self):
        result, calls = self.run_deployment("systemctl start")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("compose up" in call for call in calls))
        self.assertIn("docker tag digital-textbook:rollback digital-textbook:server", calls)
