"""Local Docker rehearsal. Receives only a freshly synthesized database in memory."""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
V6 = "635804e59259f4a1f975e717f783997370d64625"
HOST = "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
LOAD = """
from pathlib import Path
import sys, shutil
from app.version import VERSION
assert VERSION == '6.6.10'
with Path('/data/synthetic.sqlite').open('xb') as out:
    shutil.copyfileobj(sys.stdin.buffer, out)
"""


def rehearse(data):
    project = "flow-private-" + secrets.token_hex(8)
    print("Compose project:", project, flush=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("COMPOSE_", "FLOW_", "DOCKER_", "BUILDX_"))}
    env["FLOW_PASSWORD"] = secrets.token_hex(32)
    docker = ["docker", "--host", HOST]

    def run(args, payload=b"", *, capture=False):
        result = subprocess.run(args, cwd=ROOT, env=env, input=payload,
                                stdout=subprocess.PIPE if capture else None, check=True)
        return result.stdout

    try:
        run(docker + ["compose", "version"], capture=True)
        # Only the committed build inputs go to the local engine, never the working tree.
        head = run(["git", "rev-parse", "HEAD"], capture=True).decode().strip()
        if run(["git", "status", "--porcelain", "--untracked-files=no"], capture=True):
            raise RuntimeError("Dirty checkout")
        spec = (ROOT / ".github/compose.migration.yml").read_text(encoding="utf-8")
        probe = (ROOT / "tests/compose_migration.py").read_bytes()
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            images = []
            compose = docker + ["compose", "--project-name", project, "--env-file",
                                str(folder / "empty.env"), "-f", str(folder / "compose.yml")]
            (folder / "empty.env").touch()
            try:
                for tag, ref in [("v6-ci", V6), ("ci", head)]:
                    name = f"{project}:{tag}"
                    spec = spec.replace("flow-finance:" + tag, name)
                    print("Build", ref[:12], flush=True)
                    source = run(["git", "archive", "--format=tar", ref, "app", "maintenance",
                                  "tests", "Dockerfile", "requirements.txt", "docker-compose.yml",
                                  "install-update-helper.sh"], capture=True)
                    run(docker + ["build", "--build-arg", "GIT_COMMIT=" + ref, "-t", name, "-"], source)
                    images.append(name)
                (folder / "compose.yml").write_text(spec, encoding="utf-8")
                run(compose + ["config", "--quiet"])
                once = compose + ["run", "--pull", "never", "--rm", "-T", "--no-deps", "--entrypoint", "python"]
                try:
                    run(once + ["legacy", "-c", LOAD], data)
                    for phase in ("legacy", "save", "candidate", "restart", "restore", "rollback"):
                        print("Check", phase, flush=True)
                        command = ["-", phase, "--apply", "--profile"]
                        if phase in ("save", "restore"):
                            run(once + [phase] + command, probe)
                        else:
                            service = "candidate" if phase == "restart" else phase
                            run(compose + ["up", "--pull", "never", "--no-build", "--force-recreate",
                                           "--wait", "--wait-timeout", "90", service])
                            run(compose + ["exec", "-T", service, "python"] + command, probe)
                            run(compose + ["stop", service])
                finally:
                    run(compose + ["down", "--volumes"])
            finally:
                if images:
                    run(docker + ["image", "rm"] + images)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("Docker rehearsal failed") from exc
