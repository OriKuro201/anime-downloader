@echo off
chcp 65001 >nul
echo ========================================
echo   Anime Downloader 2 - Inicializador
echo ========================================
echo.

REM Verifica se Python está instalado
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python não encontrado!
    echo Por favor, instale o Python 3.8 ou superior.
    pause
    exit /b 1
)

REM Verifica se yt-dlp está instalado
yt-dlp --version >nul 2>&1
if errorlevel 1 (
    echo [AVISO] yt-dlp não encontrado. Instalando...
    pip install yt-dlp
)

REM Verifica dependências
if not exist "__pycache__" (
    echo [INFO] Instalando dependências...
    pip install -r requirements.txt
)

echo.
echo Escolha uma opção:
echo [1] Iniciar Painel Web
echo [2] Monitoramento (modo texto)
echo [3] Listar Animes
echo [4] Ajuda
echo.

set /p opcao="Opção: "

if "%opcao%"=="1" goto web
if "%opcao%"=="2" goto monitor
if "%opcao%"=="3" goto list
if "%opcao%"=="4" goto help

goto end

:web
echo.
echo Iniciando painel web...
echo Acesse: http://localhost:5000
echo.
python main.py web
pause
goto end

:monitor
echo.
echo Iniciando monitoramento...
echo Pressione Ctrl+C para parar
echo.
python main.py monitor
goto end

:list
echo.
python main.py list
pause
goto end

:help
echo.
python main.py help
pause
goto end

:end
