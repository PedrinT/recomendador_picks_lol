"""Atualização automática a partir do GitHub.

Baixa a versão mais recente do repositório e substitui os arquivos de código.
Nunca mexe nos seus dados: partidas coletadas, chave (.env) e lista de campeões.
"""
import io
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from config import BASE_DIR

REPO = "PedrinT/recomendador_picks_lol"
BRANCH = "main"
VERSION_FILE = BASE_DIR / ".versao"

# arquivos e pastas que são seus e nunca são substituídos
PROTECTED = {"dados", ".env", "meus_campeoes.txt", ".versao", ".git"}


def local_version() -> str | None:
    if VERSION_FILE.exists():
        return VERSION_FILE.read_text(encoding="utf-8").strip() or None
    return None


def remote_version() -> tuple[str, str]:
    """Devolve (sha do último commit, descrição).

    Usa o mesmo endereço que o git usa para clonar, que não tem o limite de
    60 consultas por hora da API do GitHub. A descrição do commit vem da API
    só se ela estiver disponível; se não, usa um texto genérico.
    """
    r = requests.get(f"https://github.com/{REPO}.git/info/refs",
                     params={"service": "git-upload-pack"}, timeout=15)
    r.raise_for_status()
    sha = None
    for line in r.text.splitlines():
        if line.rstrip().endswith(f"refs/heads/{BRANCH}"):
            sha = line.split()[0][-40:]
            break
    if not sha:
        raise RuntimeError("não encontrei a versão mais recente no GitHub")

    msg = "melhorias no app"
    try:
        api = requests.get(f"https://api.github.com/repos/{REPO}/commits/{sha}",
                           headers={"Accept": "application/vnd.github+json"}, timeout=8)
        if api.status_code == 200:
            msg = api.json()["commit"]["message"].split("\n")[0]
    except (requests.RequestException, ValueError, KeyError):
        pass
    return sha, msg


def check() -> tuple[bool, str, str]:
    """Devolve (tem_atualizacao, sha_remoto, descricao)."""
    sha, msg = remote_version()
    return sha != local_version(), sha, msg


def update(log=print) -> bool:
    """Baixa e instala a versão mais recente. Devolve True se algo foi atualizado."""
    has_update, sha, msg = check()
    if not has_update:
        log("Você já está na versão mais recente.")
        return False

    log(f"Baixando atualização: {msg}")
    r = requests.get(f"https://codeload.github.com/{REPO}/zip/{sha}", timeout=60)
    r.raise_for_status()

    old_req = (BASE_DIR / "requirements.txt").read_text(encoding="utf-8") \
        if (BASE_DIR / "requirements.txt").exists() else ""

    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        names = z.namelist()
        root = names[0].split("/")[0] + "/"
        count = 0
        for name in names:
            if name.endswith("/") or not name.startswith(root):
                continue
            rel = Path(name[len(root):])
            if not rel.parts or rel.parts[0] in PROTECTED:
                continue
            target = (BASE_DIR / rel).resolve()
            if BASE_DIR.resolve() not in target.parents:  # segurança: nada fora da pasta
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            count += 1

    log(f"{count} arquivos atualizados.")
    new_req = (BASE_DIR / "requirements.txt").read_text(encoding="utf-8")
    if new_req != old_req:
        log("Instalando novas dependências...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r",
                        str(BASE_DIR / "requirements.txt")], check=False)

    VERSION_FILE.write_text(sha, encoding="utf-8")
    log("Atualização concluída.")
    return True
