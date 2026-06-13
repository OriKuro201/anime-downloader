#!/usr/bin/env python3
"""
Verifica e corrige problemas de navegação (seek) em arquivos MP4 para Jellyfin.
Este script detecta o problema de "voltar pro início" e aplica correções.

Uso: python verifica_e_corrige_navegacao.py <arquivo.mp4> ou <pasta>
"""

import sys
import os
import subprocess
import glob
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
        sucesso = result.returncode == 0
        resultados.append((ponto, sucesso, result.stderr if not sucesso else ''))
    
    return resultados


def verificar_timestamps(arquivo):
    """Verifica se os timestamps do arquivo estão corretos."""
    cmd = [
        'ffprobe', '-v', 'error',
        '-select_streams', 'v:0',
        '-show_entries', 'frame=pts,dts,pkt_pts_time,pkt_dts_time',
        '-of', 'csv=p=0',
        '-read_intervals', '%+3',
        arquivo
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return result.returncode == 0 and result.stdout.strip()


def verificar_moov_atom(arquivo):
    """Verifica se o moov atom está no início do arquivo."""
    with open(arquivo, 'rb') as f:
        # Lê os primeiros 100KB
        header = f.read(100 * 1024)
        
        # Procura moov
        if b'moov' in header[:50 * 1024]:
            return True, "início"
        elif b'moov' in header:
            return True, "próximo ao início"
        else:
            # Procura no final
            f.seek(-100 * 1024, 2)
            end = f.read()
            if b'moov' in end:
                return False, "final"
            return False, "não encontrado"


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


def diagnosticar_arquivo(arquivo):
    """Faz diagnóstico completo do arquivo."""
    print(f"\n{'='*70}")
    print(f"DIAGNÓSTICO: {os.path.basename(arquivo)}")
    print(f"{'='*70}")
    
    if not os.path.exists(arquivo):
        print("❌ Arquivo não existe!")
        return None
    
    tamanho_mb = os.path.getsize(arquivo) / (1024 * 1024)
    print(f"📁 Tamanho: {tamanho_mb:.1f} MB")
    
    # Verifica duração
    duracao_seg, duracao_min = verificar_duracao(arquivo)
    if duracao_seg:
        print(f"⏱️  Duração: {duracao_min:.1f} minutos ({duracao_seg:.0f} segundos)")
        if duracao_seg < 60:
            print("   ⚠️ DURAÇÃO MUITO CURTA!")
        elif duracao_seg > 3600:
            print("   ⚠️ DURAÇÃO MUITO LONGA!")
    else:
        print("   ❌ Não foi possível determinar duração")
    
    # Verifica moov atom
    moov_ok, moov_pos = verificar_moov_atom(arquivo)
    print(f"\n📦 Moov atom: {moov_pos}")
    if not moov_ok:
        print("   ❌ Moov atom no final pode causar buffering!")
    
    # Verifica timestamps
    timestamps_ok = verificar_timestamps(arquivo)
    print(f"\n🕐 Timestamps: {'✅ OK' if timestamps_ok else '❌ PROBLEMA DETECTADO'}")
    
    # Testa seek
    print(f"\n🔍 Testando navegação (seek):")
    seek_resultados = testar_seek(arquivo)
    seek_ok = all(r[1] for r in seek_resultados)
    
    for ponto, sucesso, erro in seek_resultados:
        status = "✅" if sucesso else "❌"
        print(f"   {status} Seek em {ponto}: {'OK' if sucesso else 'FALHOU'}")
        if erro:
            print(f"      Erro: {erro[:80]}")
    
    # Resumo
    print(f"\n{'─'*70}")
    print("RESUMO:")
    
    problemas = []
    if not seek_ok:
        problemas.append("Navegação quebrada (seek falha)")
    if not moov_ok:
        problemas.append("Moov atom no final")
    if not timestamps_ok:
        problemas.append("Timestamps corrompidos")
    if duracao_seg and (duracao_seg < 60 or duracao_seg > 3600):
        problemas.append("Duração suspeita")
    
    if problemas:
        print("❌ PROBLEMAS ENCONTRADOS:")
        for p in problemas:
            print(f"   - {p}")
        return False
    else:
        print("✅ Arquivo parece estar OK!")
        return True


def corrigir_arquivo(arquivo, nivel=1):
    """Tenta corrigir o arquivo usando diferentes níveis de reparo."""
    arquivo_temp = arquivo + '.corrigido.mp4'
    
    if nivel == 1:
        print(f"\n🔧 Nível 1: Reparo rápido (sem re-encode)...")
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
    elif nivel == 2:
        print(f"\n🔧 Nível 2: Re-encode leve...")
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
    else:
        print(f"\n🔧 Nível 3: Re-encode completo...")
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
    
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    
    if result.returncode != 0:
        print(f"   ❌ ffmpeg falhou: {result.stderr[:200]}")
        if os.path.exists(arquivo_temp):
            os.remove(arquivo_temp)
        return False
    
    if not os.path.exists(arquivo_temp):
        print("   ❌ Arquivo de saída não foi criado")
        return False
    
    # Verifica tamanho
    tamanho_mb = os.path.getsize(arquivo_temp) / (1024 * 1024)
    if tamanho_mb < 50:
        print(f"   ❌ Arquivo muito pequeno ({tamanho_mb:.1f} MB)")
        os.remove(arquivo_temp)
        return False
    
    # Testa se o arquivo corrigido funciona
    print(f"   📋 Verificando arquivo corrigido ({tamanho_mb:.1f} MB)...")
    seek_resultados = testar_seek(arquivo_temp)
    seek_ok = all(r[1] for r in seek_resultados)
    
    if seek_ok:
        print(f"   ✅ Seek funcionando no arquivo corrigido!")
        return True
    else:
        print(f"   ❌ Seek ainda falha após correção")
        os.remove(arquivo_temp)
        return False


def processar_arquivo(arquivo):
    """Processa um único arquivo: diagnostica e corrige se necessário."""
    # Diagnóstico
    esta_ok = diagnosticar_arquivo(arquivo)
    
    if esta_ok:
        print("\n✅ Arquivo não precisa de correção")
        return True
    
    # Pergunta se quer corrigir
    print(f"\n{'='*70}")
    resposta = input("Deseja tentar corrigir o arquivo? (s/n): ").strip().lower()
    
    if resposta not in ('s', 'sim', 'y', 'yes'):
        print("⏭️  Pulando arquivo")
        return False
    
    # Tenta correção nível 1
    arquivo_temp = arquivo + '.corrigido.mp4'
    
    if corrigir_arquivo(arquivo, nivel=1):
        # Faz backup e substitui
        try:
            arquivo_backup = arquivo + '.original.bak'
            shutil.move(arquivo, arquivo_backup)
            shutil.move(arquivo_temp, arquivo)
            print(f"\n✅ ARQUIVO CORRIGIDO!")
            print(f"   Original: {arquivo_backup}")
            print(f"   Corrigido: {arquivo}")
            return True
        except Exception as e:
            print(f"\n❌ Erro ao substituir arquivo: {e}")
            if os.path.exists(arquivo_temp):
                os.remove(arquivo_temp)
            return False
    
    # Tenta nível 2
    print(f"\n⚠️ Nível 1 falhou, tentando nível 2...")
    if corrigir_arquivo(arquivo, nivel=2):
        try:
            arquivo_backup = arquivo + '.original.bak'
            shutil.move(arquivo, arquivo_backup)
            shutil.move(arquivo_temp, arquivo)
            print(f"\n✅ ARQUIVO CORRIGIDO COM RE-ENCODE!")
            return True
        except Exception as e:
            print(f"\n❌ Erro: {e}")
            return False
    
    # Tenta nível 3 (último recurso)
    print(f"\n⚠️ Nível 2 falhou, tentando nível 3 (mais lento)...")
    if corrigir_arquivo(arquivo, nivel=3):
        try:
            arquivo_backup = arquivo + '.original.bak'
            shutil.move(arquivo, arquivo_backup)
            shutil.move(arquivo_temp, arquivo)
            print(f"\n✅ ARQUIVO CORRIGIDO COM RE-ENCODE COMPLETO!")
            return True
        except Exception as e:
            print(f"\n❌ Erro: {e}")
            return False
    
    print(f"\n❌ Não foi possível corrigir o arquivo")
    return False


def processar_pasta(pasta):
    """Processa todos os MP4 em uma pasta."""
    print(f"\n{'='*70}")
    print(f"PROCESSANDO PASTA: {pasta}")
    print(f"{'='*70}")
    
    # Encontra todos os MP4
    padrao = os.path.join(pasta, '**', '*.mp4')
    arquivos = glob.glob(padrao, recursive=True)
    
    # Filtra arquivos temporários/backups
    arquivos = [f for f in arquivos 
                if not any(x in f for x in ['.original.', '.corrigido.', '.reparado.', '.bak.', '.nochapters.'])]
    
    print(f"\n📁 Encontrados {len(arquivos)} arquivos MP4")
    
    if not arquivos:
        return
    
    # Pergunta se quer processar todos
    resposta = input("\nProcessar todos automaticamente? (s/n): ").strip().lower()
    auto = resposta in ('s', 'sim', 'y', 'yes')
    
    corrigidos = 0
    pulados = 0
    falhas = 0
    
    for i, arquivo in enumerate(arquivos, 1):
        print(f"\n{'='*70}")
        print(f"[{i}/{len(arquivos)}] {os.path.basename(arquivo)}")
        print(f"{'='*70}")
        
        if auto:
            # Modo automático: só corrige se detectar problema
            esta_ok = diagnosticar_arquivo(arquivo)
            if esta_ok:
                pulados += 1
                continue
            
            # Tenta correção nível 1
            arquivo_temp = arquivo + '.corrigido.mp4'
            if corrigir_arquivo(arquivo, nivel=1):
                try:
                    arquivo_backup = arquivo + '.original.bak'
                    shutil.move(arquivo, arquivo_backup)
                    shutil.move(arquivo_temp, arquivo)
                    print(f"✅ Corrigido!")
                    corrigidos += 1
                except:
                    falhas += 1
            else:
                falhas += 1
        else:
            # Modo manual
            if processar_arquivo(arquivo):
                corrigidos += 1
            else:
                if input("\nContinuar com próximo arquivo? (s/n): ").lower() not in ('s', 'sim'):
                    break
    
    # Resumo
    print(f"\n{'='*70}")
    print("RESUMO FINAL")
    print(f"{'='*70}")
    print(f"Total: {len(arquivos)}")
    print(f"Corrigidos: {corrigidos}")
    print(f"Pulados (OK): {pulados}")
    print(f"Falhas: {falhas}")
    print(f"{'='*70}\n")


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        print("\nExemplos:")
        print(r'  python3 verifica_e_corrige_navegacao.py "/home/usuario/animes/arquivo.mp4"')
        print(r'  python3 verifica_e_corrige_navegacao.py "/home/usuario/animes/"')
        sys.exit(1)
    
    caminho = sys.argv[1]
    
    if os.path.isfile(caminho):
        processar_arquivo(caminho)
    elif os.path.isdir(caminho):
        processar_pasta(caminho)
    else:
        print(f"❌ Caminho não encontrado: {caminho}")
        sys.exit(1)
