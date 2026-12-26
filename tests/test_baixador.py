"""Testes do Âncora.

Rodar:  python -m pytest -q
Cobrem as funções puras (erros amigáveis, opções do yt-dlp, configuração)
e o servidor HTTP local (rotas, validação e proteção contra origem externa).
"""
import http.client
import json
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import baixador_web as bw  # noqa: E402


CONFIG_PADRAO = {
    "folder": bw.PASTA_PADRAO,
    "browser": "",
    "cookiefile": "",
    "quality": "720",
    "mode": "video",
    "playlist": False,
    "auto_update": False,
}


@pytest.fixture(autouse=True)
def isolar(tmp_path, monkeypatch):
    """Nenhum teste escreve no perfil real do usuário."""
    monkeypatch.setattr(bw, "APP_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(bw, "CONFIG_PATH", str(tmp_path / "baixador_config.json"))
    monkeypatch.setattr(bw, "HISTORY_PATH", str(tmp_path / "baixador_historico.json"))
    monkeypatch.setattr(bw, "LEGACY_CONFIG_PATH", str(tmp_path / "legacy.json"))
    monkeypatch.setattr(bw, "jobs", {})
    monkeypatch.setattr(bw, "config", dict(CONFIG_PADRAO))
    monkeypatch.setattr(bw, "mensagem_atualizacao", "")


@pytest.fixture()
def servidor(monkeypatch):
    """Servidor HTTP do app em uma porta livre, com a porta oficial do módulo ajustada."""
    srv = bw.ThreadingHTTPServer(("127.0.0.1", 0), bw.Handler)
    port = srv.server_address[1]
    monkeypatch.setattr(bw, "PORT", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield port
    srv.shutdown()
    srv.server_close()


def _corpo(texto):
    """JSON quando é JSON, texto puro quando é HTML/SVG."""
    if not texto:
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return texto


def get(port, caminho, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("GET", caminho, headers=headers or {})
        r = conn.getresponse()
        return r.status, _corpo(r.read().decode("utf-8"))
    finally:
        conn.close()


def post(port, caminho, dados, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        cab = {"Content-Type": "application/json"}
        cab.update(headers or {})
        conn.request("POST", caminho, body=json.dumps(dados), headers=cab)
        r = conn.getresponse()
        return r.status, _corpo(r.read().decode("utf-8"))
    finally:
        conn.close()


# ---------------------------------------------------------------- funções puras
def test_versao_tupla():
    assert bw._versao_tupla("2026.12.12") == (2026, 12, 12)
    assert bw._versao_tupla("1.2.3.4.5") == (1, 2, 3, 4)
    assert bw._versao_tupla("") == ()


def test_sem_cor_remove_ansi():
    assert bw.sem_cor("\x1b[31mvermelho\x1b[0m") == "vermelho"


def test_amigavel_traduz_erros_comuns():
    casos = [
        ("ERROR: No space left on device", "espaço no disco", False),
        ("ERROR: Sign in to confirm you're not a bot", "robô", True),
        ("ERROR: Private video. Sign in if you've been granted access", "privado", True),
        ("ERROR: This video is unavailable", "indisponível", False),
        ("ERROR: Unsupported URL: https://x", "Link não reconhecido", False),
        ("ERROR: Requested format is not available", "runtime JavaScript", False),
    ]
    for msg, trecho, login in casos:
        texto, precisa_login = bw.amigavel(msg)
        assert trecho.lower() in texto.lower(), msg
        assert precisa_login is login, msg


def test_amigavel_generico_trata_mensagem():
    texto, login = bw.amigavel("ERROR: alguma coisa estranha")
    assert "alguma coisa estranha" in texto
    assert "ERROR: " not in texto
    assert login is False


def test_falha_conversao_e_sem_espaco():
    assert bw.falha_conversao("Postprocessing: conversion failed")
    assert not bw.falha_conversao("ERROR: No space left on device")
    assert not bw.falha_conversao("ffmpeg not found")
    assert bw.sem_espaco("OSError: [Errno 28] No space left on device")


def test_espaco_livre_de_uma_pasta_inexistente():
    livre = bw.espaco_livre(os.path.join(os.path.dirname(__file__), "nao-existe", "ainda-nao"))
    assert livre > 0


def test_opcoes_download_video_com_ffmpeg(monkeypatch):
    monkeypatch.setattr(bw, "tem_ffmpeg", lambda: True)
    job = {"browser": "", "cookiefile": "", "playlist": False, "folder": "x",
           "audio": False, "quality": "720"}
    o = bw.opcoes_download(job)
    assert o["format"] == "bv*[height<=720]+ba/b[height<=720]/b"
    assert o["merge_output_format"] == "mp4"
    assert "vcodec:h264" in o["format_sort"]
    assert o["noplaylist"] is True


def test_opcoes_download_audio_sem_ffmpeg(monkeypatch):
    monkeypatch.setattr(bw, "tem_ffmpeg", lambda: False)
    job = {"browser": "", "cookiefile": "", "playlist": True, "folder": "x",
           "audio": True, "quality": "720"}
    o = bw.opcoes_download(job)
    assert o["format"] == "bestaudio[ext=m4a]/bestaudio/best"
    assert "postprocessors" not in o
    assert o["noplaylist"] is False


def test_opcoes_download_video_sem_ffmpeg_tem_fallback(monkeypatch):
    """Sem ffmpeg, uma qualidade inexistente ainda cai numa disponível."""
    monkeypatch.setattr(bw, "tem_ffmpeg", lambda: False)
    job = {"browser": "", "cookiefile": "", "playlist": False, "folder": "x",
           "audio": False, "quality": "360"}
    assert bw.opcoes_download(job)["format"] == "b[height<=360]/b"


def test_opcoes_download_melhor_qualidade(monkeypatch):
    monkeypatch.setattr(bw, "tem_ffmpeg", lambda: True)
    job = {"browser": "", "cookiefile": "", "playlist": False, "folder": "x",
           "audio": False, "quality": "0"}
    o = bw.opcoes_download(job)
    assert o["format"] == "bv*+ba/b"
    assert "[height" not in o["format"]


def test_runtime_js_encontra_deno_ou_node():
    opcoes = bw.runtime_js_opcoes()
    assert isinstance(opcoes, dict)
    if opcoes:  # se existir runtime, precisa apontar para um executável existente
        nome, dados = next(iter(opcoes.items()))
        assert nome in ("deno", "node")
        assert os.path.isfile(dados["path"])


def test_atualizar_config_so_aceita_valores_validos():
    bw.atualizar_config({
        "folder": "  /tmp/pasta  ",
        "browser": "firefox",
        "cookiefile": " cookies.txt ",
        "quality": "1080",
        "mode": "audio",
        "playlist": True,
        "auto_update": True,
    }, salvar=False)
    assert bw.config["browser"] == "firefox"
    assert bw.config["cookiefile"] == "cookies.txt"
    assert bw.config["quality"] == "1080"
    assert bw.config["mode"] == "audio"
    assert bw.config["playlist"] is True

    bw.atualizar_config({
        "browser": "netscape",
        "quality": "9999",
        "mode": "gif",
        "playlist": "sim",
    }, salvar=False)
    assert bw.config["browser"] == "firefox"
    assert bw.config["quality"] == "1080"
    assert bw.config["mode"] == "audio"
    assert bw.config["playlist"] is True


def test_config_e_historico_giram_no_disco():
    bw.atualizar_config({"quality": "1440"}, salvar=True)
    bw.carregar_config()
    assert bw.config["quality"] == "1440"

    with bw.lock:
        bw.jobs["abc123"] = {"status": "concluído", "title": "vídeo", "url": "https://x"}
    bw.salvar_historico()
    with bw.lock:
        bw.jobs.clear()
    bw.carregar_historico()
    with bw.lock:
        assert bw.jobs["abc123"]["title"] == "vídeo"


# ---------------------------------------------------------------- servidor
def test_pagina_principal(servidor):
    status, corpo = get(servidor, "/")
    assert status == 200
    assert "Âncora" in corpo
    assert "Baixar" in corpo


def test_logo(servidor):
    status, corpo = get(servidor, "/ancora-logo.svg")
    assert status == 200
    assert "<svg" in corpo


def test_state(servidor):
    status, corpo = get(servidor, "/api/state")
    assert status == 200
    assert corpo["jobs"] == []
    assert corpo["config"]["quality"] == "720"
    assert isinstance(corpo["ffmpeg"], bool)
    assert isinstance(corpo["runtime_js"], bool)


def test_rota_desconhecida(servidor):
    assert get(servidor, "/api/nao-existe")[0] == 404


def test_origem_externa_e_bloqueada(servidor):
    status, _ = get(servidor, "/api/state", headers={"Origin": "http://evil.example"})
    assert status == 403
    status, _ = post(servidor, "/api/download", {"url": "https://x"}, headers={"Origin": "http://evil.example"})
    assert status == 403


def test_conexao_permanente_sobrevive_a_uma_recusa(servidor):
    """Após um POST recusado por origem, a mesma conexão deve continuar respondendo.

    Sem ler o corpo antes de responder, o servidor morria com a conexão e o
    cliente nem recebia a resposta.
    """
    conn = http.client.HTTPConnection("127.0.0.1", servidor, timeout=15)
    try:
        recusado = json.dumps({"url": "https://x"}).encode()
        conn.request("POST", "/api/download", body=recusado, headers={
            "Content-Type": "application/json", "Origin": "http://evil.example"})
        r1 = conn.getresponse()
        r1.read()
        assert r1.status == 403

        conn.request("POST", "/api/config", body=json.dumps({"quality": "480"}).encode(),
                     headers={"Content-Type": "application/json"})
        r2 = conn.getresponse()
        corpo = json.loads(r2.read())
        assert r2.status == 200
        assert corpo["quality"] == "480"
    finally:
        conn.close()


def test_info_valida_e_invalida(servidor, monkeypatch):
    assert get(servidor, "/api/info?url=nao-e-link")[0] == 400

    monkeypatch.setattr(bw, "buscar_info", lambda url, playlist: {
        "title": "Título", "thumb": "", "uploader": "Canal",
        "duration": 12, "playlist": False, "count": 0,
    })
    status, corpo = get(servidor, "/api/info?url=https%3A%2F%2Fyoutu.be%2Fx")
    assert status == 200
    assert corpo["title"] == "Título"


def test_download_valida_parametros(servidor):
    assert post(servidor, "/api/download", {"url": "ftp://x"})[0] == 400
    assert post(servidor, "/api/download", {"url": "https://x", "quality": "9999"})[0] == 400
    assert post(servidor, "/api/download", {"url": "https://x", "audio": "sim"})[0] == 400
    assert post(servidor, "/api/download", {"url": "https://x", "folder": "C:\\" + "a" * 40000})[0] == 400


def test_download_com_pasta_vazia_usa_a_padrao(servidor):
    """Pasta vazia cai na pasta configurada, não é erro."""
    bw.config["folder"] = bw.PASTA_PADRAO
    status, corpo = post(servidor, "/api/download", {"url": "https://example.com/v", "folder": ""})
    assert status == 200
    with bw.lock:
        assert bw.jobs[corpo["id"]]["folder"] == os.path.abspath(bw.PASTA_PADRAO)


def test_download_enfileira_e_cancela(servidor):
    status, corpo = post(servidor, "/api/download", {"url": "https://example.com/video"})
    assert status == 200
    job_id = corpo["id"]

    status, corpo = get(servidor, "/api/state")
    assert status == 200
    job = next(j for j in corpo["jobs"] if j["id"] == job_id)
    assert job["status"] == "na fila"

    status, _ = post(servidor, "/api/cancel", {"id": job_id})
    assert status == 200
    with bw.lock:
        assert bw.jobs[job_id]["cancel"] is True


def test_config_pelo_servidor(servidor):
    status, corpo = post(servidor, "/api/config", {"quality": "2160", "browser": "firefox"})
    assert status == 200
    assert corpo["quality"] == "2160"
    assert bw.config["browser"] == "firefox"


def test_clear_remove_somente_finalizados(servidor):
    with bw.lock:
        bw.jobs["fim"] = {"status": "concluído"}
        bw.jobs["andando"] = {"status": "baixando"}
    status, _ = post(servidor, "/api/clear", {})
    assert status == 200
    with bw.lock:
        assert "fim" not in bw.jobs
        assert "andando" in bw.jobs


# ---------------------------------------------------------------- página
def test_ids_do_javascript_existem_no_html():
    """Impede que a página quebre por um id renomeado só de um lado."""
    import re
    html = bw.PAGINA
    usados = set(re.findall(r"\$\('([A-Za-z0-9_-]+)'\)", html))
    declarados = set(re.findall(r'id="([A-Za-z0-9_-]+)"', html))
    faltando = usados - declarados
    assert not faltando, f"ids usados no JS mas ausentes no HTML: {sorted(faltando)}"
