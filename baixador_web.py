"""
Âncora — baixador de vídeos e áudios (yt-dlp) em janela própria.

Para usar: instale o Âncora (Ancora-Setup.exe) e abra pelo atalho.
Para desenvolver: python baixador_web.py

Vídeos que exigem login: abra as configurações (engrenagem) e escolha o
navegador em que você já está logado (Firefox é o mais confiável).

Use apenas com conteúdo seu, com licença que permita download
(ex.: Creative Commons) ou com autorização do autor.
"""

import hashlib
import importlib.machinery
import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
import uuid
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8765
PASTA_PADRAO = os.path.join(os.path.expanduser("~"), "Downloads")
VERSAO = "1.0.0"
FROZEN = getattr(sys, "frozen", False)
# BASE_DIR: onde ficam os arquivos embutidos (logo, ffmpeg, deno). APP_DIR: pasta do programa.
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
LEGACY_CONFIG_PATH = os.path.join(APP_DIR, "baixador_config.json")
if os.name == "nt":
    _data_root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
elif sys.platform == "darwin":
    _data_root = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
else:
    _data_root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
APP_DATA_DIR = os.path.join(_data_root, "Ancora")
CONFIG_PATH = os.path.join(APP_DATA_DIR, "baixador_config.json")
HISTORY_PATH = os.path.join(APP_DATA_DIR, "baixador_historico.json")
LOGO_PATH = os.path.join(BASE_DIR, "ancora-logo.svg")
UPDATE_DIR = os.path.join(APP_DATA_DIR, "yt-dlp-lib")
MAX_HISTORICO = 100
MAX_BODY = 64 * 1024
NAVEGADORES = ["", "firefox", "edge", "chrome", "brave", "opera", "vivaldi", "chromium"]


def aviso_nativo(texto):
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, texto, "Âncora", 0x40)
            return
        except Exception:
            pass
    print(texto)


if os.name == "nt":
    # App sem console: impede que ffmpeg, deno etc. abram janelas pretas.
    _popen_init = subprocess.Popen.__init__

    def _popen_sem_janela(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x08000000
        _popen_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _popen_sem_janela


def _achar_local(nome):
    arquivo = nome + (".exe" if os.name == "nt" else "")
    for pasta in (os.path.join(BASE_DIR, "bin"), os.path.join(APP_DIR, "bin"), os.path.join(APP_DATA_DIR, "bin")):
        caminho = os.path.join(pasta, arquivo)
        if os.path.isfile(caminho):
            return caminho
    return None


def achar_exe(nome):
    return _achar_local(nome) or shutil.which(nome)


def _versao_tupla(texto):
    return tuple(int(n) for n in re.findall(r"\d+", texto or "")[:4])


def _ler(caminho):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


class _BuscaAtualizada:
    """Faz o yt-dlp baixado em APP_DATA_DIR ter prioridade sobre o embutido no .exe."""

    @staticmethod
    def find_spec(nome, caminho=None, alvo=None):
        if nome.split(".")[0] not in ("yt_dlp", "yt_dlp_ejs"):
            return None
        return importlib.machinery.PathFinder.find_spec(nome, [UPDATE_DIR] if caminho is None else caminho)


def preparar_atualizacao():
    if not FROZEN or not os.path.isdir(UPDATE_DIR):
        return
    baixada = _versao_tupla(_ler(os.path.join(UPDATE_DIR, "versao.txt")))
    embutida = _versao_tupla(_ler(os.path.join(BASE_DIR, "bin", "ytdlp_versao.txt")))
    if baixada > embutida:
        sys.meta_path.insert(0, _BuscaAtualizada)
    else:  # o app novo já traz uma versão igual ou mais recente
        shutil.rmtree(UPDATE_DIR, ignore_errors=True)


def _importar_ytdlp():
    try:
        return importlib.import_module("yt_dlp")
    except Exception:
        if _BuscaAtualizada not in sys.meta_path:
            raise
        # versão baixada com problema: descarta e usa a embutida
        sys.meta_path.remove(_BuscaAtualizada)
        shutil.rmtree(UPDATE_DIR, ignore_errors=True)
        for nome in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
            del sys.modules[nome]
        return importlib.import_module("yt_dlp")


preparar_atualizacao()
try:
    yt_dlp = _importar_ytdlp()
except Exception:
    aviso_nativo("Não encontrei o yt-dlp. Reinstale o Âncora (ou rode: pip install -U \"yt-dlp[default]\").")
    raise SystemExit(1)

mensagem_atualizacao = ""


def _json_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Ancora/" + VERSAO})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def _extrair_wheel(info, destino):
    for arq in info["urls"]:
        if arq.get("packagetype") == "bdist_wheel" and arq["filename"].endswith("py3-none-any.whl"):
            req = urllib.request.Request(arq["url"], headers={"User-Agent": "Ancora/" + VERSAO})
            with urllib.request.urlopen(req, timeout=60) as r:
                dados = r.read()
            if hashlib.sha256(dados).hexdigest() != arq["digests"]["sha256"]:
                raise ValueError("checksum inválido")
            with zipfile.ZipFile(io.BytesIO(dados)) as z:
                for nome in z.namelist():
                    if nome.startswith(("yt_dlp/", "yt_dlp_ejs/")) and ".." not in nome:
                        z.extract(nome, destino)
            return
    raise ValueError("wheel não encontrado")


def atualizar_ytdlp():
    """Roda em segundo plano. A versão nova passa a valer na próxima abertura do app."""
    global mensagem_atualizacao
    try:
        if not FROZEN:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp[default]"],
                               capture_output=True, text=True, timeout=300)
            if r.returncode:
                raise OSError(r.stderr[-200:])
            if "Successfully installed" in r.stdout:
                mensagem_atualizacao = "yt-dlp atualizado. Feche e abra o Âncora para usar a nova versão."
            return
        info = _json_url("https://pypi.org/pypi/yt-dlp/json")
        nova = info["info"]["version"]
        if _versao_tupla(nova) <= _versao_tupla(yt_dlp.version.__version__):
            return
        tmp = UPDATE_DIR + ".novo"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        _extrair_wheel(info, tmp)
        pin = next((re.search(r"==\s*([\w.]+)", p).group(1) for p in info["info"].get("requires_dist") or []
                    if p.lower().startswith("yt-dlp-ejs") and "==" in p), None)
        _extrair_wheel(_json_url("https://pypi.org/pypi/yt-dlp-ejs/%s/json" % pin if pin
                                 else "https://pypi.org/pypi/yt-dlp-ejs/json"), tmp)
        with open(os.path.join(tmp, "versao.txt"), "w", encoding="utf-8") as f:
            f.write(nova)
        shutil.rmtree(UPDATE_DIR, ignore_errors=True)
        os.replace(tmp, UPDATE_DIR)
        mensagem_atualizacao = "yt-dlp %s baixado. Feche e abra o Âncora para usar a nova versão." % nova
    except Exception:
        mensagem_atualizacao = "Não consegui atualizar o yt-dlp agora. Confira sua conexão."


