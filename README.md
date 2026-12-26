# Âncora

Baixador local de vídeos e áudios, em janela própria, feito em Python e baseado no `yt-dlp`.

## Instalar (Windows)

1. Baixe o `Ancora-Setup.exe` na página de [Releases](../../releases).
2. Execute o instalador e abra o Âncora pelo atalho do menu Iniciar.

Não precisa de Python, terminal nem nenhum outro programa: o instalador já inclui o `yt-dlp`, o FFmpeg e o Deno. A janela usa o WebView2 da Microsoft, que já vem no Windows 11 e no Windows 10 atualizado. Se faltar, o Âncora avisa e indica onde baixar.

## Recursos

- Baixa vídeo, áudio (MP3) e playlists compatíveis com o `yt-dlp`.
- Escolha de pasta (com seletor nativo) e de qualidade.
- Pode usar os cookies de um navegador já logado, para vídeos que pedem conta.
- Opção de atualizar o `yt-dlp` em segundo plano, sem reinstalar o app.
- Configurações e histórico ficam no perfil do usuário (`%APPDATA%/Ancora`), fora da pasta do programa.

## Atualizar o yt-dlp

Ative **Atualizar o yt-dlp ao abrir** nas configurações (engrenagem). O Âncora procura a versão mais recente no PyPI, confere o checksum, guarda em `%APPDATA%/Ancora/yt-dlp-lib` e passa a usá-la na próxima abertura. Se uma versão nova do Âncora já trouxer um `yt-dlp` mais recente, a cópia baixada é descartada.

## Desenvolvimento

```powershell
python -m pip install -r requirements.txt
python baixador_web.py
```

No macOS e no Linux, o app abre no navegador se o `pywebview` não estiver disponível. Para rodar em modo desenvolvimento são necessários Python 3.11+, FFmpeg e Deno 2.3+ (ou Node.js 22+) no `PATH`.

## Testes

```powershell
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

Os testes cobrem as funções de erro/configuração e o servidor HTTP local (rotas, validação e proteção contra origem externa); nenhum deles escreve no seu perfil do usuário.

## Gerar o instalador

**Pelo GitHub (recomendado):** envie o projeto, abra *Actions → Gerar instalador → Run workflow* (ou crie uma tag `v1.0.0`). O `Ancora-Setup.exe` fica nos artefatos da execução e, nas tags, na página de Releases.

**No seu computador (Windows):**

```powershell
python -m pip install -r requirements-build.txt
python construir.py
```

O script baixa o FFmpeg e o Deno, gera `dist/Ancora/` com o PyInstaller e, se o [Inno Setup 6](https://jrsoftware.org/isinfo.php) estiver instalado, cria `installer/Ancora-Setup.exe`. Para ter ícone no programa, coloque um `ancora.ico` na raiz do projeto antes de gerar.

## Licença

O código deste projeto é distribuído sob a GNU General Public License versão 3.0 (GPL-3.0-only). Consulte [LICENSE](LICENSE). O instalador inclui `yt-dlp` (Unlicense), FFmpeg (build GPL do gyan.dev), Deno (MIT) e outras dependências, cada uma com a sua licença.

## Uso responsável

Use o programa apenas para baixar conteúdo que você possui, que permita download ou para o qual tenha autorização. Respeite os termos dos serviços e os direitos dos autores.
