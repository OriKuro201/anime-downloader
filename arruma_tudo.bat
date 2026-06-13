@echo off
chcp 65001 >nul
title Arruma Videos para Jellyfin

echo ===========================================
echo   CORRIGE VIDEOS PARA JELLYFIN
echo ===========================================
echo.
echo Este script corrige problemas de navegacao
echo (voltar pro inicio ao avancar) no Jellyfin
echo.
echo.
echo MODO DE USO:
echo.
echo 1. ARRUMAR UM ARQUIVO ESPECIFICO:
echo    arruma_tudo.bat "C:\caminho\para\video.mp4"
echo.
echo 2. ARRUMAR TODA UMA PASTA:
echo    arruma_tudo.bat "C:\caminho\para\pasta"
echo.
echo.

if "%~1"=="" (
    echo ❌ ERRO: Nenhum arquivo ou pasta especificado!
    echo.
    pause
    exit /b 1
)

set "CAMINHO=%~1"

if not exist "%CAMINHO%" (
    echo ❌ ERRO: Caminho nao encontrado: %CAMINHO%
    echo.
    pause
    exit /b 1
)

echo 🎬 Processando: %CAMINHO%
echo.

if exist "%CAMINHO%\*" (
    echo 📁 Detectado: PASTA
echo    Corrigindo todos os MP4...
    echo.
    python "%~dp0verifica_e_corrige_navegacao.py" "%CAMINHO%"
) else (
    echo 📄 Detectado: ARQUIVO
echo    Corrigindo arquivo...
    echo.
    python "%~dp0verifica_e_corrige_navegacao.py" "%CAMINHO%"
)

echo.
echo ===========================================
echo    PROCESSO CONCLUIDO
echo ===========================================
echo.
pause