jobs = {}  # id -> dict
lock = threading.Lock()
history_lock = threading.Lock()
fila_downloads = queue.Queue()
info_semaphore = threading.BoundedSemaphore(2)


def tem_ffmpeg():
    return achar_exe("ffmpeg") is not None


_runtime_js_cache = None


def runtime_js_opcoes():
    global _runtime_js_cache
    if _runtime_js_cache is not None:
        return _runtime_js_cache

    # Deno é o recomendado; Node precisa ser habilitado explicitamente no yt-dlp.
    for comando, runtime, minimo in (("deno", "deno", (2, 3, 0)), ("node", "node", (22, 0, 0))):
        executavel = achar_exe(comando)
        if not executavel:
            continue
        try:
            r = subprocess.run([executavel, "--version"], capture_output=True, text=True, timeout=3)
            versao = re.search(r"(\d+)\.(\d+)\.(\d+)", r.stdout + r.stderr)
            if r.returncode == 0 and versao:
                numero = tuple(int(n) for n in versao.groups())
                if numero >= minimo:
                    _runtime_js_cache = {runtime: {"path": executavel}}
                    return _runtime_js_cache
        except (OSError, subprocess.SubprocessError):
            continue
    _runtime_js_cache = {}
    return _runtime_js_cache


def tem_runtime_js():
    return bool(runtime_js_opcoes())


ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\[[0-9;]{1,5}m")


def sem_cor(texto):
    return ANSI.sub("", texto)


# ---------------------------------------------------------------- configuração
config = {
    "folder": PASTA_PADRAO,
    "browser": "",
    "cookiefile": "",
    "quality": "720",
    "mode": "video",
    "playlist": False,
    "auto_update": False,
}


def carregar_config():
    try:
        caminho = CONFIG_PATH if os.path.isfile(CONFIG_PATH) else LEGACY_CONFIG_PATH
        with open(caminho, "r", encoding="utf-8") as f:
            salvo = json.load(f)
        atualizar_config(salvo, salvar=caminho == LEGACY_CONFIG_PATH)
    except Exception:
        pass


def atualizar_config(novo, salvar=True):
    with lock:
        if isinstance(novo.get("folder"), str) and novo["folder"].strip():
            config["folder"] = os.path.abspath(os.path.expanduser(novo["folder"].strip().strip('"')))
        if novo.get("browser") in NAVEGADORES:
            config["browser"] = novo["browser"]
        if isinstance(novo.get("cookiefile"), str):
            config["cookiefile"] = novo["cookiefile"].strip().strip('"')
        if isinstance(novo.get("quality"), str) and novo["quality"] in ("360", "480", "720", "1080", "1440", "2160", "0"):
            config["quality"] = novo["quality"]
        if novo.get("mode") in ("video", "audio"):
            config["mode"] = novo["mode"]
        if isinstance(novo.get("playlist"), bool):
            config["playlist"] = novo["playlist"]
        if isinstance(novo.get("auto_update"), bool):
            config["auto_update"] = novo["auto_update"]
        if salvar:
            try:
                os.makedirs(APP_DATA_DIR, exist_ok=True)
                with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                    json.dump(config, f, ensure_ascii=False, indent=2)
            except OSError:
                pass


# ---------------------------------------------------------------- yt-dlp
def espaco_livre(pasta):
    """Bytes livres no disco da pasta (usa a pasta mais próxima que já existe)."""
    p = os.path.abspath(pasta)
    while not os.path.exists(p):
        pai = os.path.dirname(p)
        if pai == p:
            break
        p = pai
    return shutil.disk_usage(p).free


def sem_espaco(msg):
    m = msg.lower()
    return "no space left" in m or "errno 28" in m


class Cancelado(Exception):
    pass


def opcoes_base(browser, cookiefile, playlist):
    o = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": not playlist}
    ff_local = _achar_local("ffmpeg")
    if ff_local:
        o["ffmpeg_location"] = os.path.dirname(ff_local)
    runtimes = runtime_js_opcoes()
    if runtimes:
        o["js_runtimes"] = runtimes
    if cookiefile and os.path.isfile(cookiefile):
        o["cookiefile"] = cookiefile
    elif browser:
        o["cookiesfrombrowser"] = (browser,)
    return o


def opcoes_download(job, alt=False):
    """alt=True: plano B quando a conversão/junção do ffmpeg falha (MKV ou M4A sem converter)."""
    opts = opcoes_base(job["browser"], job["cookiefile"], job["playlist"])
    opts["outtmpl"] = os.path.join(job["folder"], "%(title)s.%(ext)s")
    ff = tem_ffmpeg()
    if job["audio"]:
        if alt or not ff:
            opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        else:
            opts["format"] = "bestaudio/best"
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]
    else:
        h = job["quality"]
        filtro = "" if h == "0" else f"[height<={h}]"
        if ff:
            # /b no fim: se não existir nada na qualidade pedida, baixa a melhor disponível
            # em vez de falhar com "requested format is not available"
            opts["format"] = "bv*+ba/b" if not filtro else f"bv*{filtro}+ba/b{filtro}/b"
            opts["merge_output_format"] = "mkv" if alt else "mp4"
            if not alt and h in ("360", "480", "720", "1080"):
                # H.264 + AAC: combinação mais compatível com MP4
                opts["format_sort"] = ["vcodec:h264", "res", "acodec:m4a"]
        else:
            opts["format"] = "b" if not filtro else f"b{filtro}/b"
    return opts


def falha_conversao(msg):
    m = msg.lower()
    if sem_espaco(msg):
        return False
    if "ffmpeg" in m and ("not found" in m or "not installed" in m):
        return False
    return any(k in m for k in ("conversion failed", "postprocessing", "ffmpeg", "merge"))


