"""Gera o executável do Âncora (pasta dist/Ancora) e, se o Inno Setup existir, o instalador.

Uso (no Windows):  python construir.py
Sem Windows: o workflow .github/workflows/build.yml faz tudo no GitHub.
"""
import io
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from importlib.metadata import version

RAIZ = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(RAIZ, "vendor", "bin")
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
DENO_URL = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"


def baixar_zip(url, arquivos):
    print("Baixando", url)
    req = urllib.request.Request(url, headers={"User-Agent": "Ancora-build"})
    with urllib.request.urlopen(req, timeout=300) as r:
        dados = r.read()
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        for nome in z.namelist():
            base = os.path.basename(nome)
            if base in arquivos:
                with z.open(nome) as src, open(os.path.join(BIN, base), "wb") as dst:
                    shutil.copyfileobj(src, dst)


def preparar_binarios():
    os.makedirs(BIN, exist_ok=True)
    if not all(os.path.isfile(os.path.join(BIN, f)) for f in ("ffmpeg.exe", "ffprobe.exe")):
        baixar_zip(FFMPEG_URL, {"ffmpeg.exe", "ffprobe.exe"})
    if not os.path.isfile(os.path.join(BIN, "deno.exe")):
        baixar_zip(DENO_URL, {"deno.exe"})
    with open(os.path.join(BIN, "ytdlp_versao.txt"), "w", encoding="utf-8") as f:
        f.write(version("yt-dlp"))


def main():
    if os.name != "nt":
        sys.exit("Gere o executável no Windows (ou pelo GitHub Actions).")
    import PyInstaller.__main__ as pyinstaller

    preparar_binarios()
    args = [
        os.path.join(RAIZ, "baixador_web.py"), "--name", "Ancora", "--noconfirm", "--clean",
        "--windowed", "--onedir",
        "--distpath", os.path.join(RAIZ, "dist"), "--workpath", os.path.join(RAIZ, "build"),
        "--specpath", os.path.join(RAIZ, "build"),
        "--add-data", os.path.join(RAIZ, "ancora-logo.svg") + ";.",
        "--add-data", BIN + ";bin",
        "--collect-all", "yt_dlp_ejs", "--collect-submodules", "yt_dlp",
        "--collect-all", "webview", "--collect-all", "pythonnet", "--collect-all", "clr_loader",
    ]
    icone = os.path.join(RAIZ, "ancora.ico")
    if os.path.isfile(icone):
        args += ["--icon", icone]
    pyinstaller.run(args)

    iscc = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if os.path.isfile(iscc) or shutil.which("iscc"):
        versao = next(l.split('"')[1] for l in open(os.path.join(RAIZ, "baixador_web.py"), encoding="utf-8")
                      if l.startswith("VERSAO ="))
        subprocess.run([iscc, "/DAppVersion=" + versao, "/O" + os.path.join(RAIZ, "installer"),
                        os.path.join(RAIZ, "instalador.iss")], check=True)
        print("Instalador em installer/Ancora-Setup.exe")
    else:
        print("Inno Setup não encontrado: a pasta dist/Ancora já funciona (copie ela inteira).")


if __name__ == "__main__":
    main()
