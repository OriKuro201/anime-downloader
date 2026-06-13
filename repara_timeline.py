#!/usr/bin/env python3
"""
Repara arquivos de vídeo com problemas de indexação/timeline
Isso resolve o problema de "volta pro começo" no Jellyfin

Uso: python repara_timeline.py <arquivo.mp4> [nivel]
  nivel: 1=Reparo rápido, 2=Re-encode leve, 3=Re-encode completo
"""

import sys
import os
import subprocess
import shutil


def testar_seek(arquivo, pontos=None):
    """Testa se é possível fazer seek em vários pontos do vídeo."""
    if pontos is None:
        pontos = ['00:30', '05:00', '10:00', '15:00', '20:00']
    
    resultados = []
    for ponto in pontos:
        cmd = [
            'ffmpeg', '-y', '-v', 'error',
            '-ss', ponto,
            '-i', arquivo,
            '-t', '1',
            '-f', 'null',
            '-'
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        resultados.append((ponto, result.returncode == 0))
    
    return all(r[1] for r in resultados), resultados


def verificar_duracao(arquivo):
    """Verifica a duração do arquivo."""
    cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
           '-of', 'default=noprint_wrappers=1:nokey=1', arquivo]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    
    if result.returncode == 0:
        try:
            duracao = float(result.stdout.strip())
            return duracao, duracao / 60
        except:
            pass
    return None, None


def verificar_timeline(arquivo):
    """Verifica se o arquivo tem timeline correta usando múltiplos testes."""
    print(f"\n🔍 Verificando: {arquivo}")
    print(f"{'─'*60}")
    
    tamanho_mb = os.path.getsize(arquivo) / (1024 * 1024)
    print(f"📁 Tamanho: {tamanho_mb:.1f} MB")
    
    # Teste 1: Duração
    duracao_seg, duracao_min = verificar_duracao(arquivo)
    if duracao_seg:
        print(f"⏱️  Duração: {duracao_min:.1f} minutos")
        if duracao_seg < 60:
            print("   ⚠️ DURAÇÃO MUITO CURTA!")
            duracao_ok = False
        elif duracao_seg > 3600:
            print("   ⚠️ DURAÇÃO MUITO LONGA!")
            duracao_ok = False
        else:
            print("   ✅ Duração OK")
            duracao_ok = True
    else:
        print("   ❌ Não foi possível determinar duração")
        duracao_ok = False
    
    # Teste 2: Seek (mais importante para Jellyfin)
    print(f"\n🔍 Testando navegação (seek):")
    seek_ok, resultados = testar_seek(arquivo)
    for ponto, sucesso in resultados:
        status = "✅" if sucesso else "❌"
        print(f"   {status} Seek em {ponto}: {'OK' if sucesso else 'FALHOU'}")
    
    if not seek_ok:
        print(f"   ❌ PROBLEMA DETECTADO: Navegação quebrada!")
    
    return duracao_ok and seek_ok