def amigavel(msg):
    """Traduz erros comuns do yt-dlp. Retorna (texto, precisa_login)."""
    msg = sem_cor(msg)
    m = msg.lower()
    if sem_espaco(msg):
        return ("Acabou o espaço no disco. Apague os arquivos incompletos desta tentativa, esvazie a "
                "Lixeira (arquivos apagados só liberam espaço depois disso) e, se puder, escolha outra "
                "pasta em um disco com mais espaço ou uma qualidade menor.", False)
    if "requested format is not available" in m:
        return ("O site não liberou nenhum formato compatível. Verifique se há um runtime JavaScript "
                "compatível (Deno ou Node.js 22+) e se o yt-dlp está atualizado. "
                "Ative a atualização do yt-dlp nas configurações e reabra o Âncora. "
                "Se ainda assim falhar, escolha \"Melhor qualidade\".", False)
    if "sign in to confirm" in m or "not a bot" in m:
        return ("O YouTube pediu confirmação de que você não é um robô. "
                "Abra a seção Login e escolha o navegador em que você está logado.", True)
    if "confirm your age" in m or "age-restricted" in m or "age restricted" in m:
        return ("Este vídeo tem restrição de idade. Faça login no navegador, "
                "depois escolha-o na seção Login.", True)
    if "private video" in m:
        return ("Este vídeo é privado. Só funciona se a conta logada no navegador "
                "escolhido tiver acesso a ele.", True)
    if "members-only" in m or "join this channel" in m or "members only" in m:
        return ("Vídeo exclusivo para membros do canal. Só funciona se a conta logada "
                "no navegador escolhido for membro.", True)
    if "cookie" in m and ("could not" in m or "failed" in m or "unable" in m or "decrypt" in m or "permission" in m):
        return ("Não consegui ler os cookies do navegador. Feche o navegador por completo e tente "
                "de novo, ou use o Firefox (mais confiável).", True)
    if "video unavailable" in m or "video is unavailable" in m or "video is not available" in m:
        return ("Vídeo indisponível (removido, bloqueado na sua região ou privado).", False)
    if "unsupported url" in m:
        return ("Link não reconhecido. Confira se copiou o endereço completo.", False)
    if "conversion failed" in m or "postprocessing" in m:
        return ("O ffmpeg não conseguiu juntar/converter o arquivo, nem no formato alternativo. "
                "Provável ffmpeg desatualizado ou com defeito. Se acontecer de novo, "
                "reinstale o Âncora.", False)
    if "ffmpeg" in m:
        return ("O ffmpeg incluído no Âncora não foi encontrado. Reinstale o aplicativo.", False)
    if "urlopen error" in m or "getaddrinfo" in m or "timed out" in m:
        return ("Sem conexão com a internet.", False)
    return (msg.replace("ERROR: ", "")[:300], False)


def executar(job_id):
    with lock:
        job = jobs.get(job_id)
    if not job:
        return

    def hook(d):
        if job.get("cancel"):
            raise Cancelado()
        with lock:
            info = d.get("info_dict") or {}
            if info.get("title"):
                job["title"] = info["title"]
            if info.get("thumbnail") and not job["thumb"]:
                job["thumb"] = info["thumbnail"]
            if info.get("playlist_index") and info.get("n_entries"):
                job["item"] = f"{info['playlist_index']}/{info['n_entries']}"
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    job["progress"] = round(d["downloaded_bytes"] / total * 100, 1)
                job["speed"] = (d.get("_speed_str") or "").strip()
                job["eta"] = (d.get("_eta_str") or "").strip()
                job["status"] = "baixando"
            elif d["status"] == "finished":
                job["progress"] = 100
                job["speed"] = ""
                job["eta"] = ""
                job["status"] = "processando"

    def rodar(alt):
        opts = opcoes_download(job, alt=alt)
        opts["progress_hooks"] = [hook]
        def hook_pos_processamento(d):
            if job.get("cancel"):
                raise Cancelado()
        opts["postprocessor_hooks"] = [hook_pos_processamento]
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([job["url"]])

    try:
        os.makedirs(job["folder"], exist_ok=True)
        # espaço mínimo estimado (o ffmpeg precisa de espaço extra para juntar vídeo + áudio)
        mb = 150 if job["audio"] else {"360": 300, "480": 400, "720": 700, "1080": 1500}.get(job["quality"], 3000)
        if espaco_livre(job["folder"]) < mb * 1024 * 1024:
            raise OSError(28, "No space left on device")
        try:
            rodar(False)
        except Exception as e1:
            if job.get("cancel"):
                raise
            if espaco_livre(job["folder"]) < 1024 * 1024 * 1024:
                raise OSError(28, "No space left on device") from e1
            if not falha_conversao(str(e1)):
                raise
            # Plano B: a conversão falhou, tenta de novo em formato mais permissivo
            with lock:
                job["status"] = "baixando"
                job["progress"] = 0
                job["aviso"] = "a conversão falhou, tentando formato alternativo"
            rodar(True)
            with lock:
                job["aviso"] = ("salvo como " + ("M4A" if job["audio"] else "MKV") +
                                ", porque o ffmpeg não conseguiu converter")
        with lock:
            job["status"] = "concluído"
            job["progress"] = 100
            job["speed"] = ""
            job["eta"] = ""
    except Exception as e:
        with lock:
            if job.get("cancel"):
                job["status"] = "cancelado"
            else:
                texto, login = amigavel(str(e))
                if sem_espaco(str(e)):
                    try:
                        texto += f" Espaço livre agora: {espaco_livre(job['folder']) / 1024 ** 3:.1f} GB."
                    except Exception:
                        pass
                job["status"] = "erro"
                job["error"] = texto
                job["login"] = login
                job["aviso"] = ""
            job["speed"] = ""
            job["eta"] = ""
    salvar_historico()


def worker_downloads():
    while True:
        job_id = fila_downloads.get()
        try:
            with lock:
                job = jobs.get(job_id)
                if job and job.get("cancel"):
                    job["status"] = "cancelado"
                elif job:
                    job["status"] = "baixando"
            salvar_historico()
            if job and not job.get("cancel"):
                executar(job_id)
            elif job:
                salvar_historico()
        finally:
            fila_downloads.task_done()


def salvar_historico():
    with history_lock:
        with lock:
            ativos = [(i, dict(j)) for i, j in jobs.items()
                      if j.get("status") in ("na fila", "baixando", "processando")]
            finalizados = [(i, dict(j)) for i, j in jobs.items()
                           if j.get("status") in ("concluído", "erro", "cancelado")][-MAX_HISTORICO:]
            snapshot = ativos + finalizados
        tmp = HISTORY_PATH + ".tmp"
        try:
            os.makedirs(APP_DATA_DIR, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, ensure_ascii=False, indent=2)
            os.replace(tmp, HISTORY_PATH)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass


def carregar_historico():
    try:
        caminho = HISTORY_PATH if os.path.isfile(HISTORY_PATH) else os.path.join(
            APP_DIR, "baixador_historico.json"
        )
        with open(caminho, "r", encoding="utf-8") as f:
            itens = json.load(f)
        if not isinstance(itens, list):
            return
        with lock:
            for item in itens:
                if (isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
                        and isinstance(item[1], dict)):
                    job_id, job = item
                    if job.get("status") not in ("concluído", "erro", "cancelado"):
                        job["status"] = "erro"
                        job["error"] = "O programa foi fechado antes de o download terminar."
                    job["cancel"] = False
                    jobs[job_id] = job
    except (OSError, ValueError, TypeError):
        pass
    salvar_historico()


def buscar_info(url, playlist):
    opts = opcoes_base(config["browser"], config["cookiefile"], playlist)
    opts["skip_download"] = True
    opts["extract_flat"] = "in_playlist"
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    thumb = info.get("thumbnail") or ""
    if not thumb and info.get("thumbnails"):
        thumb = info["thumbnails"][-1].get("url", "")
    eh_playlist = info.get("_type") == "playlist"
    return {
        "title": info.get("title") or "",
        "thumb": thumb,
        "uploader": info.get("uploader") or info.get("channel") or "",
        "duration": info.get("duration") or 0,
        "playlist": eh_playlist,
        "count": len(info.get("entries") or []) if eh_playlist else 0,
    }


