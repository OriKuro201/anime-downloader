# ================================================
# DEPLOY RÁPIDO NO UBUNTU SERVER
# ================================================

## 1. Copiar os arquivos para o servidor

No Windows (PowerShell, dentro da pasta do projeto):
```powershell
scp -r "D:/Downloads/Nova pasta (2)/anime-downloader" carlos@IP_DO_SERVIDOR:/home/carlos/
```

Ou use WinSCP / Filezilla para transferir.

## 2. Conectar no servidor via SSH

```bash
ssh carlos@IP_DO_SERVIDOR
```

## 3. Rodar o script de correção (como root)

```bash
cd /home/carlos/anime-downloader
sudo bash corrige_servico.sh
```

Esse script faz TUDO automaticamente:
- Atualiza yt-dlp no venv
- Corrige o banco de dados (paths Windows -> Linux, remove órfãos, atualiza estatísticas)
- Instala/corrige o serviço systemd para usar o venv
- Verifica se o rclone está montado
- Verifica se os sites estão online
- Inicia o serviço

## 4. Montar o rclone (se não estiver montado)

Se o script avisar que o rclone não está montado, rode:

```bash
rclone mount gdrive: /mnt/gdrive --daemon --allow-other --vfs-cache-mode writes
```

Verifique se montou:
```bash
ls -la "/mnt/gdrive/Dragflix/Lançamentos atuais"
```

## 5. Verificar se está funcionando

```bash
# Status do serviço
sudo systemctl status anime-downloader

# Logs recentes
sudo journalctl -u anime-downloader -n 50 --no-pager

# Health check (sites online, yt-dlp, rclone)
curl http://localhost:5000/api/health
```

## 6. Acessar o painel web

Abra no navegador:
```
http://IP_DO_SERVIDOR:5000
```

## Comandos úteis

```bash
# Reiniciar serviço
sudo systemctl restart anime-downloader

# Parar serviço
sudo systemctl stop anime-downloader

# Ver logs em tempo real
sudo journalctl -u anime-downloader -f

# Corrigir banco de dados manualmente
cd /home/carlos/anime-downloader
source venv/bin/activate
python corrige_banco.py
```

## Problemas comuns

### "yt-dlp: No such file or directory"
-> O serviço não está usando o venv. Rode `sudo bash corrige_servico.sh`.

### Downloads vão para pasta local em vez do GDrive
-> O rclone não está montado. Monte antes de iniciar o serviço.

### Site responde mas não extrai m3u8
-> Os sites mudam de layout constantemente. Verifique `/api/health` e os logs.

### Pastas dos animes estão erradas
-> Rode `python corrige_banco.py` para corrigir todos os caminhos de uma vez.
