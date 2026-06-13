#!/usr/bin/env python3
"""
Verifica e corrige arquivos MP4 com edit lists problemáticos no GDrive montado.
Uso: python3 corrige_edit_lists_gdrive.py <pasta_base>
"""
import sys
import os
import subprocess
import glob

def tem_edit_list_problema(caminho):
    """Verifica se o arquivo tem edit list que gera warnings no ffmpeg."""
    cmd = ['ffmpeg', '-v', 'warning', '-i', caminho, '-c', 'copy', '-f', 'null', '-']
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if 'edit list' in result.stderr.lower() or 'Missing key frame' in result.stderr:
            return True, result.stderr.strip()
        return False, None
    except subprocess.TimeoutExpired:
        return True, "timeout (arquivo lento no rclone)"
    except Exception as e:
        return False, None

def corrigir_arquivo(caminho):
    """Aplica reparo nível 1 (sem re-encode) para remover edit lists."""
    arquivo_temp = caminho + '.jellyfix.mp4'
    arquivo_backup = caminho + '.original.bak'
    
    cmd = [
        'ffmpeg', '-y',
        '-fflags', '+genpts+discardcorrupt',
        '-i', caminho,
        '-c', 'copy',
        '-map_chapters', '-1',
        '-movflags', '+faststart',
        '-avoid_negative_ts', 'make_zero',
        '-use_editlist', '0',
        '-max_muxing_queue_size', '9999',
        '-bsf:a', 'aac_adtstoasc',
        arquivo_temp
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if result.returncode == 0 and os.path.exists(arquivo_temp):
            tamanho_novo = os.path.getsize(arquivo_temp)
            if tamanho_novo > 50 * 1024 * 1024:
                os.rename(caminho, arquivo_backup)
                os.rename(arquivo_temp, caminho)
                return True, f"Corrigido ({tamanho_novo/1024/1024:.1f} MB)"
            else:
                os.remove(arquivo_temp)
                return False, "Arquivo corrigido muito pequeno"
        else:
            if os.path.exists(arquivo_temp):
                os.remove(arquivo_temp)
            return False, f"ffmpeg falhou: {result.stderr[:200]}"
    except subprocess.TimeoutExpired:
        if os.path.exists(arquivo_temp):
            os.remove(arquivo_temp)
        return False, "Timeout no reparo"
    except Exception as e:
        if os.path.exists(arquivo_temp):
            os.remove(arquivo_temp)
        return False, str(e)

def processar_pasta(pasta):
    arquivos = []
    for root, dirs, files in os.walk(pasta):
        for f in files:
            if f.lower().endswith('.mp4'):
                arquivos.append(os.path.join(root, f))
    print(f"Encontrados {len(arquivos)} arquivos MP4 em {pasta}")
    
    corrigidos = 0
    problemas = 0
    ja_ok = 0
    
    for idx, arquivo in enumerate(arquivos, 1):
        print(f"\n[{idx}/{len(arquivos)}] {os.path.basename(arquivo)}")
        tem_problema, msg = tem_edit_list_problema(arquivo)
        if tem_problema:
            problemas += 1
            print(f"  ⚠️ Problema detectado: {msg[:100]}")
            print(f"  🔧 Corrigindo...")
            ok, msg_corr = corrigir_arquivo(arquivo)
            if ok:
                print(f"  ✅ {msg_corr}")
                corrigidos += 1
            else:
                print(f"  ❌ Falha: {msg_corr}")
        else:
            print(f"  ✅ OK (sem edit list problemático)")
            ja_ok += 1
    
    print(f"\n{'='*60}")
    print(f"RESUMO:")
    print(f"  Total: {len(arquivos)}")
    print(f"  Já OK: {ja_ok}")
    print(f"  Problemas detectados: {problemas}")
    print(f"  Corrigidos: {corrigidos}")
    print(f"{'='*60}")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python3 corrige_edit_lists_gdrive.py <pasta_base>")
        print(f"\nExemplo:")
        print(f'  python3 corrige_edit_lists_gdrive.py "/mnt/gdrive/Dragflix/Lançamentos atuais"')
        sys.exit(1)
    
    pasta = sys.argv[1]
    if not os.path.isdir(pasta):
        print(f"Pasta não encontrada: {pasta}")
        sys.exit(1)
    
    processar_pasta(pasta)