def abrir_pasta(caminho):
    os.makedirs(caminho, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(caminho)  # Windows
    elif sys.platform == "darwin":
        subprocess.Popen(["open", caminho])
    else:
        subprocess.Popen(["xdg-open", caminho])


# ---------------------------------------------------------------- página
PAGINA = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<link rel="icon" type="image/svg+xml" href="/ancora-logo.svg">
<title>Âncora — Baixador</title>
<style>
  :root {
    --bg:#141414; --s1:#1f1f1f; --s2:#2b2b2b; --s3:#404040;
    --txt:#fff; --mut:#9b9b9b; --line:rgba(255,255,255,.12);
    --pri:#e50914; --pri2:#f6121d; --ok:#46d369; --err:#ff6b6b; --warn:#f5b84b;
    --ease:cubic-bezier(.22,.8,.24,1);
  }
  * { box-sizing:border-box; }
  html { color-scheme:dark; }
  [hidden] { display:none !important; }
  body { margin:0; background:var(--bg); color:var(--txt); min-height:100vh;
    font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,sans-serif; -webkit-font-smoothing:antialiased; }
  @keyframes entrar { from { opacity:0; transform:translateY(12px); } to { opacity:1; transform:none; } }
  @keyframes saindo { to { opacity:0; transform:translateX(28px); } }
  @keyframes pulso  { 0%,100% { opacity:1; } 50% { opacity:.3; } }
  @keyframes brilho { from { transform:translateX(-100%); } to { transform:translateX(100%); } }

  /* ---------- topo ---------- */
  .topo-app { position:sticky; top:0; z-index:5; display:flex; align-items:center; justify-content:space-between;
    padding:16px 4vw; background:linear-gradient(180deg, rgba(20,20,20,.95), rgba(20,20,20,0)); }
  .marca { display:flex; align-items:center; gap:10px; font-size:1.4rem; font-weight:800; letter-spacing:-.03em; }
  .marca img { width:36px; height:36px; display:block; }
  .icone { background:transparent; width:42px; height:42px; border-radius:50%; display:grid; place-items:center; color:var(--txt); }
  .icone:hover { background:rgba(255,255,255,.12); }

  main { max-width:860px; margin:0 auto; padding:0 20px 80px; }

  /* ---------- início ---------- */
  .hero { text-align:center; padding:8vh 0 34px; animation:entrar .8s var(--ease) both; }
  .hero h1 { margin:0; font-size:clamp(1.9rem,5vw,3.2rem); font-weight:800; letter-spacing:-.035em; line-height:1.1; }
  .hero p { margin:12px 0 0; color:var(--mut); font-size:1.05rem; }

  .campo { display:flex; gap:10px; align-items:center; margin-top:30px; padding:8px 8px 8px 20px;
    background:var(--s1); border:1px solid var(--line); border-radius:8px; transition:border-color .3s, background .3s; }
  .campo:focus-within { border-color:#fff; background:#242424; }
  .campo input { flex:1; min-width:0; background:transparent; border:0; outline:0; color:var(--txt); font:inherit; font-size:1.1rem; padding:10px 0; }
  .campo input::placeholder { color:#6f6f6f; }
  .campo .ghost { padding:10px 14px; }

  .simples, select { width:100%; padding:12px 14px; background:var(--s2); border:1px solid transparent; border-radius:6px;
    color:var(--txt); font:inherit; outline:none; transition:border-color .25s, background .25s; }
  .simples:hover, select:hover { background:var(--s3); }
  .simples:focus, select:focus { border-color:#fff; }
  select { appearance:none; -webkit-appearance:none; padding-right:38px; cursor:pointer;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1.5l5 5 5-5' fill='none' stroke='%239b9b9b' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
    background-repeat:no-repeat; background-position:right 14px center; }
  select option { background:#1f1f1f; color:#fff; }

  button { font:inherit; cursor:pointer; border:0; color:inherit; transition:transform .2s var(--ease), background .25s, opacity .25s; }
  button:active { transform:scale(.97); }
  button:focus-visible, input:focus-visible + label, summary:focus-visible { outline:2px solid #fff; outline-offset:3px; }
  .pri { background:var(--pri); color:#fff; font-weight:700; padding:12px 28px; border-radius:6px; font-size:1rem; }
  .pri:hover { background:var(--pri2); }
  .pri:disabled { opacity:.5; cursor:default; }
  .ghost { background:rgba(109,109,110,.4); padding:10px 16px; border-radius:6px; font-weight:600; white-space:nowrap; }
  .ghost:hover { background:rgba(109,109,110,.7); }
  .mini { padding:6px 12px; font-size:.82rem; }

  /* ---------- prévia e avisos ---------- */
  .prev { display:flex; gap:16px; align-items:center; text-align:left; margin-top:16px; padding:12px; background:var(--s1); border-radius:8px; animation:entrar .45s var(--ease) both; }
  .th { width:160px; height:90px; object-fit:cover; border-radius:4px; background:var(--s3); flex:none; opacity:0; transition:opacity .5s; }
  .th.ok { opacity:1; }
  .th:not([src]) { display:none; }
  .prev .t { font-weight:700; word-break:break-word; }
  .prev .m { color:var(--mut); font-size:.88rem; margin-top:2px; }
  .aviso { margin-top:14px; padding:12px 14px; border-radius:6px; font-size:.88rem; text-align:left; animation:entrar .4s var(--ease) both; }
  .aviso.err { background:rgba(255,107,107,.1); color:#ff9a9a; }
  .aviso.warn { background:rgba(245,184,75,.1); color:#f5cf86; }

  /* ---------- opções ---------- */
  .opts { display:flex; flex-wrap:wrap; gap:14px 22px; align-items:center; justify-content:center; margin-top:22px; }
  .seg { position:relative; display:grid; grid-template-columns:1fr 1fr; background:var(--s2); border-radius:6px; padding:3px; }
  .seg::before { content:""; position:absolute; top:3px; bottom:3px; left:3px; width:calc(50% - 3px); border-radius:4px; background:var(--pri); transition:transform .4s var(--ease); }
  .seg:has(#m-audio:checked)::before { transform:translateX(100%); }
  .seg input { position:absolute; opacity:0; pointer-events:none; }
  .seg label { position:relative; z-index:1; text-align:center; padding:8px 22px; border-radius:4px; cursor:pointer; color:var(--mut); font-weight:600; white-space:nowrap; transition:color .3s; }
  .seg input:checked + label { color:#fff; }
  #qwrap { min-width:160px; animation:entrar .35s var(--ease) both; }
  .tog { display:flex; align-items:center; gap:12px; cursor:pointer; user-select:none; font-weight:500; }
  .tog input { appearance:none; -webkit-appearance:none; width:40px; height:22px; border-radius:99px; background:var(--s3); position:relative; cursor:pointer; transition:background .3s var(--ease); flex:none; margin:0; }
  .tog input::after { content:""; position:absolute; top:3px; left:3px; width:16px; height:16px; border-radius:50%; background:#fff; transition:transform .35s var(--ease); }
  .tog input:checked { background:var(--pri); }
  .tog input:checked::after { transform:translateX(18px); }
  .tog input:focus-visible { outline:2px solid #fff; outline-offset:3px; }

  /* ---------- downloads ---------- */
  .lista-topo { display:flex; justify-content:space-between; align-items:center; margin:46px 0 12px; }
  h2 { font-size:1.3rem; font-weight:700; margin:0; letter-spacing:-.01em; }
  .vazio { color:#6f6f6f; padding:28px 0; text-align:center; }
  .job { display:flex; gap:16px; padding:12px; margin-bottom:10px; background:var(--s1); border-radius:8px; animation:entrar .45s var(--ease) both; transition:background .25s; }
  .job:hover { background:var(--s2); }
  .job.saindo { animation:saindo .3s var(--ease) forwards; }
  .corpo { flex:1; min-width:0; display:flex; flex-direction:column; justify-content:center; }
  .titulo { font-weight:700; word-break:break-word; }
  .meta { display:flex; align-items:center; gap:8px; flex-wrap:wrap; font-size:.85rem; color:var(--mut); margin-top:3px; }
  .meta .txt { word-break:break-word; }
  .dot { width:8px; height:8px; border-radius:50%; background:var(--mut); flex:none; }
  .job[data-status="baixando"] .dot, .job[data-status="processando"] .dot { background:var(--pri); animation:pulso 1.3s infinite; }
  .job[data-status="concluído"] .dot { background:var(--ok); }
  .job[data-status="concluído"] .st { color:var(--ok); font-weight:600; }
  .job[data-status="erro"] .dot, .job[data-status="cancelado"] .dot { background:var(--err); }
  .job[data-status="erro"] .meta { color:#ff9a9a; }
  .barra { height:3px; background:var(--s3); border-radius:99px; overflow:hidden; margin-top:12px; }
  .barra > span { position:relative; display:block; height:100%; width:0; background:var(--pri); transition:width .8s var(--ease), background .4s; overflow:hidden; }
  .job[data-status="baixando"] .barra > span::after, .job[data-status="processando"] .barra > span::after { content:""; position:absolute; inset:0; background:linear-gradient(90deg, transparent, rgba(255,255,255,.4), transparent); animation:brilho 1.6s infinite; }
  .job[data-status="concluído"] .barra > span { background:var(--ok); }
  .job[data-status="erro"] .barra > span, .job[data-status="cancelado"] .barra > span { background:var(--err); }
  .acoes { display:flex; gap:8px; margin-top:12px; }
  .acoes:not(:has(button:not([hidden]))) { display:none; }

  /* ---------- configurações (gaveta) ---------- */
  .veu { position:fixed; inset:0; z-index:9; background:rgba(0,0,0,.65); opacity:0; visibility:hidden; transition:opacity .35s, visibility 0s .35s; }
  .veu.aberto { opacity:1; visibility:visible; transition:opacity .35s; }
  .gaveta { position:fixed; top:0; right:0; bottom:0; z-index:10; width:min(420px,92vw); background:#181818; border-left:1px solid var(--line);
    padding:22px 24px; overflow-y:auto; transform:translateX(100%); visibility:hidden; transition:transform .45s var(--ease), visibility 0s .45s; }
  .gaveta.aberta { transform:none; visibility:visible; transition:transform .45s var(--ease); }
  .gaveta-topo { display:flex; justify-content:space-between; align-items:center; margin-bottom:26px; }
  .bloco { margin-bottom:28px; }
  .rot { display:block; font-weight:600; margin-bottom:8px; }
  .dica { color:var(--mut); font-size:.85rem; margin:8px 0 0; }
  .linha { display:flex; gap:10px; }
  .linha > input { flex:1; min-width:0; }
  .toggle { width:100%; display:flex; align-items:center; justify-content:space-between; background:transparent; padding:0; font-weight:600; text-align:left; }
  .toggle:active { transform:none; }
  .toggle svg { color:var(--mut); transition:transform .45s var(--ease); flex:none; }
  .toggle[aria-expanded="true"] svg { transform:rotate(180deg); }
  .colapsa { display:grid; grid-template-rows:0fr; opacity:0; visibility:hidden; transition:grid-template-rows .45s var(--ease), opacity .35s, visibility 0s .45s; }
  .colapsa.aberto { grid-template-rows:1fr; opacity:1; visibility:visible; transition:grid-template-rows .45s var(--ease), opacity .45s .05s, visibility 0s; }
  .colapsa > div { overflow:hidden; }
  .login-corpo { padding-top:14px; display:grid; gap:16px; }
  .login-wrap.destaque { outline:2px solid var(--pri); outline-offset:10px; border-radius:6px; }

  @media (max-width:560px) { .th { width:104px; height:58px; } .campo { padding-left:14px; } .pri { padding:12px 18px; } }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation:none !important; transition:none !important; } }
</style>
</head>
<body>
<header class="topo-app">
  <div class="marca"><img src="/ancora-logo.svg" alt=""><span>Âncora</span></div>
  <button class="icone" id="cfg" aria-label="Configurações" aria-controls="gaveta" aria-expanded="false">
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h0a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5h0a1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v0a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>
  </button>
</header>

<main>
  <section class="hero">
    <h1>O que você quer baixar?</h1>
    <p>Cole o link de um vídeo ou playlist.</p>

    <div class="campo">
      <input type="text" id="url" placeholder="https://" autocomplete="off" autofocus>
      <button class="ghost" id="colar" type="button">Colar</button>
      <button class="pri" id="go">Baixar</button>
    </div>

    <div class="prev" id="prev" hidden>
      <img class="th" id="pthumb" alt="" referrerpolicy="no-referrer">
      <div>
        <div class="t" id="ptitle"></div>
        <div class="m" id="pmeta"></div>
      </div>
    </div>
    <div class="aviso err" id="perro" hidden></div>

    <div class="opts">
      <div class="seg" role="radiogroup" aria-label="Formato">
        <input type="radio" name="mode" id="m-video" value="video" checked><label for="m-video">Vídeo</label>
        <input type="radio" name="mode" id="m-audio" value="audio"><label for="m-audio">Só áudio</label>
      </div>
      <div id="qwrap">
        <select id="q" aria-label="Qualidade">
          <option value="360">360p</option>
          <option value="480">480p</option>
          <option value="720">720p</option>
          <option value="1080">1080p</option>
          <option value="1440">1440p</option>
          <option value="2160">4K</option>
          <option value="0">Melhor qualidade</option>
        </select>
      </div>
      <label class="tog"><input type="checkbox" id="playlist"> Playlist inteira</label>
    </div>

    <div class="aviso warn" id="jsaviso" hidden>
      Falta o Deno (recomendado) ou o Node.js 22+. Sem eles, o YouTube pode não funcionar.
    </div>
    <div class="aviso warn" id="ffaviso" hidden>
      Falta o ffmpeg. Sem ele, MP3 e qualidades altas ficam limitados.
    </div>
    <div class="aviso warn" id="updateaviso" hidden></div>
  </section>

  <section>
    <div class="lista-topo">
      <h2>Downloads</h2>
      <button class="ghost mini" id="limpar">Limpar concluídos</button>
    </div>
    <div class="vazio" id="vazio">Seus downloads aparecem aqui.</div>
    <div id="lista"></div>
  </section>
</main>

<div class="veu" id="veu"></div>
<aside class="gaveta" id="gaveta" aria-label="Configurações">
  <div class="gaveta-topo">
    <h2>Configurações</h2>
    <button class="icone" id="fechar" aria-label="Fechar">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
    </button>
  </div>

  <div class="bloco">
    <label class="rot" for="folder">Salvar em</label>
    <div class="linha">
      <input type="text" class="simples" id="folder">
      <button class="ghost" id="procurar" hidden>Procurar</button>
      <button class="ghost" id="abrir">Abrir</button>
    </div>
  </div>

  <div class="bloco login-wrap" id="loginwrap">
    <button class="toggle" id="logintoggle" aria-expanded="false" aria-controls="loginbox">
      <span>Vídeos que pedem login</span>
      <svg width="14" height="9" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </button>
    <div class="colapsa" id="loginbox">
      <div>
        <div class="login-corpo">
          <p class="dica">Escolha o navegador em que você já está logado. O Âncora usa a sessão dele e não guarda sua senha. Se der erro no Chrome ou no Edge, feche o navegador ou use o Firefox.</p>
          <div>
            <label class="rot" for="browser">Navegador</label>
            <select id="browser">
              <option value="">Nenhum</option>
              <option value="firefox">Firefox</option>
              <option value="edge">Microsoft Edge</option>
              <option value="chrome">Google Chrome</option>
              <option value="brave">Brave</option>
              <option value="opera">Opera</option>
              <option value="vivaldi">Vivaldi</option>
              <option value="chromium">Chromium</option>
            </select>
          </div>
          <div>
            <label class="rot" for="cookiefile">Arquivo cookies.txt (avançado)</label>
            <input type="text" class="simples" id="cookiefile" placeholder="Caminho do arquivo">
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="bloco">
    <label class="tog"><input type="checkbox" id="auto_update"> Atualizar o yt-dlp ao abrir</label>
    <p class="dica">Procura uma versão nova em segundo plano e usa na próxima vez que o Âncora abrir. Recomendado se o YouTube parar de funcionar.</p>
  </div>
</aside>

<script>
const $ = id => document.getElementById(id);
const post = (u, b) => fetch(u, {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b || {})
}).then(r => r.json());

let carregado = false;
let previa = null;      // dados da prévia atual
let seq = 0;            // evita respostas antigas
let timer = null;

function modo() { return document.querySelector('input[name=mode]:checked').value; }
function cfg() {
  return {
    folder: $('folder').value.trim(), browser: $('browser').value, cookiefile: $('cookiefile').value.trim(),
    quality: $('q').value, mode: modo(), playlist: $('playlist').checked,
    auto_update: $('auto_update').checked
  };
}
function salvar() { if (carregado) post('/api/config', cfg()); }
function ajustaModo() { $('qwrap').hidden = modo() === 'audio'; }

function fmtDur(s) {
  s = Math.round(s || 0); if (!s) return '';
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  const p = n => String(n).padStart(2, '0');
  return h ? h + ':' + p(m) + ':' + p(x) : m + ':' + p(x);
}

// ---- login (painel que abre e fecha)
function loginAberto(v) {
  $('loginbox').classList.toggle('aberto', v);
  $('logintoggle').setAttribute('aria-expanded', v ? 'true' : 'false');
}
function pedeLogin() {
  gaveta(true); loginAberto(true);
  const w = $('loginwrap');
  w.classList.remove('destaque'); void w.offsetWidth; w.classList.add('destaque');
  setTimeout(() => w.classList.remove('destaque'), 3000);
  setTimeout(() => w.scrollIntoView({behavior: 'smooth', block: 'center'}), 120);
}
$('logintoggle').addEventListener('click', () => loginAberto(!$('loginbox').classList.contains('aberto')));

// ---- imagens com fade-in
function comFade(img, src) {
  if (!src) { img.classList.remove('ok'); img.removeAttribute('src'); return; }
  if (img.getAttribute('src') === src) return;
  img.classList.remove('ok');
  img.onload = () => img.classList.add('ok');
  img.onerror = () => { img.removeAttribute('src'); img.classList.remove('ok'); };
  img.src = src;
}

function limpaPrevia() {
  previa = null;
  $('prev').hidden = true;
  $('perro').hidden = true;
}

async function buscarPrevia() {
  const url = $('url').value.trim();
  const minha = ++seq;
  limpaPrevia();
  if (!/^https?:\\/\\//i.test(url)) return;
  try {
    const r = await fetch('/api/info?url=' + encodeURIComponent(url) + '&playlist=' + ($('playlist').checked ? 1 : 0));
    const d = await r.json();
    if (minha !== seq) return;
    if (d.erro) {
      $('perro').textContent = d.erro;
      $('perro').hidden = false;
      if (d.login) pedeLogin();
      return;
    }
    previa = d;
    $('ptitle').textContent = d.title || url;
    const partes = [];
    if (d.playlist) partes.push('Playlist' + (d.count ? ' · ' + d.count + ' vídeos' : ''));
    if (d.uploader) partes.push(d.uploader);
    if (d.duration) partes.push(fmtDur(d.duration));
    $('pmeta').textContent = partes.join(' · ');
    comFade($('pthumb'), d.thumb);
    $('prev').hidden = false;
  } catch (e) { /* servidor fechado */ }
}

function agendaPrevia() { clearTimeout(timer); timer = setTimeout(buscarPrevia, 500); }

async function baixar() {
  const url = $('url').value.trim();
  if (!url) return;
  $('go').disabled = true;
  try {
    const c = cfg();
    const r = await post('/api/download', {
      url, quality: c.quality, audio: c.mode === 'audio', playlist: c.playlist, folder: c.folder,
      title: previa ? previa.title : '', thumb: previa ? previa.thumb : ''
    });
    if (r.erro) { $('perro').textContent = r.erro; $('perro').hidden = false; return; }
    $('url').value = '';
    seq++; limpaPrevia();
    estado();
  } finally {
    $('go').disabled = false;
    $('url').focus();
  }
}

// ---- lista de downloads (atualiza no lugar, sem recriar tudo)
const els = {};
const ATIVOS = ['na fila', 'baixando', 'processando'];

function mk(tag, cls) { const e = document.createElement(tag); if (cls) e.className = cls; return e; }

function criar(j) {
  const el = mk('div', 'job');
  const img = mk('img', 'th'); img.alt = ''; img.referrerPolicy = 'no-referrer';
  const corpo = mk('div', 'corpo');
  const t = mk('div', 'titulo'), m = mk('div', 'meta');
  const b = mk('div', 'barra'), s = mk('span'); b.appendChild(s);
  const ac = mk('div', 'acoes');
  const bc = mk('button', 'ghost mini'); bc.textContent = 'Cancelar';
  const bo = mk('button', 'ghost mini'); bo.textContent = 'Abrir pasta';
  bc.onclick = () => post('/api/cancel', {id: j.id});
  bo.onclick = () => post('/api/open', {id: j.id});
  ac.append(bc, bo);
  corpo.append(t, m, b, ac);
  el.append(img, corpo);
  el._r = {img, t, m, s, bc, bo};
  return el;
}

function atualizar(el, j) {
  const r = el._r;
  el.dataset.status = j.status;
  r.t.textContent = j.title || j.url;
  comFade(r.img, j.thumb);
  r.s.style.width = (j.progress || 0) + '%';

  r.m.textContent = '';
  r.m.appendChild(mk('span', 'dot'));
  const st = mk('span', 'st');
  let txt = j.status.charAt(0).toUpperCase() + j.status.slice(1);
  if (j.status === 'baixando') txt += ' ' + j.progress + '%';
  st.textContent = txt;
  r.m.appendChild(st);
  const extra = [];
  if (j.item) extra.push('item ' + j.item);
  if (j.aviso) extra.push(j.aviso);
  if (j.speed) extra.push(j.speed);
  if (j.eta) extra.push('faltam ' + j.eta);
  if (j.status === 'erro' && j.error) extra.push(j.error);
  if (extra.length) {
    const x = mk('span', 'txt');
    x.textContent = (j.status === 'erro' ? '' : '· ') + extra.join(' · ');
    r.m.appendChild(x);
  }

  r.bc.hidden = !ATIVOS.includes(j.status);
  r.bo.hidden = j.status !== 'concluído';
}

function desenhar(lista) {
  $('vazio').hidden = lista.length > 0;
  const ids = new Set(lista.map(j => j.id));
  Object.keys(els).forEach(id => {
    if (!ids.has(id)) {
      const el = els[id];
      delete els[id];
      el.classList.add('saindo');
      setTimeout(() => el.remove(), 350);
    }
  });
  lista.forEach(j => {
    let el = els[j.id];
    if (!el) { el = criar(j); els[j.id] = el; $('lista').prepend(el); }
    atualizar(el, j);
  });
}

async function estado() {
  try {
    const r = await fetch('/api/state');
    const d = await r.json();
    if (!carregado) {
      const c = d.config;
      $('folder').value = c.folder; $('browser').value = c.browser; $('cookiefile').value = c.cookiefile;
      $('q').value = c.quality; $('playlist').checked = c.playlist; $('auto_update').checked = c.auto_update;
      document.getElementById(c.mode === 'audio' ? 'm-audio' : 'm-video').checked = true;
      if (c.browser || c.cookiefile) loginAberto(true);
      ajustaModo();
      carregado = true;
    }
    $('ffaviso').hidden = d.ffmpeg;
    $('jsaviso').hidden = d.runtime_js;
    $('updateaviso').textContent = d.update_warning || '';
    $('updateaviso').hidden = !d.update_warning;
    desenhar(d.jobs);
  } catch (e) { /* servidor fechado */ }
}

$('go').addEventListener('click', baixar);
$('colar').addEventListener('click', async () => {
  try {
    let texto;
    if (window.pywebview && window.pywebview.api) {
      texto = await window.pywebview.api.ler_area_transferencia();
    } else {
      texto = await navigator.clipboard.readText();
    }
    if (!texto) { $('perro').textContent = 'A área de transferência está vazia.'; $('perro').hidden = false; return; }
    $('url').value = texto.trim();
    $('url').focus();
    $('url').dispatchEvent(new Event('input', {bubbles: true}));
  } catch (e) {
    $('perro').textContent = 'Não consegui acessar a área de transferência. Tente clicar no campo e usar o botão direito > Colar.';
    $('perro').hidden = false;
  }
});
$('url').addEventListener('keydown', e => { if (e.key === 'Enter') { clearTimeout(timer); baixar(); } });
$('url').addEventListener('input', agendaPrevia);
$('url').addEventListener('paste', () => setTimeout(agendaPrevia, 0));
$('abrir').addEventListener('click', async () => { await post('/api/config', cfg()); post('/api/open', {}); });
$('limpar').addEventListener('click', async () => { await post('/api/clear', {}); estado(); });
document.querySelectorAll('input[name=mode]').forEach(e => e.addEventListener('change', () => { ajustaModo(); salvar(); }));
['q', 'playlist', 'browser', 'auto_update'].forEach(id => $(id).addEventListener('change', () => { salvar(); if (id !== 'q' && id !== 'auto_update') agendaPrevia(); }));
['folder', 'cookiefile'].forEach(id => $(id).addEventListener('change', () => { salvar(); if (id === 'cookiefile') agendaPrevia(); }));

function gaveta(v) {
  $('gaveta').classList.toggle('aberta', v);
  $('veu').classList.toggle('aberto', v);
  $('cfg').setAttribute('aria-expanded', v ? 'true' : 'false');
}
$('cfg').addEventListener('click', () => gaveta(true));
$('fechar').addEventListener('click', () => gaveta(false));
$('veu').addEventListener('click', () => gaveta(false));
document.addEventListener('keydown', e => { if (e.key === 'Escape') gaveta(false); });
window.addEventListener('pywebviewready', () => { $('procurar').hidden = false; });
$('procurar').addEventListener('click', async () => {
  const p = await window.pywebview.api.escolher_pasta();
  if (p) { $('folder').value = p; salvar(); }
});

estado();
setInterval(estado, 1000);
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- servidor
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # terminal limpo

    def origem_ok(self):
        # Só aceita requisições vindas da própria página local
        host_ok = self.headers.get("Host", "").lower() in (f"{HOST}:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        origin_ok = origin is None or origin in (f"http://{HOST}:{PORT}", f"http://localhost:{PORT}")
        return host_ok and origin_ok and self.headers.get("Sec-Fetch-Site", "") != "cross-site"

    def responder(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        dados = corpo if isinstance(corpo, bytes) else corpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dados)

    def json(self, codigo, obj):
        self.responder(codigo, json.dumps(obj, ensure_ascii=False))

    def ler_json(self):
        tam = int(self.headers.get("Content-Length", 0))
        if tam < 0 or tam > MAX_BODY:
            raise ValueError("Requisição muito grande")
        obj = json.loads(self.rfile.read(tam) or b"{}")
        if not isinstance(obj, dict):
            raise ValueError("O corpo da requisição deve ser um objeto JSON")
        return obj

    def drenar_leitura(self):
        """Lê e descarta o corpo enviado. Sem isso a conexão fica com dados não lidos
        e o cliente recebe um reset (conexão cortada) em vez da resposta."""
        try:
            restante = int(self.headers.get("Content-Length", 0))
        except ValueError:
            restante = 0
        restante = min(max(restante, 0), MAX_BODY)
        while restante > 0:
            bloco = self.rfile.read(min(restante, 8192))
            if not bloco:
                break
            restante -= len(bloco)

    # ---- GET
    def do_GET(self):
        if not self.origem_ok():
            return self.json(403, {})
        rota = urlparse(self.path)
        if rota.path == "/":
            return self.responder(200, PAGINA, "text/html; charset=utf-8")
        if rota.path == "/ancora-logo.svg":
            try:
                with open(LOGO_PATH, "rb") as f:
                    return self.responder(200, f.read(), "image/svg+xml; charset=utf-8")
            except OSError:
                return self.json(404, {"erro": "Logo não encontrada"})
        if rota.path == "/api/state":
            with lock:
                lista = [dict(j, id=i) for i, j in jobs.items()]
            return self.json(200, {"jobs": lista, "config": config, "ffmpeg": tem_ffmpeg(),
                                  "runtime_js": tem_runtime_js(),
                                  "update_warning": mensagem_atualizacao})
        if rota.path == "/api/info":
            q = parse_qs(rota.query)
            url = (q.get("url") or [""])[0].strip()
            playlist = (q.get("playlist") or ["0"])[0] == "1"
            if not url.startswith(("http://", "https://")):
                return self.json(400, {"erro": "Link inválido"})
            if not info_semaphore.acquire(blocking=False):
                return self.json(503, {"erro": "Muitas prévias em andamento. Aguarde e tente de novo."})
            try:
                return self.json(200, buscar_info(url, playlist))
            except Exception as e:
                texto, login = amigavel(str(e))
                return self.json(200, {"erro": texto, "login": login})
            finally:
                info_semaphore.release()
        self.json(404, {})

    # ---- POST
    def do_POST(self):
        if not self.origem_ok():
            self.drenar_leitura()
            return self.json(403, {})
        try:
            dados = self.ler_json()
            if self.path == "/api/download":
                return self.novo_download(dados)
            if self.path == "/api/config":
                atualizar_config(dados)
                return self.json(200, config)
            if self.path == "/api/cancel":
                with lock:
                    job = jobs.get(str(dados.get("id", "")))
                    if job and job["status"] in ("na fila", "baixando", "processando"):
                        job["cancel"] = True
                return self.json(200, {})
            if self.path == "/api/open":
                job = jobs.get(str(dados.get("id", ""))) if dados.get("id") else None
                abrir_pasta(job["folder"] if job else config["folder"])
                return self.json(200, {})
            if self.path == "/api/clear":
                with lock:
                    for i in [i for i, j in jobs.items() if j["status"] in ("concluído", "erro", "cancelado")]:
                        del jobs[i]
                salvar_historico()
                return self.json(200, {})
            self.json(404, {})
        except Exception as e:
            # corpo ilegível ou grande demais: fecha a conexão em vez de
            # tentar ler os bytes restantes como se fossem a próxima requisição
            self.close_connection = True
            self.json(500, {"erro": str(e)})

    def novo_download(self, dados):
        url = str(dados.get("url", "")).strip()
        if len(url) > 8192 or not url.startswith(("http://", "https://")):
            return self.json(400, {"erro": "Link inválido"})
        if not isinstance(dados.get("audio", False), bool) or not isinstance(dados.get("playlist", False), bool):
            return self.json(400, {"erro": "As opções de formato são inválidas"})
        quality = str(dados.get("quality", "720"))
        if quality not in ("360", "480", "720", "1080", "1440", "2160", "0"):
            return self.json(400, {"erro": "Qualidade inválida"})
        folder = str(dados.get("folder") or config["folder"]).strip().strip('"')
        if not folder or len(folder) > 32767:
            return self.json(400, {"erro": "Pasta de destino inválida"})
        folder = os.path.abspath(os.path.expanduser(folder))
        thumb = str(dados.get("thumb", ""))
        job = {
            "url": url,
            "title": str(dados.get("title", ""))[:300],
            "thumb": thumb if thumb.startswith("https://") else "",
            "status": "na fila",
            "progress": 0,
            "speed": "",
            "eta": "",
            "item": "",
            "error": "",
            "aviso": "",
            "login": False,
            "cancel": False,
            "quality": quality,
            "audio": bool(dados.get("audio")),
            "playlist": bool(dados.get("playlist")),
            "folder": folder,
            "browser": config["browser"],
            "cookiefile": config["cookiefile"],
        }
        job_id = uuid.uuid4().hex[:8]
        with lock:
            if sum(j.get("status") in ("na fila", "baixando", "processando") for j in jobs.values()) >= 51:
                return self.json(429, {"erro": "A fila está cheia. Aguarde alguns downloads terminarem."})
            jobs[job_id] = job
            finalizados = [i for i, item in jobs.items()
                           if item.get("status") in ("concluído", "erro", "cancelado")]
            for antigo in finalizados[:-MAX_HISTORICO]:
                del jobs[antigo]
        fila_downloads.put(job_id)
        salvar_historico()
        self.json(200, {"id": job_id})


try:
    import webview
except ImportError:  # sem pywebview (ex.: Linux de desenvolvimento): abre no navegador
    webview = None

janela = None


class Api:
    """Funções que a página chama pela janela (window.pywebview.api)."""

    def escolher_pasta(self):
        if janela is None:
            return ""
        tipo = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        escolha = janela.create_file_dialog(tipo, directory=config["folder"])
        return escolha[0] if escolha else ""

    def ler_area_transferencia(self):
        if os.name != "nt":
            return ""
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        user32.GetClipboardData.restype = wintypes.HANDLE
        kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
        if not user32.OpenClipboard(0):
            return ""
        try:
            handle = user32.GetClipboardData(13)  # CF_UNICODETEXT
            if not handle:
                return ""
            ponteiro = kernel32.GlobalLock(handle)
            if not ponteiro:
                return ""
            try:
                return ctypes.wstring_at(ponteiro)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()


def ao_fechar():
    with lock:
        ativos = any(j.get("status") in ("na fila", "baixando", "processando") for j in jobs.values())
    if ativos:
        return bool(janela.create_confirmation_dialog("Âncora", "Há downloads em andamento. Fechar mesmo assim?"))
    return True


def main():
    global janela
    carregar_config()
    carregar_historico()
    try:
        servidor = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        aviso_nativo("O Âncora já está aberto.")
        return
    threading.Thread(target=worker_downloads, daemon=True).start()
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    if config["auto_update"]:
        threading.Thread(target=atualizar_ytdlp, daemon=True).start()
    url = f"http://{HOST}:{PORT}"
    if webview is None:
        print(f"Âncora rodando em {url} (Ctrl+C para encerrar)")
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return
    try:
        janela = webview.create_window("Âncora", url, js_api=Api(), width=1040, height=780,
                                       min_size=(760, 560), background_color="#141414")
        janela.events.closing += ao_fechar
        webview.start(gui="edgechromium" if os.name == "nt" else None)
    except Exception:
        aviso_nativo("Não consegui abrir a janela do Âncora. No Windows, instale o WebView2 Runtime "
                     "da Microsoft (gratuito, developer.microsoft.com/microsoft-edge/webview2) e abra o Âncora de novo.")
    salvar_historico()


if __name__ == "__main__":
    main()
