"""Pasta onde ficam as tabelas (.csv) e o mapa_uf.json.

Rodando normalmente (.py/.pyc): a pasta deste script.
Rodando como executável (PyInstaller ou Nuitka): a pasta do .exe.
"""
import os
import sys


def _empacotado():
    """True quando rodando como executável compilado (PyInstaller ou Nuitka)."""
    if getattr(sys, 'frozen', False):           # PyInstaller (e Nuitka recente)
        return True
    if '__compiled__' in globals():             # Nuitka
        return True
    exe = os.path.basename(sys.executable or '').lower()
    return 'python' not in exe                   # executável próprio (ex.: analisa.exe)


def pasta_base():
    if _empacotado():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


# ----------------------------------------------------------------------------
# Geração distribuída (MMGD = GD solar, OMGD = outras GD)
# ----------------------------------------------------------------------------
# INCLUIR_GD = True: a GD entra em TODAS as contas, inclusive no vertimento renovável (vergnd), na
# classificação gargalo x excesso, nos balanços, nos gráficos por tecnologia e nas apresentações.
# INCLUIR_GD = False: o vertimento da GD fica de fora (como até a v16); a geração dela sempre conta.
INCLUIR_GD = True
TECS_GD = ('GD Solar', 'Outras GD')
TXT_GD = 'com GD' if INCLUIR_GD else 'sem GD'
TXT_GD_LONGO = ('com a geração distribuída (MMGD/OMGD)' if INCLUIR_GD
                else 'sem a geração distribuída (MMGD/OMGD)')


def eh_gd(nome, tecnologia=''):
    """True para usina de geração distribuída (pela tecnologia da tabela ou pelo prefixo MMGD/OMGD do nome)."""
    return tecnologia in TECS_GD or str(nome).strip().upper().startswith(('MMGD', 'OMGD'))


def fora_do_vertimento(nome, tecnologia=''):
    """True se o vertimento desta usina deve ficar fora das contas (só a GD, e só se INCLUIR_GD = False)."""
    return (not INCLUIR_GD) and eh_gd(nome, tecnologia)
TXT_GD_METODO = ('• A geração distribuída (MMGD/OMGD) ENTRA no vertimento e em todas as contas (no deck ela tem custo '
                 'de corte 11 $/MWh, contra 10 das centralizadas).' if INCLUIR_GD else
                 '• A geração distribuída (MMGD/OMGD) fica fora do vertimento: na operação real ela não é cortada '
                 '(no deck tem custo de corte 11 $/MWh, contra 10 das centralizadas).')
TXT_GD_METODO_CURTO = ('• A geração distribuída (MMGD/OMGD) entra no vertimento, como as outras renováveis.' if INCLUIR_GD
                       else '• A geração distribuída (MMGD/OMGD) fica fora: na operação real ela não é cortada.')
