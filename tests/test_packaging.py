import os
import re
import secrets
import shlex
import subprocess
import tarfile
from email.parser import BytesParser
from pathlib import Path
from typing import cast
from zipfile import ZipFile

import pytest
from pydantic import TypeAdapter

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "deploy/Dockerfile"
BUILD_CANARY = secrets.token_urlsafe(48)


def record(value: object) -> dict[str, object]:
    assert isinstance(value, dict) and all(isinstance(key, str) for key in value)
    return cast(dict[str, object], value)


def sequence(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def execute(
    arguments: list[str], *, env: dict[str, str] | None = None, input_text: str | None = None
) -> str:
    result = subprocess.run(
        arguments,
        cwd=ROOT,
        env=env,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise AssertionError(f"{arguments[0]} exited {result.returncode}; output withheld")
    return result.stdout


def compose(tmp_path: Path, *, local: bool) -> tuple[dict[str, object], str]:
    private = tmp_path / "runtime.env"
    canary = secrets.token_urlsafe(48)
    private.write_text(f"JWT_SECRET={canary}\n")
    private.chmod(0o600)
    env = dict(
        os.environ,
        UNIPULSE_RUNTIME_ENV_FILE=str(private),
        UNIPULSE_LOCAL_ENV_FILE=str(private),
        API_DOMAIN="api.example.invalid",
        ACME_EMAIL="operator@example.invalid",
        VITE_API_BASE_URL="https://api.example.invalid",
    )
    arguments = ["docker", "compose", "--env-file", "/dev/null", "-f", "deploy/compose.yaml"]
    if local:
        arguments.extend(["-f", "deploy/compose.local.yaml"])
    arguments.extend(["config", "--no-env-resolution", "--format", "json"])
    output = execute(arguments, env=env)
    if canary in output:
        raise AssertionError("Compose resolved protected runtime input; output withheld")
    return TypeAdapter(dict[str, object]).validate_json(output), output


def test_compose_resolution_failure_withholds_runtime_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unsafe_render(
        arguments: list[str], *, env: dict[str, str] | None = None, input_text: str | None = None
    ) -> str:
        assert env is not None
        return Path(env["UNIPULSE_RUNTIME_ENV_FILE"]).read_text()

    monkeypatch.setattr(f"{__name__}.execute", unsafe_render)
    with pytest.raises(AssertionError, match="output withheld") as failure:
        compose(tmp_path, local=True)
    value = (tmp_path / "runtime.env").read_text().split("=", 1)[1].strip()
    assert value not in str(failure.value)


def test_local_merge_replaces_public_ports_and_keeps_state_separate(tmp_path: Path) -> None:
    local, _ = compose(tmp_path, local=True)
    production, _ = compose(tmp_path, local=False)
    assert local["name"] == "unipulse-local"
    assert production["name"] == "unipulse"
    services = record(local["services"])
    api, caddy = record(services["api"]), record(services["caddy"])
    assert "ports" not in api
    ports = [record(port) for port in sequence(caddy["ports"])]
    assert len(ports) == 1
    assert ports[0]["host_ip"] == "127.0.0.1"
    assert str(ports[0]["published"]) == "8080" and ports[0]["target"] == 80
    assert record(caddy.get("environment", {})) == {}
    assert record(record(caddy["build"])["args"])["VITE_API_BASE_URL"] == "local-loopback"
    for name, volume in record(local["volumes"]).items():
        assert record(volume)["name"] != record(record(production["volumes"])[name])["name"]
    mounts = [record(mount) for mount in sequence(caddy["volumes"])]
    config = next(mount for mount in mounts if mount["target"] == "/etc/caddy/Caddyfile")
    assert config["read_only"] and str(config["source"]).endswith("/Caddyfile.local")


@pytest.mark.parametrize("local", [False, True])
def test_read_only_runtime_and_only_exact_caddy_peer_are_trusted(
    tmp_path: Path, local: bool
) -> None:
    config, output = compose(tmp_path, local=local)
    services = record(config["services"])
    api = record(services["api"])
    caddy = record(services["caddy"])
    environment = record(api["environment"])
    peer = record(record(caddy["networks"])["backplane"])["ipv4_address"]
    assert TypeAdapter(list[str]).validate_json(str(environment["TRUSTED_PROXY_CIDRS"])) == [
        f"{peer}/32"
    ]
    assert environment["MODEL_CACHE_DIR"] == "/data/models"
    assert environment["DATABASE_PATH"] == "/data/unipulse.sqlite3"
    assert environment["ALLOW_REMOTE_AI"] == environment["FREE_TIER_CONFIRMED"] == "false"
    assert "JWT_SECRET" not in record(api["environment"])
    assert "env_file" in api and "runtime.env" in output
    assert record(record(config["networks"])["backplane"])["internal"] is True
    for service in (api, caddy):
        assert service["read_only"] is True
        assert "ALL" in sequence(service["cap_drop"])
        assert "no-new-privileges:true" in sequence(service["security_opt"])
        assert sequence(service["tmpfs"]) and service["stop_grace_period"] == "40s"
        assert not service.get("privileged", False)


def test_all_publisher_images_are_immutable_and_no_host_environment_is_copied() -> None:
    source = DOCKERFILE.read_text()
    images = re.findall(r"^FROM (\S+)", source, re.MULTILINE)
    assert len(images) == 5
    assert all(re.fullmatch(r"[^\s]+:[^\s@]+@sha256:[a-f0-9]{64}", image) for image in images)
    assert "--frozen --no-dev --no-editable" in source
    assert "USER 10001:10001" in source
    assert "--host 0.0.0.0 --port 8000" in source
    assert "unipulse models verify && exec unipulse serve" in source
    assert not re.search(r"^COPY\s+(?:\.\s|\.venv|node_modules|\.env)", source, re.MULTILINE)


def test_docker_context_excludes_real_secret_and_host_state_canaries(tmp_path: Path) -> None:
    context = tmp_path / "context"
    context.mkdir()
    (context / ".dockerignore").write_bytes((ROOT / ".dockerignore").read_bytes())
    canary = secrets.token_urlsafe(48)
    excluded = [
        ".env",
        ".git/config",
        ".venv/private.py",
        "var/unipulse.sqlite3",
        "web/.env.production",
        "web/node_modules/private/index.js",
        "web/dist/index.html",
        "src/unipulse/.env",
        "src/unipulse/private.key",
        "web/public/private.pem",
    ]
    for name in excluded:
        path = context / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(canary)
    public = context / "src/unipulse/__init__.py"
    public.write_text('"""Public package."""\n')
    artifact = tmp_path / "context.tar"
    execute(
        [
            "docker",
            "build",
            "--network",
            "none",
            "--file",
            "-",
            "--output",
            f"type=tar,dest={artifact}",
            str(context),
        ],
        input_text="FROM scratch\nCOPY . /context/\n",
    )
    assert canary.encode() not in artifact.read_bytes()
    with tarfile.open(artifact) as archive:
        names = {member.name.removeprefix("./") for member in archive.getmembers()}
    assert "context/src/unipulse/__init__.py" in names
    assert not any(f"context/{name}" in names for name in excluded)


@pytest.mark.parametrize("filename", ["Caddyfile", "Caddyfile.local", "maintenance"])
def test_actual_caddy_validates_configs_offline_without_public_acme(
    filename: str, tmp_path: Path
) -> None:
    config = ROOT / "deploy" / filename
    if filename == "maintenance":
        config = tmp_path / "Caddyfile"
        template = (ROOT / "deploy/Caddyfile").read_text()
        config.write_text(
            template.replace(
                "\thandle @api {",
                "\t@write not method GET HEAD OPTIONS\n\trespond @write 503\n\thandle @api {",
            )
        )
    source = DOCKERFILE.read_text()
    image = next(
        image
        for image in re.findall(r"^FROM (\S+)", source, re.MULTILINE)
        if image.startswith("caddy:")
    )
    execute(
        [
            "docker",
            "run",
            "--pull",
            "never",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--user",
            "10001:10001",
            "--tmpfs",
            "/data:uid=10001,gid=10001,size=16777216",
            "--tmpfs",
            "/config:uid=10001,gid=10001,size=16777216",
            "--env",
            "API_DOMAIN=api.example.invalid",
            "--env",
            "ACME_EMAIL=operator@example.invalid",
            "--mount",
            f"type=bind,source={config},target=/etc/caddy/Caddyfile,readonly",
            image,
            "caddy",
            "validate",
            "--config",
            "/etc/caddy/Caddyfile",
        ]
    )


def test_wheel_contains_runtime_data_without_sibling_or_private_files(tmp_path: Path) -> None:
    execute(["uv", "build", "--wheel", "--offline", "--out-dir", str(tmp_path)])
    wheels = list(tmp_path.glob("*.whl"))
    assert len(wheels) == 1
    with ZipFile(wheels[0]) as archive:
        names = archive.namelist()
        metadata = BytesParser().parsebytes(
            archive.read(next(name for name in names if name.endswith(".dist-info/METADATA")))
        )
        assert metadata["Name"] == "unipulse"
        assert not any(
            name in str(metadata.get_all("Requires-Dist"))
            for name in ("traceguard", "pytest", "ruff", "mypy")
        )
        for name in ("seed.json", "models.lock.json"):
            assert archive.read(f"unipulse/_data/{name}") == (ROOT / "data" / name).read_bytes()
        assert not any(".env" in name or "traceguard" in name or "tests/" in name for name in names)
        model = TypeAdapter(dict[str, object]).validate_json(
            archive.read("unipulse/_data/models.lock.json")
        )
        assert model["dimension"] == 384


def test_real_caddy_strips_proxy_metadata_before_origin_validation(tmp_path: Path) -> None:
    config = tmp_path / "Caddyfile"
    source = (ROOT / "deploy/Caddyfile.local").read_text()
    assert source.count("api:8000") == 1
    config.write_text(source.replace("api:8000", "127.0.0.1:9000"))
    image = next(
        item
        for item in re.findall(r"^FROM (\S+)", DOCKERFILE.read_text(), re.MULTILINE)
        if item.startswith("caddy:")
    )
    script = r"""
set -eu
mkfifo /tmp/response
nc -l -p 9000 < /tmp/response > /tmp/request &
backend=$!
exec 3>/tmp/response
caddy run --config /etc/caddy/Caddyfile > /tmp/proxy.log 2>&1 3>&- &
proxy=$!
trap 'kill "$proxy" 2>/dev/null; wait "$proxy" 2>/dev/null' EXIT
attempt=0
until wget -q -O /dev/null http://127.0.0.1:8081/health/live; do
    attempt=$((attempt + 1))
    test "$attempt" -lt 50
    sleep 0.1
done
wget -q -O /dev/null --header='Origin: http://127.0.0.1:8080' \
    --header='Forwarded: for=hostile' --post-data='{}' \
    http://127.0.0.1/api/v1/auth/student 3>&- &
client=$!
attempt=0
cr=$(printf '\r')
until grep -q "^${cr}$" /tmp/request; do
    attempt=$((attempt + 1))
    test "$attempt" -lt 50
    sleep 0.1
done
printf 'HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n' >&3
exec 3>&-
wait "$client"
wait "$backend"
sed -n '/^[A-Za-z][A-Za-z-]*:/s/:.*//p' /tmp/request
"""
    names = (
        execute(
            [
                "docker",
                "run",
                "--pull",
                "never",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--user",
                "10001:10001",
                "--tmpfs",
                "/tmp:uid=10001,gid=10001,size=16777216",
                "--tmpfs",
                "/data:uid=10001,gid=10001,size=16777216",
                "--tmpfs",
                "/config:uid=10001,gid=10001,size=16777216",
                "--mount",
                f"type=bind,source={config},target=/etc/caddy/Caddyfile,readonly",
                image,
                "sh",
                "-c",
                script,
            ]
        )
        .lower()
        .splitlines()
    )
    assert "via" not in names and "forwarded" not in names
    assert "origin" in names and "x-forwarded-for" in names


@pytest.fixture(scope="module", params=["https://api.example.invalid", "local-loopback"])
def pages_output(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    origin = str(request.param)
    output = tmp_path_factory.mktemp("pages")
    execute(
        ["pnpm", "--dir", "web", "exec", "vite", "build", "--outDir", str(output)],
        env=dict(
            os.environ,
            CI="true",
            VITE_API_BASE_URL=origin,
            GROQ_API_KEY=BUILD_CANARY,
            UNIPULSE_PRIVATE_CANARY=BUILD_CANARY,
        ),
    )
    return output


def pages_rules(output: Path) -> dict[str, list[str]]:
    rules: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in (output / "_headers").read_text().splitlines():
        if line.startswith("/"):
            current = rules.setdefault(line, [])
        elif line.strip():
            assert current is not None and line.startswith("  ")
            current.append(line.strip())
    return rules


def test_actual_pages_build_has_one_exact_csp_and_retains_static_security(
    pages_output: Path,
) -> None:
    rules = pages_rules(pages_output)
    policy = next(line for line in rules["/*"] if line.startswith("Content-Security-Policy:"))
    assert policy.count("connect-src ") == 1
    assert policy.endswith(("connect-src https://api.example.invalid", "connect-src 'self'"))
    assert "*" not in policy and "local-loopback" not in policy and "${" not in policy
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    for line in (ROOT / "web/public/_headers").read_text().splitlines():
        if line.startswith("  Content-Security-Policy:"):
            assert policy.startswith(line.strip() + "; connect-src ")
    assert "Cache-Control: no-cache" in rules["/*"]
    assert "X-Content-Type-Options: nosniff" in rules["/*"]
    assert len(rules) <= 100
    assert all(len(line) <= 2000 for line in (pages_output / "_headers").read_text().splitlines())


def test_actual_pages_build_excludes_private_environment_canaries(pages_output: Path) -> None:
    files = [path for path in pages_output.rglob("*") if path.is_file()]
    assert files
    assert all(BUILD_CANARY.encode() not in path.read_bytes() for path in files)


def test_actual_pages_cache_policy_is_only_for_emitted_hashed_assets(pages_output: Path) -> None:
    rules = pages_rules(pages_output)
    assets = {
        "/" + path.relative_to(pages_output).as_posix()
        for path in (pages_output / "assets").iterdir()
        if path.suffix in {".js", ".css"}
    }
    immutable = {
        path for path, headers in rules.items() if any("immutable" in value for value in headers)
    }
    assert assets == immutable and len(assets) >= 4
    for asset in assets:
        assert re.fullmatch(r"/assets/[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(js|css)", asset)
        assert rules[asset] == [
            "! Cache-Control",
            "Cache-Control: public,max-age=31536000,immutable",
        ]
    for prefix in ("api", "mcp", "webhooks", "health"):
        for path in (f"/{prefix}", f"/{prefix}/*"):
            assert rules[path] == ["! Cache-Control", "Cache-Control: private,no-store"]
    assert "/index.html" not in immutable and "/assets/*" not in immutable


def test_actual_pages_native_spa_keeps_backend_and_missing_assets_out_of_index(
    pages_output: Path,
) -> None:
    assert not (pages_output / "404.html").exists()
    index = (pages_output / "index.html").read_bytes()
    for prefix in ("assets", "api", "mcp", "webhooks", "health"):
        missing = (pages_output / prefix / "404.html").read_bytes()
        assert missing != index and b"<script" not in missing and b"Not found" in missing
    assert (pages_output / "_redirects").read_text().splitlines() == [
        "/index.html / 301",
        "/app / 302",
        "/api /api/ 301",
        "/mcp /mcp/ 301",
        "/webhooks /webhooks/ 301",
        "/health /health/ 301",
        "/assets /assets/ 301",
    ]


def test_production_pages_build_rejects_http_remote_origin(tmp_path: Path) -> None:
    result = subprocess.run(
        ["pnpm", "--dir", "web", "exec", "vite", "build", "--outDir", str(tmp_path)],
        cwd=ROOT,
        env=dict(os.environ, CI="true", VITE_API_BASE_URL="http://api.example.invalid"),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0 and not (tmp_path / "index.html").exists()
    assert "HTTPS" in result.stderr


def test_workflow_trust_boundaries_and_all_required_local_gates() -> None:
    import yaml

    ci_path = ROOT / ".github/workflows/ci.yml"
    deploy_path = ROOT / ".github/workflows/deploy-web.yml"
    workflows = [
        record(yaml.load(path.read_text(), Loader=yaml.BaseLoader))
        for path in (ci_path, deploy_path, ROOT / ".github/workflows/deploy-api.yml")
    ]
    verified_actions = {
        "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
        "astral-sh/setup-uv": "36300bab3f61b84e19f32b6bd26b7897f3c7e951",
        "actions/setup-node": "8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce",
        "actions/cache": "55cc8345863c7cc4c66a329aec7e433d2d1c52a9",
        "actions/cache/save": "55cc8345863c7cc4c66a329aec7e433d2d1c52a9",
        "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
        "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",
    }
    for workflow in workflows:
        assert set(record(workflow["permissions"]).values()) == {"read"}
        assert "pull_request_target" not in record(workflow["on"])
        for job_value in record(workflow["jobs"]).values():
            for step_value in sequence(record(job_value)["steps"]):
                step = record(step_value)
                assert "continue-on-error" not in step
                if "uses" in step:
                    action, revision = str(step["uses"]).split("@")
                    assert verified_actions[action] == revision
                    if action == "actions/checkout":
                        assert record(step["with"])["persist-credentials"] == "false"
    ci = ci_path.read_text()
    required_workflows = {
        ".github/workflows/ci.yml",
        ".github/workflows/deploy-web.yml",
        ".github/workflows/deploy-api.yml",
    }
    ci_jobs = record(workflows[0]["jobs"])
    for name in ("python", "container_smoke"):
        invocations = [
            shlex.split(line.strip())
            for step in sequence(record(ci_jobs[name])["steps"])
            for line in str(record(step).get("run", "")).splitlines()
            if line.strip().startswith('"$RUNNER_TEMP/actionlint/actionlint" .github/')
        ]
        assert invocations, "Required job has no workflow validation"
        assert all(set(command[1:]) == required_workflows for command in invocations)
        setup = [
            record(step)
            for step in sequence(record(ci_jobs[name])["steps"])
            if record(step).get("name") == "Checksum-pinned Compose"
        ]
        assert len(setup) == 1
        install = str(setup[0]["run"])
        assert "v5.7.0/docker-compose-linux-x86_64" in install
        assert "7758048ad38e580f22559603312874fec8bb638d021a9e64182385fc17cc12a2" in install
        assert "sha256sum --check --strict" in install and "docker compose version" in install
        public_caches = {
            str(record(record(step)["with"])["path"])
            for step in sequence(record(ci_jobs[name])["steps"])
            if str(record(step).get("uses", "")).startswith("actions/cache/save@")
        }
        assert public_caches == {"var/models", "${{ runner.temp }}/unipulse-browser-zips"}
    for command in (
        "ruff check src tests scripts",
        "ruff format --check src tests scripts",
        "mypy --strict src scripts",
        "tests --ignore=tests/integration",
        "tests/test_citations.py -k noUncitedPolicyClaim",
        "tests/test_mcp.py -m loopback",
        "tests/integration/test_local_embeddings.py",
        "scripts/export_openapi.py --check",
        "pnpm --dir web lint",
        "pnpm --dir web typecheck",
        "pnpm --dir web test",
        "pnpm --dir web build",
        "node scripts/check_bundle.mjs",
        "pnpm --dir web e2e",
        "docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build",
    ):
        assert command in ci
    assert "iptables ip6tables" in ci and "-A UNIPULSE_OFFLINE -j REJECT" in ci
    assert "--no-install-project" in ci and "pip-audit --strict" in ci
    assert "scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local" in ci
    assert "${{ secrets." not in ci
    assert set(record(workflows[1]["on"])) == {"workflow_dispatch"}
    jobs = record(workflows[1]["jobs"])
    assert record(record(jobs["deploy"])["environment"])["name"] == "pages-production"
    assert "secrets." not in str(jobs["build"]) and "secrets." not in str(jobs["authorization"])
    deploy = deploy_path.read_text()
    assert "run.get('head_sha') == sha" in deploy and "run.get('conclusion') == 'success'" in deploy
    assert "prevent_self_review" in deploy and "environments/pages-production" in deploy
    assert "digest-mismatch: error" in deploy and "Artifact file checksum mismatch" in deploy
    assert "wrangler pages deploy" in deploy and "--commit-hash" in deploy
    assert not re.search(r"wrangler (?:pages project create|deploy\b)", deploy)
    assert "billing_disabled" in deploy and "timedelta(hours=24)" in deploy


def workflow_python(job: str, filename: str = "deploy-web.yml") -> str:
    import yaml

    workflow = record(
        yaml.load((ROOT / ".github/workflows" / filename).read_text(), Loader=yaml.BaseLoader)
    )
    steps = sequence(record(record(workflow["jobs"])[job])["steps"])
    script = next(
        str(record(step)["run"]) for step in steps if "<<'PY'" in str(record(step).get("run", ""))
    )
    return script.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "wrong-sha",
        "pull-request",
        "failed-ci",
        "self-review",
        "unprotected",
        "missing-environment",
    ],
)
@pytest.mark.parametrize("filename", ["deploy-web.yml", "deploy-api.yml"])
def test_real_dispatch_authorizer_rejects_untrusted_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str, filename: str
) -> None:
    import io
    import json
    import urllib.error
    import urllib.request

    sha = "a" * 40
    output = tmp_path / "output"
    for key, value in {
        "SOURCE_SHA": sha,
        "GITHUB_SHA": sha,
        "ARTIFACT_ID": "456",
        "CI_RUN_ID": "123",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REPOSITORY": "fixture/unipulse",
        "GH_TOKEN": "synthetic-token",
        "GITHUB_OUTPUT": str(output),
    }.items():
        monkeypatch.setenv(key, value)
    run: dict[str, object] = {
        "head_sha": "b" * 40 if case == "wrong-sha" else sha,
        "head_branch": "main",
        "event": "pull_request" if case == "pull-request" else "push",
        "status": "completed",
        "conclusion": "failure" if case == "failed-ci" else "success",
        "path": ".github/workflows/ci.yml",
        "head_repository": {"full_name": "fixture/unipulse"},
    }
    environment = {
        "protection_rules": [
            {
                "type": "required_reviewers",
                "reviewers": [{"id": 1}],
                "prevent_self_review": case != "self-review",
            }
        ],
        "deployment_branch_policy": {"protected_branches": case != "unprotected"},
    }

    def response(request: urllib.request.Request, timeout: int) -> io.BytesIO:
        assert timeout == 30
        if "/actions/artifacts/" in request.full_url:
            return io.BytesIO(
                json.dumps(
                    {
                        "expired": False,
                        "name": f"api-release-{sha}",
                        "workflow_run": {"id": 123, "head_sha": sha},
                    }
                ).encode()
            )
        if "/actions/runs/" in request.full_url:
            return io.BytesIO(json.dumps(run).encode())
        if "/environments/" in request.full_url:
            if case == "missing-environment":
                raise urllib.error.HTTPError(request.full_url, 404, "missing", {}, None)
            return io.BytesIO(json.dumps(environment).encode())
        assert request.full_url.endswith("/branches/main")
        return io.BytesIO(b'{"protected":true}')

    monkeypatch.setattr(urllib.request, "urlopen", response)
    script = compile(
        workflow_python("authorization", filename), "dispatch authorization fixture", "exec"
    )
    if case == "valid":
        exec(script, {})
        assert output.read_text() == f"source_sha={sha}\n" + (
            "artifact_id=456\n" if filename == "deploy-api.yml" else ""
        )
    else:
        with pytest.raises(SystemExit):
            exec(script, {})
        assert not output.exists()


def test_required_container_gate_and_manual_api_deployment_contract() -> None:
    import ast

    import yaml

    ci = record(yaml.load((ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader))
    gate = record(record(ci["jobs"])["container_smoke"])
    assert "if" not in gate and gate["needs"] == "python"
    commands = "\n".join(str(record(step).get("run", "")) for step in sequence(gate["steps"]))
    for required in (
        "scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local",
        "E2E_USE_EXISTING_SERVER=1",
        "up -d --build --wait",
        "compose.local.yaml down",
    ):
        assert required in commands
    assert "test -f scripts/smoke.py" not in commands
    deployment = (ROOT / ".github/workflows/deploy-api.yml").read_text()
    document = record(yaml.load(deployment, Loader=yaml.BaseLoader))
    assert set(record(document["on"])) == {"workflow_dispatch"}
    assert set(record(document["permissions"]).values()) == {"read"}
    deploy = record(record(document["jobs"])["deploy"])
    assert record(deploy["environment"])["name"] == "api-production"
    assert "cancel-in-progress: false" in deployment
    for required in (
        "StrictHostKeyChecking=yes",
        "digest-mismatch: error",
        "verified = True",
        "--quiesced",
        "foreign",
        "previous['api']",
        "volume-subpath",
        "ingestion_quiesced",
    ):
        if required == "foreign":
            assert "foreign_key_check" in (ROOT / "scripts/backup.py").read_text()
        else:
            assert required in deployment
    assert deployment.index(
        "container(previous['api'], ['python','/ops/verify_backup.py'"
    ) < deployment.index("migrated = True")
    assert "--no-build" in deployment and "docker','build" not in deployment
    assert not any(
        unsafe in deployment
        for unsafe in ("StrictHostKeyChecking=no", "--privileged", "rsync", "curl |", "down -v")
    )
    for name in ("ci.yml", "deploy-web.yml", "deploy-api.yml"):
        value = record(
            yaml.load((ROOT / ".github/workflows" / name).read_text(), Loader=yaml.BaseLoader)
        )
        for job in record(value["jobs"]).values():
            for step in sequence(record(job)["steps"]):
                source = str(record(step).get("run", ""))
                for match in re.finditer(r"<<'(PY|PYCODE)'\n(.*?)\n\1(?:\n|$)", source, re.DOTALL):
                    tree = ast.parse(match[2], filename=name)
                    compile(tree, name, "exec")
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Assign) and any(
                            isinstance(target, ast.Name) and target.id == "remote"
                            for target in node.targets
                        ):
                            assert isinstance(node.value, ast.Constant) and isinstance(
                                node.value.value, str
                            )
                            compile(node.value.value, "pinned remote operator", "exec")
