"""Запуск из терминала без Make, включая заполнение базы."""
from pathlib import Path
import subprocess
import sys
import os

os.chdir(Path(__file__).resolve().parent)
compose = ["docker", "compose", "--profile", "local"]
agent = compose + ["exec", "-T", "agent", "python"]

def run(*args):
    print("→", *args, flush=True)
    subprocess.run(args, check=True)

try:
    run(sys.executable, "tools/validate_data.py")
    run(sys.executable, "setup.py", "--local")
    run("docker", "build", "-t", "nimbus:1", ".")
    run(*compose, "up", "-d", "--no-build")
    run(*agent, "health.py")
    run(*agent, "rag.py")
    run(*agent, "health.py")
except subprocess.CalledProcessError as error:
    sys.exit(f"Ошибка на шаге {error.cmd}. Проверьте сообщение выше.")
except FileNotFoundError as error:
    sys.exit(f"Отсутствует программа {error.filename}")