def reparar_nivel_1(arquivo):
    """Reparo rápido sem re-encode."""
    print(f"\n🔧 NÍVEL 1: Reparo rápido (sem re-encode)")
    print(f"{'─'*60}")
    
    arquivo_temp = arquivo + '.reparado.mp4'
    
    cmd = [
        'ffmpeg', '-y',
        '-thread_queue_size', '4096',
        '-fflags', '+genpts+igndts+discardcorrupt',
        '-i', arquivo,
        '-c', 'copy',
        '-map_chapters', '-1',
        '-movflags', '+faststart',
        '-avoid_negative_ts', 'make_zero',
        '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
        '-max_muxing_queue_size', '9999',
        '-bsf:a', 'aac_adtstoasc',
        arquivo_temp
    ]
    
    print(f"Executando ffmpeg...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    
    if result.returncode != 0:
        print(f"❌ ffmpeg falhou: {result.stderr[:200]}")
        return None
    
    if not os.path.exists(arquivo_temp):
        return None
    
    # Testa seek no arquivo reparado
    seek_ok, _ = testar_seek(arquivo_temp)
    
    if seek_ok:
        tamanho_mb = os.path.getsize(arquivo_temp) / (1024 * 1024)
        if tamanho_mb > 50:
            print(f"✅ Reparo nível 1 funcionou! ({tamanho_mb:.1f} MB)")
            return arquivo_temp
    
    os.remove(arquivo_temp)
    return None


def reparar_nivel_2(arquivo):
    """Re-encode leve."""
    print(f"\n🔧 NÍVEL 2: Re-encode leve")
    print(f"{'─'*60}")
    
    arquivo_temp = arquivo + '.reencode.mp4'
    
    cmd = [
        'ffmpeg', '-y',
        '-i', arquivo,
        '-c:v', 'libx264',
        '-preset', 'fast',
        '-crf', '23',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-movflags', '+faststart',
        '-pix_fmt', 'yuv420p',
        '-fflags', '+genpts',
        '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
        '-max_muxing_queue_size', '9999',
        arquivo_temp
    ]
    
    print(f"Executando ffmpeg re-encode (isso pode demorar)...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    
    if result.returncode != 0:
        print(f"❌ ffmpeg falhou: {result.stderr[:200]}")
        return None
    
    if not os.path.exists(arquivo_temp):
        return None
    
    seek_ok, _ = testar_seek(arquivo_temp)
    
    if seek_ok:
        tamanho_mb = os.path.getsize(arquivo_temp) / (1024 * 1024)
        if tamanho_mb > 50:
            print(f"✅ Reparo nível 2 funcionou! ({tamanho_mb:.1f} MB)")
            return arquivo_temp
    
    os.remove(arquivo_temp)
    return None


def reparar_nivel_3(arquivo):
    """Re-encode completo."""
    print(f"\n🔧 NÍVEL 3: Re-encode completo")
    print(f"{'─'*60}")
    
    arquivo_temp = arquivo + '.reencode_full.mp4'
    
    cmd = [
        'ffmpeg', '-y',
        '-i', arquivo,
        '-c:v', 'libx264',
        '-preset', 'medium',
        '-crf', '18',
        '-c:a', 'aac',
        '-b:a', '256k',
        '-movflags', '+faststart',
        '-pix_fmt', 'yuv420p',
        '-profile:v', 'high',
        '-level', '4.1',
        '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
        '-max_muxing_queue_size', '9999',
        arquivo_temp
    ]
    
    print(f"Executando ffmpeg re-encode completo (isso vai demorar)...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    
    if result.returncode != 0:
        print(f"❌ ffmpeg falhou: {result.stderr[:200]}")
        return None
    
    if not os.path.exists(arquivo_temp):
        return None
    
    seek_ok, _ = testar_seek(arquivo_temp)
    
    if seek_ok:
        tamanho_mb = os.path.getsize(arquivo_temp) / (1024 * 1024)
        if tamanho_mb > 50:
            print(f"✅ Reparo nível 3 funcionou! ({tamanho_mb:.1f} MB)")
            return arquivo_temp
    
    os.remove(arquivo_temp)
    return None


def substituir_arquivo(arquivo_original, arquivo_reparado):
    """Faz backup e substitui o arquivo original."""
    arquivo_backup = arquivo_original + '.original.bak'
    
    try:
        shutil.move(arquivo_original, arquivo_backup)
        shutil.move(arquivo_reparado, arquivo_original)
        print(f"✅ Arquivo substituído!")
        print(f"   Backup: {arquivo_backup}")
        print(f"   Reparado: {arquivo_original}")
        return True
    except Exception as e:
        print(f"❌ Erro ao substituir: {e}")
        return False


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    
    arquivo = sys.argv[1]
    nivel = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    
    if not os.path.exists(arquivo):
        print(f"❌ Arquivo não encontrado: {arquivo}")
        sys.exit(1)
    
    print(f"\n{'='*60}")
    print(f"REPARAÇÃO DE TIMELINE PARA JELLYFIN")
    print(f"{'='*60}")
    print(f"Arquivo: {arquivo}")
    
    # Verifica se precisa reparar
    if nivel == 0:
        esta_ok = verificar_timeline(arquivo)
        if esta_ok:
            print(f"\n✅ Arquivo parece OK! Nenhum reparo necessário.")
            sys.exit(0)
        print(f"\n⚠️ Problemas detectados, iniciando reparo...")
        nivel_inicial = 1
    else:
        nivel_inicial = nivel
    
    # Tenta reparos
    arquivo_reparado = None
    
    if nivel_inicial <= 1:
        arquivo_reparado = reparar_nivel_1(arquivo)
        if arquivo_reparado:
            if substituir_arquivo(arquivo, arquivo_reparado):
                print(f"\n{'='*60}")
                print(f"✅ REPARO NÍVEL 1 CONCLUÍDO!")
                print(f"{'='*60}")
                sys.exit(0)
    
    if nivel_inicial <= 2:
        arquivo_reparado = reparar_nivel_2(arquivo)
        if arquivo_reparado:
            if substituir_arquivo(arquivo, arquivo_reparado):
                print(f"\n{'='*60}")
                print(f"✅ REPARO NÍVEL 2 CONCLUÍDO!")
                print(f"{'='*60}")
                sys.exit(0)
    
    if nivel_inicial <= 3:
        arquivo_reparado = reparar_nivel_3(arquivo)
        if arquivo_reparado:
            if substituir_arquivo(arquivo, arquivo_reparado):
                print(f"\n{'='*60}")
                print(f"✅ REPARO NÍVEL 3 CONCLUÍDO!")
                print(f"{'='*60}")
                sys.exit(0)
    
    print(f"\n{'='*60}")
    print(f"❌ NÃO FOI POSSÍVEL REPARAR O ARQUIVO")
    print(f"{'='*60}")
    sys.exit(1)
