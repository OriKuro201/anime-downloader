# 🎬 Correção de Problemas de Reprodução no Jellyfin

## O Problema
Quando você baixa um episódio e tenta avançar no Jellyfin, ele "volta pro início". Isso acontece porque o arquivo de vídeo tem problemas de **indexação/timeline** que impedem o Jellyfin de fazer "seek" (pular para frente) corretamente.

## Causas
1. **Timestamps (PTS/DTS) descontinuos** - Cada frame do vídeo precisa de um timestamp sequencial
2. **Moov atom no final** - O "índice" do MP4 precisa estar no início do arquivo
3. **Capítulos mal formados** - Podem confundir o player
4. **Timestamps negativos** - Fazem o player resetar para zero

---

## ✅ Soluções Criadas

### 1. Para arquivos já baixados (modo manual)

Use o novo script interativo:

```bash
# Para um arquivo específico:
python3 verifica_e_corrige_navegacao.py "/home/usuario/animes/Episodio 01.mp4"

# Para uma pasta inteira:
python3 verifica_e_corrige_navegacao.py "/home/usuario/animes/"
```

Ou use o modo fácil:
```bash
./arruma_tudo.sh "/caminho/para/arquivo.mp4"
./arruma_tudo.sh "/caminho/para/pasta"
```

O script vai:
1. **Diagnosticar** o arquivo (duração, seek, timestamps, moov atom)
2. **Testar** se consegue navegar em diferentes pontos
3. **Aplicar correção** em 3 níveis se necessário:
   - Nível 1: Reparo rápido (sem re-encode) - **RÁPIDO**
   - Nível 2: Re-encode leve - **MÉDIO**
   - Nível 3: Re-encode completo - **LENTO mas EFETIVO**

### 2. Para arquivos já baixados (modo rápido/batch)

Se você já sabe que os arquivos estão com problema, use diretamente:

```bash
# Reparo rápido (recomendado primeiro):
python3 repara_timeline.py "arquivo.mp4" 1

# Se falhar, re-encode leve:
python3 repara_timeline.py "arquivo.mp4" 2

# Último recurso, re-encode completo:
python3 repara_timeline.py "arquivo.mp4" 3
```

### 3. Para novos downloads (automático)

O `downloader.py` foi **atualizado** para aplicar correções **durante o download**:

```python
# Agora o yt-dlp usa essas flags automaticamente:
--postprocessor-args "ffmpeg:-fflags +genpts+igndts+discardcorrupt 
                      -movflags +faststart 
                      -avoid_negative_ts make_zero"
```

Isso gera timestamps corretos e move o moov atom para o início durante o download.

### 4. Reparo após download (automático)

A função `_verificar_e_reparar_timeline()` foi melhorada:
- Agora **testa o seek** em 3 pontos diferentes (30s, 5min, 15min)
- Verifica **timestamps (PTS/DTS)**
- Aplica **3 níveis de reparo** se necessário
- Faz **backup** do original antes de substituir

---

## 🚀 Como Usar (Resumão)

### Para corrigir arquivos já baixados:

1. **Abra o Terminal** na pasta do baixador
2. **Execute um dos comandos**:

```bash
# Opcao A - Modo interativo (recomendado):
python3 verifica_e_corrige_navegacao.py "/caminho/para/pasta"

# Opcao B - Reparo rapido direto:
python3 repara_timeline.py "/caminho/para/arquivo.mp4" 1

# Opcao C - Execute o arruma_tudo.sh:
./arruma_tudo.sh "/caminho/para/pasta"
```

### Para novos downloads:

Só baixar normalmente! As correções agora são **automáticas** no `downloader.py`.

---

## 📋 Scripts Disponíveis

| Script | Uso | Quando Usar |
|--------|-----|-------------|
| `verifica_e_corrige_navegacao.py` | Diagnostica e corrige | Modo interativo, mostra diagnóstico completo |
| `repara_timeline.py` | Reparo direto | Já sabe que tem problema, quer corrigir rápido |
| `corrige_jellyfin.py` | Move moov atom | Apenas se o problema for só o moov |
| `remove_capitulos.py` | Remove capítulos | Se o problema for só capítulos |
| `verifica_jellyfin.py` | Verifica compatibilidade | Quer saber se o arquivo está OK |
| `diagnostico_video.py` | Diagnóstico geral | Para debug avançado |
| `arruma_tudo.sh` | Script shell | Modo mais fácil para usuários comuns |

---

## ⚙️ O que foi modificado no código

### `services/downloader.py`

1. **Linha ~959**: Adicionadas flags ao yt-dlp para gerar timestamps corretos durante download:
   ```python
   "--postprocessor-args", "ffmpeg:-fflags +genpts+igndts+discardcorrupt 
                           -movflags +faststart ..."
   ```

2. **Linha ~411-580**: Função `_verificar_e_reparar_timeline()` completamente reescrita:
   - Testa **seek** em múltiplos pontos
   - Verifica **timestamps**
   - Aplica **3 níveis de reparo**
   - Faz **backup** automático

### `repara_timeline.py`

- Reescrito com os mesmos 3 níveis de reparo
- Agora **testa seek** após cada reparo
- Só substitui se o arquivo ficou realmente navegável

### `verifica_e_corrige_navegacao.py` (NOVO)

- Script completo e interativo
- Diagnóstico visual com emojis
- Correção em múltiplos níveis
- Modo pasta (batch) ou arquivo único

---

## 🔄 Processo de Correção (níveis)

### Nível 1 - Reparo Rápido (sem re-encode)
```bash
ffmpeg -fflags +genpts+igndts+discardcorrupt -i input.mp4 -c copy -movflags +faststart output.mp4
```
- ✅ Rápido (minutos)
- ✅ Preserva qualidade original
- ⚠️ Nem sempre funciona para problemas graves

### Nível 2 - Re-encode Leve
```bash
ffmpeg -i input.mp4 -c:v libx264 -preset fast -crf 23 -c:a aac output.mp4
```
- ✅ Resolve problemas de timeline graves
- ⚠️ Perde qualidade mínima
- ⚠️ Demora mais (tempo depende do tamanho)

### Nível 3 - Re-encode Completo
```bash
ffmpeg -i input.mp4 -c:v libx264 -preset medium -crf 18 -profile:v high output.mp4
```
- ✅ Resolve quase todos os problemas
- ✅ Alta qualidade (CRF 18)
- ❌ Demora bastante

---

## 💡 Dicas

1. **Sempre teste no Jellyfin** após correção
2. **Os backups (.original.bak)** ficam na mesma pasta, pode apagar depois de confirmar que tá tudo OK
3. **Para animes novos**, não precisa fazer nada - o download já sai corrigido
4. **Se o nível 1 falhar**, tente o nível 2 ou 3

---

## 🐛 Se ainda não funcionar

1. Execute o diagnóstico completo:
   ```bash
   python3 diagnostico_video.py "arquivo.mp4"
   ```

2. Cole o resultado em um issue/mensagem para análise

---

## Resumindo

- ✅ **Downloads novos**: Corrigidos automaticamente
- ✅ **Arquivos antigos**: Use `verifica_e_corrige_navegacao.py` ou `arruma_tudo.sh`
- ✅ **Backup automático**: Arquivos `.original.bak` são criados antes de substituir
