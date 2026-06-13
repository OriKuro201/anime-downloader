#!/usr/bin/env python3
"""
Corrige resoluções trocadas/invertidas no banco de dados
Detecta quando width e height estão invertidos e corrige

Uso: python corrige_resolucoes_banco.py
"""

import sys
import os

# Adiciona o diretório raiz do projeto ao path (funciona em qualquer SO)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from database.models import DatabaseManager
import subprocess

def verificar_resolucao_real(arquivo):
    """Verifica a resolução real do arquivo."""
    if not os.path.exists(arquivo):
        return None
    
    try:
        cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
               '-show_entries', 'stream=width,height', '-of', 'csv=p=0', arquivo]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode == 0:
            res = result.stdout.strip()
            if 'x' in res:
                parts = res.split('x')
                if len(parts) == 2:
                    w, h = int(parts[0]), int(parts[1])
                    # Verifica se parece correto
                    aspect = w / h if h > 0 else 0
                    # Se aspecto for estranho (< 0.7 ou > 2.5), pode estar trocado
                    if 0.5 <= aspect <= 3.0:
                        return f"{w}x{h}"
                    else:
                        # Tenta inverter
                        aspect_inv = h / w if w > 0 else 0
                        if 0.5 <= aspect_inv <= 3.0:
                            return f"{h}x{w}"
                        else:
                            return f"{w}x{h}"  # Retorna original mesmo estranho
        return None
    except Exception as e:
        print(f"  Erro ao verificar: {e}")
        return None

def main():
    print(f"\n{'='*70}")
    print(f"CORREÇÃO DE RESOLUÇÕES NO BANCO")
    print(f"{'='*70}\n")
    
    db = DatabaseManager()
    
    # Busca todos os episódios completos
    conn = db._get_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT e.id, e.numero, e.resolucao, e.tamanho_mb, a.nome, a.pasta_destino, a.temporada
        FROM episodios e
        JOIN animes a ON e.anime_id = a.id
        WHERE e.status_download = 'completo' AND e.resolucao IS NOT NULL
    """)
    
    episodios = cursor.fetchall()
    print(f"Encontrados {len(episodios)} episódios completos com resolução\n")
    
    corrigidos = 0
    problema = 0
    ok = 0
    
    for ep_id, num, res, tam, nome, pasta, temp in episodios:
        if not res or 'x' not in res:
            continue
        
        # Parse resolução
        try:
            w_str, h_str = res.split('x')
            w, h = int(float(w_str)), int(float(h_str))
        except:
            continue
        
        # Verifica se parece estranho
        aspect = w / h if h > 0 else 0
        
        # Resoluções comuns válidas
        resolucoes_comuns = [
            (1920, 1080), (1280, 720), (854, 480), (640, 360),
            (2560, 1440), (3840, 2160), (720, 480), (640, 480)
        ]
        
        # Verifica se está "próximo" de uma resolução comum mas trocado
        invertido_parece_ok = False
        for rw, rh in resolucoes_comuns:
            # Se inverter parece mais correto...
            if abs(h - rw) < 100 and abs(w - rh) < 100 and not (abs(w - rw) < 100 and abs(h - rh) < 100):
                invertido_parece_ok = True
                break
        
        if invertido_parece_ok or aspect < 0.7 or aspect > 2.5:
            problema += 1
            print(f"⚠️ EP {num} de '{nome}': {w}x{h} (aspecto: {aspect:.2f})")
            
            # Tenta encontrar o arquivo e verificar a resolução real
            if pasta:
                temp_fmt = temp.zfill(2) if temp.isdigit() else temp
                ep_fmt = str(num).zfill(2)
                arquivo_candidato = os.path.join(pasta, f"{nome} - S{temp_fmt}E{ep_fmt}.mp4")
                
                if os.path.exists(arquivo_candidato):
                    print(f"   📁 Arquivo encontrado: {os.path.basename(arquivo_candidato)}")
                    res_real = verificar_resolucao_real(arquivo_candidato)
                    
                    if res_real:
                        w_real, h_real = res_real.split('x')
                        print(f"   🔍 Resolução real: {res_real}")
                        
                        # Confirma se é diferente do banco
                        if res_real != res:
                            print(f"   ✅ CORRIGINDO: {res} → {res_real}")
                            cursor.execute(
                                "UPDATE episodios SET resolucao = ? WHERE id = ?",
                                (res_real, ep_id)
                            )
                            corrigidos += 1
                        else:
                            print(f"   ℹ️  Já está correto")
                            ok += 1
                    else:
                        # Se não conseguiu verificar, mas parece invertido, inverte
                        print(f"   🔄 Assumindo invertido: {w}x{h} → {h}x{w}")
                        cursor.execute(
                            "UPDATE episodios SET resolucao = ? WHERE id = ?",
                            (f"{h}x{w}", ep_id)
                        )
                        corrigidos += 1
                else:
                    print(f"   📁 Arquivo não encontrado em: {arquivo_candidato}")
                    print(f"   🔄 Assumindo invertido: {w}x{h} → {h}x{w}")
                    cursor.execute(
                        "UPDATE episodios SET resolucao = ? WHERE id = ?",
                        (f"{h}x{w}", ep_id)
                    )
                    corrigidos += 1
            else:
                print(f"   🔄 Sem pasta, invertendo: {w}x{h} → {h}x{w}")
                cursor.execute(
                    "UPDATE episodios SET resolucao = ? WHERE id = ?",
                    (f"{h}x{w}", ep_id)
                )
                corrigidos += 1
        else:
            ok += 1
    
    conn.commit()
    conn.close()
    
    print(f"\n{'='*70}")
    print(f"RESUMO")
    print(f"{'='*70}")
    print(f"Total analisados: {len(episodios)}")
    print(f"Já OK: {ok}")
    print(f"Problemas detectados: {problema}")
    print(f"Corrigidos: {corrigidos}")
    print(f"{'='*70}\n")

if __name__ == '__main__':
    main()
