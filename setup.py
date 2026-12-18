"""Подготовить локальные ключи и проверенные по SHA256 зависимости."""

import os, hashlib, secrets, subprocess, sys
from pathlib import Path

if not Path(".env").exists():
    with open(".env", "x") as out:
        for name in ["POSTGRES_PASSWORD", "ADMIN", "alice", "anton", "boris", "olga"]:
            print(name + "=" + secrets.token_hex(24), file=out)
    Path(".env").chmod(0o600)
Path("results").mkdir(exist_ok=True)
try:
    arch = subprocess.check_output(
        ["docker", "version", "--format", "{{.Server.Arch}}"], text=True
    ).strip()
except (FileNotFoundError, subprocess.CalledProcessError):
    sys.exit("Запустите Docker Desktop и дождитесь запуска движка.")
arch = os.environ.get("DOCKER_DEFAULT_PLATFORM", "").split("/")[-1] or arch
if arch not in {"amd64", "arm64"}:
    sys.exit("Нужна архитектура Docker amd64 или arm64, получено " + arch)
cpu = "aarch64" if arch == "arm64" else "x86_64"
lock = "requirements-arm64.txt" if arch == "arm64" else "requirements.txt"
print("Архитектура Docker —", arch, flush=True)
folder = Path("wheels") / arch
folder.mkdir(parents=True, exist_ok=True)
if not (folder / ".ready").exists():
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "download",
            "-r",
            lock,
            "--platform",
            f"manylinux2014_{cpu}",
            "--platform",
            f"manylinux_2_17_{cpu}",
            "--platform",
            f"manylinux_2_28_{cpu}",
            "--platform",
            f"manylinux_2_27_{cpu}",
            "--python-version",
            "312",
            "--implementation",
            "cp",
            "--abi",
            "cp312",
            "--only-binary=:all:",
            "--no-deps",
            "--require-hashes",
            "--extra-index-url",
            "https://abetlen.github.io/llama-cpp-python/whl/cpu",
            "-d",
            str(folder),
        ],
        check=True,
    )
    (folder / ".ready").touch()
if "--local" in sys.argv:
    path = Path("model.gguf")
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fL",
                "--retry",
                "3",
                "-o",
                "model.part",
                "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf",
            ],
            check=True,
        )
        Path("model.part").rename(path)
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
    ):
        sys.exit("Ошибка SHA256. Удалите повреждённый model.gguf и повторите запуск.")
