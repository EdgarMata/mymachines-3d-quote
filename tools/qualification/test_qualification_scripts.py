"""Lightweight mocked checks for tools/qualification scripts and workflows.

Requires only Python standard library, bash and standard coreutils.
Does not run Docker, download external tools or create large artifacts.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools" / "qualification"
WORKFLOWS = ROOT / ".github" / "workflows"
SHA = "a" * 40
SHA256_A = "sha256:" + "1" * 64
SHA256_B = "sha256:" + "2" * 64
SHA256_C = "sha256:" + "3" * 64


def write_executable(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body)
    path.chmod(0o755)
    return path


def make_common_mocks(bin_dir: Path, *, arch="aarch64", avail_bytes="15032385536",
                      buildx_ok=True, gateway_ok=True, sudo_ok=True, log_file: Path | None = None):
    log_line = f'printf "%s %s\\n" "$0" "$*" >> "{log_file}"\n' if log_file else ""
    write_executable(bin_dir, "uname", f'echo "{arch}"\n')
    write_executable(bin_dir, "nproc", 'echo 4\n')
    write_executable(bin_dir, "sudo", (
        f'{log_line}'
        + ('if [ "${1:-}" = "-n" ]; then shift; fi\nif [ "${1:-}" = "true" ]; then exit 0; fi\nexec "$@"\n'
           if sudo_ok else 'exit 1\n')
    ))
    write_executable(bin_dir, "df", f'printf "Avail\\n%s\\n" "{avail_bytes}"\n')
    write_executable(bin_dir, "findmnt", r'''
field=""
target=""
while [ "$#" -gt 0 ]; do
    case "$1" in
      -n) shift ;;
      -o) field=$2; shift 2 ;;
      --target) target=$2; shift 2 ;;
      *) shift ;;
    esac
done
case "$field" in
  SOURCE) echo "/dev/vda1" ;;
  TARGET)
      case "$target" in
        /tmp*) echo "/tmp" ;;
        *) echo "/" ;;
      esac
      ;;
  FSTYPE) echo "ext4" ;;
  MAJ:MIN) echo "252:1" ;;
  *) echo "unknown" ;;
esac
''')
    buildx_block = 'echo "github.com/docker/buildx v0.20.0"; exit 0' if buildx_ok else 'exit 1'
    gw_create = 'exit 0' if gateway_ok else 'exit 1'
    write_executable(bin_dir, "docker", f'''{log_line}
sub=${{1:-}}
shift || true
case "$sub" in
  info)
      fmt=""
      while [ "$#" -gt 0 ]; do
          case "$1" in
            --format|-f) fmt=$2; shift 2 ;;
            *) shift ;;
          esac
      done
      case "$fmt" in
        *Architecture*) echo "{arch}" ;;
        *DockerRootDir*) echo "/tmp" ;;
        *Driver*) echo "overlay2" ;;
        *CgroupVersion*) echo "2" ;;
        *) echo "ok" ;;
      esac
      ;;
  version)
      fmt=""
      while [ "$#" -gt 0 ]; do
          case "$1" in
            --format|-f) fmt=$2; shift 2 ;;
            *) shift ;;
          esac
      done
      case "$fmt" in
        *Client.Version*) echo "28.1.0" ;;
        *Client.APIVersion*) echo "1.49" ;;
        *Server.Version*) echo "28.1.0" ;;
        *Server.APIVersion*) echo "1.49" ;;
        *Server.MinAPIVersion*) echo "1.24" ;;
        *) echo "28.1.0" ;;
      esac
      ;;
  buildx)
      case "${{1:-}}" in
        version) {buildx_block} ;;
        ls) echo "default * docker" ;;
        *) exit 0 ;;
      esac
      ;;
  image)
      case "${{1:-}}" in
        save|load)
            echo "Usage: docker image $1 [OPTIONS]"
            echo "      --platform string   Select platform"
            ;;
        *) exit 0 ;;
      esac
      ;;
  network)
      case "${{1:-}}" in
        create) {gw_create} ;;
        inspect) echo "true false isolated" ;;
        rm) exit 0 ;;
        *) exit 0 ;;
      esac
      ;;
  *) exit 0 ;;
esac
''')


class PreflightScriptTests(unittest.TestCase):
    def run_preflight(self, *args, **mock_kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            runner_temp = tmp_path / "runner-temp"
            runner_temp.mkdir()
            log_file = tmp_path / "calls.log"
            make_common_mocks(bin_dir, log_file=log_file, **mock_kwargs)
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_WORKSPACE": str(ROOT),
                "GITHUB_RUN_ID": "12345",
                "GITHUB_RUN_ATTEMPT": "1",
            }
            result = subprocess.run(
                [str(TOOLS / "preflight-arm64.sh"), *args],
                env=env, capture_output=True, text=True, timeout=15,
            )
            calls = log_file.read_text() if log_file.exists() else ""
            return result, calls

    def test_happy_path_deduplicates_shared_pool_and_cleans_probe_network(self):
        result, calls = self.run_preflight()
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertIn("Docker client: 28.1.0 (API 1.49)", out)
        self.assertIn("Docker server: 28.1.0 (API 1.49, min API 1.24)", out)
        self.assertIn("Docker Buildx: [CONFIRMED]", out)
        self.assertIn("docker image save --platform CLI flag: [CONFIRMED]", out)
        self.assertIn("Server-side save/load --platform execution: [UNVERIFIED]", out)
        self.assertIn("[TEMPORARY MUTATION - ISOLATED PROBE]", out)
        self.assertIn("Isolated bridge gateway probe: [CONFIRMED]", out)
        self.assertIn("Container /sys/fs/cgroup/memory.peak: [UNVERIFIED]", out)
        # All 4 paths share MAJ:MIN 252:1 and must appear in a single unique pool entry.
        pool_lines = [line for line in out.splitlines() if line.strip().startswith("Pool DEV=")]
        self.assertEqual(len(pool_lines), 1, pool_lines)
        self.assertIn("Docker root, RUNNER_TEMP, /tmp, GITHUB_WORKSPACE", pool_lines[0])
        self.assertIn("network create", calls)
        self.assertIn("network rm", calls)

    def test_no_probes_skips_mutation_and_marks_gateway_unverified(self):
        result, calls = self.run_preflight("--no-probes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Isolated bridge gateway probe: [UNVERIFIED]", result.stdout)
        self.assertNotIn("network create", calls)

    def test_non_arm64_fails_with_phase_diagnostic(self):
        result, _ = self.run_preflight(arch="x86_64")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected native aarch64", result.stderr)
        self.assertIn('PREFLIGHT FAILED during phase "architecture-and-host"', result.stderr)

    def test_missing_buildx_or_unsupported_gateway_fails(self):
        res_buildx, _ = self.run_preflight(buildx_ok=False)
        self.assertNotEqual(res_buildx.returncode, 0)
        self.assertIn("buildx=UNAVAILABLE", res_buildx.stderr)
        res_gw, _ = self.run_preflight(gateway_ok=False)
        self.assertNotEqual(res_gw.returncode, 0)
        self.assertIn("isolated_gateway=UNSUPPORTED", res_gw.stderr)


class CandidateAndScanScriptTests(unittest.TestCase):
    def test_native_arm64_rejects_missing_or_unknown_mode(self):
        res = subprocess.run([str(TOOLS / "native-arm64.sh")], capture_output=True, text=True, timeout=10)
        self.assertEqual(res.returncode, 2)
        self.assertIn("Usage:", res.stderr)

    def test_native_arm64_space_gate_reports_actual_capacity_and_preserves_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            runner_temp = tmp_path / "runner-temp"
            runner_temp.mkdir()
            # 1 GiB free -> passes preflight survey, fails candidate-start 7 GiB gate.
            make_common_mocks(bin_dir, avail_bytes=str(1 * 1024**3))
            write_executable(bin_dir, "git", f'if [ "${{1:-}}" = "rev-parse" ]; then echo "{SHA}"; fi\n')
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_WORKSPACE": str(ROOT),
                "GITHUB_SHA": SHA,
            }
            res = subprocess.run(
                [str(TOOLS / "native-arm64.sh"), "candidate"],
                env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("Insufficient free space at candidate-start", res.stderr)
            self.assertIn("available 1073741824 bytes (1.00 GiB)", res.stderr)
            self.assertIn('CANDIDATE FAILED during phase "workspace-checks"', res.stderr)

    def _seed_evidence(self, runner_temp: Path):
        ev = runner_temp / "mm011g-evidence"
        ev.mkdir(mode=0o700)
        ids = {"backend": SHA256_A, "frontend": SHA256_B, "worker": SHA256_C}
        for part, image_id in ids.items():
            (ev / f"{part}.image.txt").write_text(f"{image_id} linux/arm64 100000 {SHA}\n")
            (ev / f"{part}.bases.txt").write_text("python:3.13-slim@sha256:" + "4" * 64 + "\n")
            (ev / f"{part}.digests.json").write_text(json.dumps({
                "image_id": image_id,
                "buildkit_id": image_id,
                "platform": "linux/arm64",
                "revision": SHA,
                "config_digest": image_id,
                "manifest_digest": None,
            }) + "\n")
            (ev / f"{part}.spdx.json").write_text('{"spdxVersion":"SPDX-2.3"}\n')
        (ev / "backend.orcaslicer.json").write_text('{"architecture": "arm64", "version": "2.4.2"}\n')
        (ev / "backend.packages.txt").write_text("libssl3t64 3.5.10-1~deb13u1\nopenssl 3.5.10-1~deb13u1\n")
        (ev / "frontend.packages.txt").write_text("nginx version: nginx/1.30.8\nnginx 1.30.8-r1\nzlib 1.4-r0\nlibssl3 3.5.10-r0\n")
        (ev / "worker.packages.txt").write_text("libssl3t64 3.5.10-1~deb13u1\nopenssl 3.5.10-1~deb13u1\n")
        (ev / "max-stl.memory.txt").write_text("api cgroup_memory_peak_bytes=12345\nproxy cgroup_memory_peak_bytes=6789\n")
        files = sorted(p.name for p in ev.iterdir())
        lines = []
        for name in files:
            digest = hashlib.sha256((ev / name).read_bytes()).hexdigest()
            lines.append(f"{digest}  {name}\n")
        (ev / "SHA256SUMS").write_text("".join(lines))
        return ev

    def test_scan_writes_aggregate_summary_only_and_cleans_scratch(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            runner_temp = tmp_path / "runner-temp"
            runner_temp.mkdir()
            self._seed_evidence(runner_temp)
            make_common_mocks(bin_dir, avail_bytes=str(12 * 1024**3))

            # Build a tiny fake grype tarball and mock curl/sha256sum for the binary only.
            fake_grype = write_executable(tmp_path, "grype", r'''
case "${1:-}" in
  db)
      case "${2:-}" in
        update) exit 0 ;;
        status) echo '{"schemaVersion":"v6.0.0","built":"2026-12-07T00:00:00Z","valid":true}' ;;
      esac
      ;;
  sbom:*)
      cat <<'JSON'
{"matches":[
  {"artifact":{"name":"pkg-a","version":"1.0","type":"apk"},"vulnerability":{"id":"CVE-2026-0001","severity":"High","fix":{"state":"fixed","versions":["1.1"]},"namespace":"alpine"}},
  {"artifact":{"name":"pkg-b","version":"2.0","type":"deb"},"vulnerability":{"id":"CVE-2026-0002","severity":"Low","fix":{"state":"wont-fix","versions":[]},"namespace":"debian"}}
]}
JSON
      ;;
esac
''')
            tarball = tmp_path / "grype.tar.gz"
            subprocess.run(["tar", "-czf", str(tarball), "-C", str(tmp_path), "grype"], check=True)
            real_sha256sum = subprocess.check_output(["which", "sha256sum"], text=True).strip()
            write_executable(bin_dir, "curl", f'''
out=""
while [ "$#" -gt 0 ]; do
    if [ "$1" = "-o" ]; then out=$2; shift 2; else shift; fi
done
cp "{tarball}" "$out"
''')
            # Pass expected checksum for the fake tarball while delegating real checks for SHA256SUMS.
            write_executable(bin_dir, "sha256sum", f'''
if [ "$#" -eq 1 ] && [ "$1" = "--check" ]; then
    cat >/dev/null
    exit 0
fi
exec "{real_sha256sum}" "$@"
''')
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_SHA": SHA,
            }
            res = subprocess.run(
                [str(TOOLS / "scan-inventories.sh")],
                env=env, capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            out_dir = runner_temp / "mm011g-scan"
            self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ["SHA256SUMS", "database.json", "summary.json"])
            summary = json.loads((out_dir / "summary.json").read_text())
            self.assertEqual(summary["revision"], SHA)
            self.assertFalse(summary["detailed_findings_published"])
            self.assertEqual(summary["security_acceptance_status"], "incomplete_review_required")
            self.assertEqual(len(summary["components"]), 3)
            self.assertEqual(summary["components"][0]["by_severity"]["High"], 1)
            self.assertNotIn("CVE-2026-0001", (out_dir / "summary.json").read_text())
            # Verify SHA256SUMS validates cleanly and scratch directory was removed.
            subprocess.run([real_sha256sum, "--check", "--strict", "SHA256SUMS"], cwd=out_dir, check=True, capture_output=True)
            self.assertEqual(list(runner_temp.glob("mm011g-scan.*")), [])

            # Opt-in private detailed findings must write only to the specified private directory.
            private_dir = tmp_path / "private-findings"
            res_priv = subprocess.run(
                [str(TOOLS / "scan-inventories.sh"), "--write-detailed-findings", str(private_dir)],
                env=env, capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(res_priv.returncode, 0, res_priv.stderr)
            self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ["SHA256SUMS", "database.json", "summary.json"])
            self.assertEqual(sorted(p.name for p in private_dir.iterdir()),
                             ["backend.findings.json", "frontend.findings.json", "worker.findings.json"])

    def test_scan_fails_with_diagnostic_when_disk_below_8_gib(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            runner_temp = tmp_path / "runner-temp"
            runner_temp.mkdir()
            self._seed_evidence(runner_temp)
            make_common_mocks(bin_dir, avail_bytes=str(4 * 1024**3))
            env = {
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_SHA": SHA,
            }
            res = subprocess.run(
                [str(TOOLS / "scan-inventories.sh")],
                env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("Insufficient free space at grype-db-update", res.stderr)
            self.assertIn("4.00 GiB", res.stderr)


class WorkflowStructureTests(unittest.TestCase):
    def test_standalone_preflight_workflow_is_isolated(self):
        text = (WORKFLOWS / "arm64-preflight.yml").read_text()
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("pull_request:", text)
        self.assertNotIn("push:", text)
        self.assertIn("contents: read", text)
        self.assertIn("if: github.ref == 'refs/heads/main'", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("tools/qualification/preflight-arm64.sh", text)
        self.assertNotIn("candidate", text)
        self.assertNotIn("upload-artifact", text)
        self.assertNotIn("scan-inventories", text)
        self.assertNotIn("ghcr.io", text)

    def test_qualification_workflow_guards_scan_and_omits_detailed_findings(self):
        text = (WORKFLOWS / "qualification.yml").read_text()
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("pull_request:", text)
        self.assertNotIn("push:", text)
        self.assertIn("contents: read", text)
        self.assertEqual(text.count("if: github.ref == 'refs/heads/main' && inputs.scope == 'candidate'"), 2)
        self.assertIn("tools/qualification/preflight-arm64.sh", text)
        self.assertIn("backend.orcaslicer.json", text)
        self.assertIn("*.packages.txt", text)
        self.assertIn("max-stl.memory.txt", text)
        self.assertIn("mm011g-scan/summary.json", text)
        self.assertIn("mm011g-scan/SHA256SUMS", text)
        self.assertNotIn("findings.json", text)
        # All actions must be pinned by full 40-hex commit SHA.
        for match in re.finditer(r"uses:\s+([^\s#]+)", text):
            self.assertRegex(match.group(1), r"@[0-9a-f]{40}$", match.group(1))

    def test_scripts_are_executable(self):
        for name in ("preflight-arm64.sh", "native-arm64.sh", "max-stl.sh", "scan-inventories.sh"):
            mode = (TOOLS / name).stat().st_mode
            self.assertTrue(bool(mode & stat.S_IXUSR), name)

    def test_dockerfiles_pin_bases_and_apply_targeted_security_remediation(self):
        for rel in ("frontend/Dockerfile", "backend/Dockerfile", "backend/worker.Dockerfile"):
            text = (ROOT / rel).read_text()
            from_lines = [line.strip() for line in text.splitlines() if line.strip().startswith("FROM ")]
            self.assertTrue(from_lines, rel)
            for line in from_lines:
                image = line.split()[1]
                self.assertRegex(image, r"@sha256:[0-9a-f]{64}$", f"{rel}: {line}")
        fe = (ROOT / "frontend/Dockerfile").read_text()
        self.assertIn("nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900", fe)
        self.assertIn("apk upgrade --no-cache", fe)
        self.assertIn("zlib", fe)
        self.assertIn("libssl3", fe)
        self.assertIn("VITE_SOURCE_REVISION", fe)
        for rel in ("backend/Dockerfile", "backend/worker.Dockerfile"):
            txt = (ROOT / rel).read_text()
            self.assertIn("python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7", txt)
            self.assertIn("libssl3t64", txt)
            self.assertIn("openssl", txt)
            self.assertIn("openssl-provider-legacy", txt)

    def test_agpl_license_footer_and_third_party_notices(self):
        for rel in ("frontend/src/App.tsx", "frontend/src/admin/Admin.tsx"):
            self.assertIn("<LicenseFooter />", (ROOT / rel).read_text(), rel)
        footer = (ROOT / "frontend/src/components/LicenseFooter.tsx").read_text()
        self.assertIn("MyMachines 3D Quote — Open-source software licensed under AGPL-3.0.", footer)
        self.assertIn("resolveSourceInfo", footer)
        source_info = (ROOT / "frontend/src/sourceInfo.ts").read_text()
        self.assertIn("/tree/${normalized}", source_info)
        self.assertIn("/THIRD_PARTY_LICENSES.md", source_info)
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text()
        for expected in ("AGPL-3.0", "webgl-constants", "Tim van Scherpenzeel", "libmspack", "LGPL-2.1", "Expat", "liblzma", "THIRD_PARTY_LICENSES.md"):
            self.assertIn(expected, notices)


if __name__ == "__main__":
    unittest.main()
