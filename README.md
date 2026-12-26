<!-- ÂNCORA -->

<div align="center">

# Âncora

### Seus vídeos e áudios, baixados de forma simples.

Um aplicativo local para baixar vídeos, músicas e playlists em uma janela própria. Feito em Python e baseado no <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>.

<br>

![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6?style=flat-square&logo=windows)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![yt-dlp](https://img.shields.io/badge/Powered%20by-yt--dlp-222222?style=flat-square)
![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)

<br>

[Baixar](../../releases) · [Recursos](#-recursos) · [Desenvolvimento](#-desenvolvimento)

</div>

---

## Sobre

O **Âncora** reúne o essencial para baixar conteúdo compatível com o yt-dlp, sem precisar ficar usando comandos no terminal.

A interface funciona em uma janela própria, com opções para escolher a qualidade, o formato e a pasta onde os arquivos serão salvos.

## ✨ Recursos

| Recurso | Descrição |
| --- | --- |
| **Vídeos e áudios** | Baixe vídeos, extraia áudio em MP3 e baixe playlists compatíveis com o yt-dlp. |
| **Qualidade** | Escolha a qualidade disponível para o conteúdo. |
| **Pasta de destino** | Selecione onde salvar os arquivos usando o seletor de pastas do sistema. |
| **Cookies do navegador** | Use cookies de um navegador já conectado quando o conteúdo exigir uma conta. |
| **Atualização do yt-dlp** | Atualize o mecanismo de download em segundo plano, sem reinstalar o Âncora. |
| **Dados locais** | Configurações e histórico ficam no perfil do usuário, separados dos arquivos do programa. |

## 🚀 Instalação

1. Acesse a página de [Releases](../../releases).
2. Baixe o arquivo `Ancora-Setup.exe`.
3. Execute o instalador.
4. Abra o Âncora pelo atalho criado no menu Iniciar.

**Você não precisa instalar Python, FFmpeg, Deno ou yt-dlp manualmente.** O instalador já inclui esses componentes.

A janela utiliza o WebView2 da Microsoft, normalmente disponível no Windows 11 e em versões atualizadas do Windows 10. Se estiver faltando, o próprio Âncora informa onde obtê-lo.

## 🔄 Atualização do yt-dlp

O Âncora pode procurar atualizações do yt-dlp automaticamente:

1. Abra as configurações pelo ícone de engrenagem.
2. Ative **Atualizar o yt-dlp ao abrir**.
3. O aplicativo verifica a versão mais recente no PyPI e confere o checksum antes de utilizá-la.

A versão baixada fica em:

```text
%APPDATA%/Ancora/yt-dlp-lib
```

Se uma versão mais recente já estiver incluída em uma atualização do Âncora, a cópia baixada é descartada.

## 🛠️ Desenvolvimento

### Requisitos

- Python 3.11 ou superior
- FFmpeg
- Deno 2.3 ou superior, ou Node.js 22 ou superior
- Dependências listadas em `requirements.txt`

No Windows, instale as dependências e execute:

```powershell
python -m pip install -r requirements.txt
python baixador_web.py
```

No macOS e Linux, se o `pywebview` não estiver disponível, o aplicativo abre no navegador.

## 🧪 Testes

Instale as dependências de desenvolvimento e execute:

```powershell
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

Os testes verificam funções de erro e configuração, além do servidor HTTP local, incluindo rotas, validação e proteção contra origens externas. Eles não escrevem no perfil do usuário.

## 📦 Gerar o instalador

### Pelo GitHub Actions

1. Envie o projeto para o GitHub.
2. Acesse **Actions → Gerar instalador → Run workflow**.

Também é possível gerar o instalador criando uma tag, por exemplo `v1.0.0`. Nas execuções por tag, o instalador é publicado na página de Releases.

### Localmente (Windows)

Instale as dependências de build:

```powershell
python -m pip install -r requirements-build.txt
python construir.py
```

O script baixa o FFmpeg e o Deno, gera os arquivos em `dist/Ancora/` usando PyInstaller e, caso o [Inno Setup 6](https://jrsoftware.org/isinfo.php) esteja instalado, cria:

```text
installer/Ancora-Setup.exe
```

Para incluir um ícone no programa, coloque um arquivo chamado `ancora.ico` na raiz do projeto antes de gerar o instalador.

## 📁 Dados do aplicativo

As configurações e o histórico são armazenados no perfil do usuário, fora da pasta de instalação:

```text
%APPDATA%/Ancora
```

Isso ajuda a preservar os dados do aplicativo quando ele é atualizado ou reinstalado.

## 📄 Licença

O código do Âncora é distribuído sob a licença **GNU General Public License v3.0 (GPL-3.0-only)**. Consulte o arquivo [LICENSE](LICENSE).

O instalador também inclui componentes de terceiros, cada um com sua própria licença:

- yt-dlp — Unlicense
- FFmpeg — build GPL do gyan.dev
- Deno — MIT
- Outras dependências do projeto

## ⚠️ Uso responsável

Utilize o Âncora apenas para baixar conteúdos que você possui, cujo download seja permitido ou para os quais tenha autorização. Respeite os termos dos serviços e os direitos dos autores.

---

<div align="center">

Feito com cuidado. ⚓

</div>
