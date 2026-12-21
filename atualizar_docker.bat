@echo off

start "" "C:\Users\andre\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe"


setlocal
cd /d "%~dp0"

chcp 65001
docker info >nul 2>&1
if errorlevel 1 (
  echo Docker nao esta em execucao. Abra o Docker Desktop e tente novamente.
  pause
  exit /b 1
)

:menu
cls
echo ===============================================
echo   ChEqMath v3 - Atualizacao Docker e Pagina
echo ===============================================
echo [0] Alinhar o git com o GitHub (depois que o Claude grava arquivos aqui)
echo [1] Atualizar tudo (frontend + backend, sem cache)
echo [2] Atualizar so frontend
echo [3] Atualizar so backend
echo [4] Reimportar planilha (reinicia o backend)
echo [5] Ver status dos containers
echo [6] Ver logs do frontend (web)
echo [7] Ver logs do backend (api)
echo [8] Abrir a pagina no navegador
echo [9] Sair
echo.
set /p choice=Escolha uma opcao: 

if "%choice%"=="0" goto gitsync
if "%choice%"=="1" goto all
if "%choice%"=="2" goto web
if "%choice%"=="3" goto api
if "%choice%"=="4" goto reimport
if "%choice%"=="5" goto ps
if "%choice%"=="6" goto logs_web
if "%choice%"=="7" goto logs_api
if "%choice%"=="8" goto open
if "%choice%"=="9" goto end

echo Opcao invalida.
pause
goto menu

:gitsync
echo.
rem O Google Drive cria desktop.ini dentro de .git, o que quebra o git fetch
del /s /q /f /a ".git\desktop.ini" >nul 2>&1
for /f "delims=" %%b in ('git rev-parse --abbrev-ref HEAD') do set BRANCH=%%b
echo Branch: %BRANCH%
git fetch origin
if errorlevel 1 goto gitfail
rem reset sem --hard: move o git para o commit do GitHub e NAO mexe nos arquivos da pasta
git reset -q origin/%BRANCH%
if errorlevel 1 goto gitfail
git log --oneline -1
echo.
echo Arquivos da pasta diferentes do GitHub (vazio = pasta igual ao GitHub; a planilha pode aparecer):
git status --short
goto done

:gitfail
echo.
echo Falha no git. Veja a mensagem acima.
pause
goto menu

:all
echo.
echo Atualizando tudo...
docker compose build --no-cache web api
if errorlevel 1 goto fail
docker compose up -d --force-recreate web api
goto done

:web
echo.
echo Atualizando frontend...
docker compose build web
if errorlevel 1 goto fail
docker compose up -d web
goto done

:api
echo.
echo Atualizando backend...
docker compose build api
if errorlevel 1 goto fail
docker compose up -d api
goto done

:reimport
echo.
echo Reimportando a planilha de data\ (a planilha vai dentro da imagem: rebuild do backend)...
docker compose build api
if errorlevel 1 goto fail
docker compose up -d api
goto done

:ps
echo.
docker compose ps
goto done

:logs_web
echo.
docker compose logs -f web
goto done

:logs_api
echo.
docker compose logs -f api
goto done

:open
start "" http://localhost:8092
goto menu

:fail
echo.
echo Falha no build. Veja a mensagem acima.
pause
goto menu

:done
echo.
echo Se nao refletir no navegador, faca Ctrl+F5.
pause
goto menu

:end
endlocal
exit /b 0
