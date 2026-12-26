@echo off
setlocal
cd /d "%~dp0"

echo ========================================
echo   Gerando o Ancora para enviar
echo ========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao foi encontrado. Instale o Python 3.11 ou mais recente e tente novamente.
    echo Durante a instalacao, marque a opcao para adicionar Python ao PATH.
    pause
    exit /b 1
)

echo Instalando as dependencias necessarias...
python -m pip install -r requirements.txt -r requirements-build.txt
if errorlevel 1 (
    echo.
    echo Falha ao instalar as dependencias. Verifique a conexao com a internet.
    pause
    exit /b 1
)

echo.
echo Construindo o programa. Isso pode levar alguns minutos...
python construir.py
if errorlevel 1 (
    echo.
    echo A construcao falhou. Confira as mensagens acima.
    pause
    exit /b 1
)

echo.
echo Construcao concluida!
echo A pasta pronta para copiar esta em:
echo %~dp0dist\Ancora
if exist "%~dp0installer\Ancora-Setup.exe" (
    echo Instalador criado em:
    echo %~dp0installer\Ancora-Setup.exe
)
explorer "%~dp0dist"
pause
