# src/cogsd_escala/app.py
"""Aplicação principal - COGSD Escala"""

import streamlit as st
from datetime import date, datetime, timedelta
from collections import defaultdict
import pandas as pd
import json
import plotly.express as px
import plotly.graph_objects as go
import uuid

# Imports do projeto
from cogsd_escala.core.models import Trabalhador, Usuario, Escala, Ocorrencia, DiaEspecial
from cogsd_escala.core.rules import RegrasFrequencia, RegraArt12, RegrasFerias
from cogsd_escala.services.calendar_service import CalendarService
from cogsd_escala.services.log_service import LogService
from cogsd_escala.infrastructure.supabase_repository import SupabaseRepository
from cogsd_escala.config.auth import (
    gerar_hash_senha, verificar_senha, gerar_senha_temporaria,
    is_logado, get_usuario_logado, get_role,
    is_admin, is_editor, fazer_login, fazer_logout
)
from cogsd_escala.services.export_service import ExportService
from cogsd_escala.services.ferias_service import FeriasService

# ============================================
# CONFIGURAÇÃO
# ============================================
st.set_page_config(
    page_title="COGSD Escala",
    page_icon="📋",
    layout="wide",
)


@st.cache_resource
def get_repo():
    return SupabaseRepository()


repo = get_repo()
export_service = ExportService(repo)
ferias_service = FeriasService(repo)
log = LogService(repo)

# ============================================
# CACHE DE LEITURA
# ============================================
@st.cache_data(ttl=None)
def get_trabalhadores(apenas_ativos=False):
    return repo.listar_trabalhadores(apenas_ativos=apenas_ativos)


@st.cache_data(ttl=None)
def get_usuarios():
    return repo.listar_usuarios()


@st.cache_data(ttl=None)
def get_escalas_mes(ano, mes):
    return repo.listar_escalas_do_mes(ano, mes)


@st.cache_data(ttl=None)
def get_dias_especiais(ano):
    return repo.listar_dias_especiais(ano=ano)


@st.cache_data(ttl=None)
def get_atos_normativos(ano=None, apenas_ativos=True):
    return repo.listar_atos_normativos(ano=ano, apenas_ativos=apenas_ativos)


def limpar_cache():
    """Limpa todo o cache de leitura"""
    st.cache_data.clear()


# ============================================
# LOG ASSÍNCRONO (FILA)
# ============================================
def log_async(acao: str, entidade: str, entidade_id=None,
              dados_anteriores=None, dados_novos=None):
    """Adiciona log à fila (processado no próximo rerun)"""
    if "log_queue" not in st.session_state:
        st.session_state["log_queue"] = []
    st.session_state["log_queue"].append({
        "acao": acao,
        "entidade": entidade,
        "entidade_id": entidade_id,
        "dados_anteriores": dados_anteriores,
        "dados_novos": dados_novos,
    })


def processar_logs_pendentes():
    """Processa logs pendentes em lote"""
    if "log_queue" not in st.session_state:
        return
    fila = st.session_state["log_queue"]
    if not fila:
        return
    for item in fila:
        try:
            log.registrar(
                item["acao"], item["entidade"], item["entidade_id"],
                item["dados_anteriores"], item["dados_novos"]
            )
        except Exception:
            pass
    st.session_state["log_queue"] = []


# ============================================
# CSS
# ============================================
st.markdown("""
<style>
    .stApp { background: linear-gradient(135deg, #f5f7fa, #e4e8eb); }
    .header-title { text-align:center; color:#2c3e50; font-size:2.5em; font-weight:bold; margin-bottom:0; }
    .header-subtitle { text-align:center; color:#7f8c8d; font-size:1.1em; margin-top:0; }
    /* ============================================
       DIA ATUAL - DESTAQUE COM ANIMAÇÃO
       ============================================ */
    @keyframes pulse-dia-hoje {
        0%, 100% {
            outline-color: #00E5FF;
            box-shadow: 0 0 0 0 rgba(0, 229, 255, 0.7),
                        0 0 20px 4px rgba(0, 229, 255, 0.4);
        }
        50% {
            outline-color: #7FFF00;
            box-shadow: 0 0 0 6px rgba(127, 255, 0, 0.3),
                        0 0 30px 8px rgba(127, 255, 0, 0.5);
        }
    }

    /* ============================================
       TRABALHADOR NÃO ESCALADO (SOMBRA)
       ============================================ */
    .trab-sombra {
        background: #94a3b8 !important;
        color: #cbd5e1 !important;
        border-radius: 5px;
        padding: 3px 6px;
        margin: 2px 0;
        font-size: 0.85em;
        font-weight: 400;
        display: flex;
        justify-content: space-between;
        align-items: center;
        opacity: 0.8;
        border: 1px dashed #e2e8f0;
    }
    
    /* ============================================
       DESTAQUE DO PRÓPRIO TRABALHADOR
       ============================================ */
    @keyframes pulse-meu-nome {
        0%, 100% {
            outline-color: #FFD700;
            box-shadow: 0 0 0 0 rgba(255, 215, 0, 0.6);
        }
        50% {
            outline-color: #FFA500;
            box-shadow: 0 0 0 4px rgba(255, 165, 0, 0.4);
        }
    }
    
    .meu-turno {
        outline: 2px solid #7FFF00 !important;
        outline-offset: 1px !important;
        animation: pulse-meu-nome 1.5s ease-in-out infinite !important;
        font-weight: bold !important;
    }
    
    .meu-turno::after {
        content: " 👈";
        font-size: 0.85em;
    }
    
    .dia-hoje {
        outline: 4px solid #00E5FF !important;
        outline-offset: 3px !important;
        animation: pulse-dia-hoje 2s ease-in-out infinite !important;
        transform: scale(1.03);
        position: relative;
        z-index: 10;
    }
    
    .dia-hoje .badge-hoje {
        position: absolute;
        bottom: -10px;
        right: -8px;
        background: linear-gradient(135deg, #00E5FF, #7FFF00);
        color: #000;
        font-size: 0.65em;
        font-weight: bold;
        padding: 3px 8px;
        border-radius: 10px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.3);
        z-index: 11;
        animation: pulse-badge 2s ease-in-out infinite;
    }
    
    @keyframes pulse-badge {
        0%, 100% { transform: scale(1); }
        50% { transform: scale(1.1); }
    }
    .card { background:white; border-radius:12px; padding:15px; margin:8px 0;
            box-shadow:0 2px 8px rgba(0,0,0,0.1); border-left:5px solid; }
</style>
""", unsafe_allow_html=True)


# ============================================
# TELA DE LOGIN
# ============================================
def tela_login():
    st.markdown('<h1 class="header-title">📋 COGSD Escala</h1>', unsafe_allow_html=True)
    st.markdown('<p class="header-subtitle">Sistema de Gestão de Escala</p>', unsafe_allow_html=True)
    st.markdown("---")

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("### 🔐 Login")

        with st.form("form_login"):
            email = st.text_input("E-mail")
            senha = st.text_input("Senha", type="password")
            entrar = st.form_submit_button("Entrar", use_container_width=True)

            if entrar:
                if not email or not senha:
                    st.error("Preencha e-mail e senha!")
                else:
                    usuario = repo.buscar_usuario_por_email(email)

                    if not usuario:
                        st.error("❌ E-mail não encontrado")
                    elif not usuario.get("ativo", True):
                        st.error("❌ Usuário inativo. Contate o administrador.")
                    elif not verificar_senha(senha, usuario["senha_hash"]):
                        st.error("❌ Senha incorreta")
                    else:
                        fazer_login(usuario)
                        log.log_login(email)
                        repo.atualizar_usuario(usuario["id"],
                                               ultimo_acesso=datetime.now().isoformat())
                        st.rerun()

        st.markdown("---")
        st.caption("Esqueceu a senha? Contate o administrador.")


# ============================================
# TELA DE TROCA DE SENHA (1º acesso)
# ============================================
def tela_troca_senha():
    st.markdown("### 🔑 Primeiro Acesso - Troque sua Senha")
    st.info("Por segurança, você precisa definir uma nova senha no primeiro acesso.")

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        with st.form("form_troca_senha"):
            nova_senha = st.text_input("Nova senha", type="password")
            confirmar = st.text_input("Confirmar nova senha", type="password")
            trocar = st.form_submit_button("Definir senha", use_container_width=True)

            if trocar:
                if len(nova_senha) < 6:
                    st.error("Senha deve ter pelo menos 6 caracteres")
                elif nova_senha != confirmar:
                    st.error("Senhas não coincidem")
                else:
                    usuario = get_usuario_logado()
                    novo_hash = gerar_hash_senha(nova_senha)
                    repo.atualizar_usuario(
                        usuario["id"],
                        senha_hash=novo_hash,
                        senha_temporaria=False
                    )
                    log.registrar("UPDATE", "usuarios", usuario["id"],
                                  None, {"acao": "troca_senha"})
                    st.success("✅ Senha alterada! Redirecionando...")
                    st.session_state["usuario"]["senha_temporaria"] = False
                    st.rerun()


@st.dialog("Adicionar Turno", width="large")
def modal_adicionar_turno(dia_info, trabalhadores_dict, data_str, mes, ano, escalas_por_data):
    """Modal para adicionar turno (fecha automaticamente ao confirmar)"""

    # ============================================
    # CSS CUSTOMIZADO DO MODAL (MAIOR E SEM CORTES)
    # ============================================
    st.markdown("""
    <style>
        /* Aumenta largura do modal */
        div[data-testid="stDialog"] > div {
            max-width: 1000px !important;
            width: 1000px !important;
        }

        /* Checkboxes compactos e sem cortar */
        div[data-testid="stDialog"] [data-testid="stCheckbox"] {
            padding: 0 !important;
            margin: 0 !important;
        }

        div[data-testid="stDialog"] [data-testid="stCheckbox"] p {
            font-size: 0.75em !important;
            white-space: nowrap !important;
        }
    </style>
    """, unsafe_allow_html=True)

    st.markdown(f"**{dia_info['data_formatada']}**")
    # ... resto do código

    if not trabalhadores_dict:
        st.warning("Cadastre trabalhadores primeiro!")
        return

    nomes = sorted([t["nome"] for t in trabalhadores_dict.values()])
    trab_nome = st.selectbox("Trabalhador", nomes, key=f"m_add_{data_str}")
    trab_id = [tid for tid, t in trabalhadores_dict.items() if t["nome"] == trab_nome][0]

    # Ocorrência
    ocorrencias_opcoes = [
        "Nenhuma (dia normal)",
        "Falta sem justificativa",
        "Licença médica",
        "Licença pessoal",
        "Férias",
        "Plantão",
        "Usufruto do Banco de Horas",
        "PEPS",
        "Outros",
    ]
    ocorrencia_sel = st.selectbox(
        "Ocorrência", ocorrencias_opcoes,
        key=f"m_ocorr_{data_str}"
    )
    ocorrencia = None if ocorrencia_sel.startswith("Nenhuma") else ocorrencia_sel

    # Turno
    if ocorrencia is None or ocorrencia == "Plantão":
        turno = st.selectbox(
            "Turno", ["Manhã", "Tarde", "Diurno"],
            key=f"m_turno_{data_str}"
        )
    else:
        turno = None

    # Replicar
    st.markdown("---")
    st.markdown("**📅 Replicar para outros dias da semana:**")

    dias_semana_abrev = ["Seg", "Ter", "Qua", "Qui", "Sex"]
    data_atual_obj = dia_info['data']
    inicio_semana = data_atual_obj - timedelta(days=data_atual_obj.weekday())

    dias_selecionados = []

    # ============================================
    # CHECKBOXES DOS DIAS — COMPACTO E SEM CORTAR
    # ============================================
    st.markdown("""
    <style>
        /* Reduz o espaço do checkbox no modal */
        div[data-testid="stDialog"] [data-testid="stCheckbox"] {
            padding: 0 !important;
            margin: 0 !important;
        }
        div[data-testid="stDialog"] [data-testid="stCheckbox"] label {
            gap: 4px !important;
        }
        div[data-testid="stDialog"] [data-testid="stCheckbox"] p {
            font-size: 0.75em !important;
            white-space: nowrap !important;
        }
    </style>
    """, unsafe_allow_html=True)

    # Colunas com larguras equilibradas
    cols_dias = st.columns(5, gap="small")

    for i in range(5):
        dia_rep = inicio_semana + timedelta(days=i)
        dia_iso_rep = dia_rep.isoformat()

        if dia_rep.month == mes and dia_rep.year == ano:
            escalas_rep = escalas_por_data.get(dia_iso_rep, [])
            ja_existe = any(e["trabalhador_id"] == trab_id for e in escalas_rep)
        else:
            ja_existe = False

        with cols_dias[i]:
            marcado_padrao = (dia_rep == data_atual_obj) and not ja_existe
            label = f"{'🔴 ' if ja_existe else ''}{dias_semana_abrev[i]}"

            if st.checkbox(label, value=marcado_padrao, key=f"m_rep_{data_str}_{i}"):
                dias_selecionados.append(dia_rep)

            # Mostra a data abaixo (menor, cinza)
            st.caption(dia_rep.strftime('%d/%m'))

    if st.button("Confirmar", key=f"m_btn_{data_str}", type="primary", use_container_width=True):
        if not dias_selecionados:
            st.error("⚠️ Selecione pelo menos um dia!")
            return

    with st.spinner(f"⏳ Adicionando {len(dias_selecionados)} dia(s)..."):
        inseridos = 0
        erros = []

        for dia_rep in dias_selecionados:
            dia_iso_rep = dia_rep.isoformat()

            try:
                escalas_dia_rep = repo.listar_escalas_por_data(dia_rep)
            except Exception:
                escalas_dia_rep = []

            if any(e["trabalhador_id"] == trab_id for e in escalas_dia_rep):
                erros.append(dia_rep.strftime('%d/%m'))
                continue

            dados = {
                "data": dia_iso_rep,
                "trabalhador_id": trab_id,
                "turno": None if (turno is None or turno == "Diurno") else turno,
                "ocorrencia": ocorrencia,
            }
            novo_id = repo.adicionar_escala(dados)
            log_async("INSERT", "escalas", novo_id, dados_novos=dados)
            inseridos += 1

        get_escalas_mes.clear()

        if inseridos > 0:
            st.session_state["msg_escala"] = {
                "tipo": "success",
                "texto": f"✅ {inseridos} dia(s) adicionado(s)!"
            }
        if erros:
            st.session_state["msg_escala"] = {
                "tipo": "warning",
                "texto": f"⚠️ Já existiam: {', '.join(erros)}"
            }

        st.rerun()  # ← Fecha o dialog automaticamente

# ============================================
# ABA: ESCALA
# ============================================
def aba_escala():
    st.markdown("### 📅 Escala Mensal")

    # ============================================
    # MENSAGEM DE FEEDBACK (fora do popover)
    # ============================================
    if "msg_escala" in st.session_state:
        msg = st.session_state.pop("msg_escala")
        if msg["tipo"] == "success":
            st.success(msg["texto"])
        elif msg["tipo"] == "warning":
            st.warning(msg["texto"])
        elif msg["tipo"] == "error":
            st.error(msg["texto"])

    # Filtros
    col1, col2 = st.columns(2)

    # Define o ano atual (ou o mais próximo disponível)
    hoje = date.today()
    ano_atual = hoje.year
    anos = CalendarService.get_anos_disponiveis()

    if ano_atual in anos:
        index_ano = anos.index(ano_atual)
    else:
        index_ano = 0

    with col1:
        ano = st.selectbox("Ano", anos, index=index_ano, key="ano_escala")

    with col2:
        meses = CalendarService.get_meses(ano)
        nomes_meses = [m[1] for m in meses]
        meses_numeros = [m[0] for m in meses]

        # Define o mês atual (se o ano for o atual e o mês está disponível)
        if ano == ano_atual and hoje.month in meses_numeros:
            index_mes = meses_numeros.index(hoje.month)
        else:
            index_mes = 0

        mes_nome = st.selectbox("Mês", nomes_meses, index=index_mes, key="mes_escala")
        mes = [m[0] for m in meses if m[1] == mes_nome][0]

    # Carrega dados do mês
    escalas_mes = get_escalas_mes(ano, mes)

    # Filtra trabalhadores conforme role
    todos_trabalhadores = get_trabalhadores(apenas_ativos=True)

    # Dicionário com TODOS (para exibir nomes no calendário)
    todos_dict = {t["id"]: t for t in todos_trabalhadores}

    if is_admin():
        # Admin pode alocar qualquer um
        trabalhadores_dict = todos_dict
    else:
        # Editor/viewer só pode se alocar a si mesmo
        usuario = get_usuario_logado()
        trabalhador_id = usuario.get("trabalhador_id") if usuario else None

        if trabalhador_id:
            trabalhadores_dict = {
                t["id"]: t for t in todos_trabalhadores
                if t["id"] == trabalhador_id
            }
        else:
            trabalhadores_dict = {}

    dias_especiais = get_dias_especiais(ano)

    # Trabalhador logado (para destaque do próprio nome)
    usuario_logado = get_usuario_logado()
    trabalhador_logado_id = usuario_logado.get("trabalhador_id") if usuario_logado else None

    # Total de trabalhadores ATIVOS (para o cálculo do percentual)
    total_trabalhadores_ativos = len(todos_dict)

    # Aviso se não-admin não tem trabalhador vinculado
    if not is_admin() and not trabalhadores_dict:
        st.warning(
            "⚠️ Seu usuário não está vinculado a um trabalhador. "
            "Contate o administrador para vincular seu cadastro."
        )

    dias_especiais_set = {
        d["data"]: d for d in dias_especiais
        if d["data"].startswith(f"{ano}-{mes:02d}")
    }

    # Agrupa escalas por data
    escalas_por_data = {}
    for e in escalas_mes:
        d = e["data"]
        if d not in escalas_por_data:
            escalas_por_data[d] = []
        escalas_por_data[d].append(e)

    # Gera calendário
    estrutura = CalendarService.get_estrutura_mes(ano, mes)
    offset = estrutura[0]['data'].weekday()

    # Cabeçalho
    dias_semana = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    header_cols = st.columns(7)
    for i, dia in enumerate(dias_semana):
        with header_cols[i]:
            st.markdown(
                f"<div style='text-align:center; font-weight:bold; "
                f"background:#ecf0f1; padding:8px; border-radius:6px; "
                f"color:#2c3e50;'>{dia}</div>",
                unsafe_allow_html=True
            )

    # Monta grid
    todas_celulas = [None] * offset + estrutura
    while len(todas_celulas) % 7 != 0:
        todas_celulas.append(None)
    semanas = [todas_celulas[i:i + 7] for i in range(0, len(todas_celulas), 7)]

    for semana in semanas:
        cols = st.columns(7)
        for i, dia_info in enumerate(semana):
            with cols[i]:
                if dia_info is None:
                    st.markdown("<div style='min-height:120px;'></div>", unsafe_allow_html=True)
                    continue

                data_str = dia_info['data'].isoformat()
                escalas_dia = escalas_por_data.get(data_str, [])

                data_str_iso = dia_info['data'].isoformat()
                dia_especial = dias_especiais_set.get(data_str_iso)

                # ============================================
                # CALCULA O PERCENTUAL
                # Plantão CONTA como presença.
                # ============================================
                percentual = None

                turnos_normais = []
                turnos_ocorrencia = []

                for e in escalas_dia:
                    trab = todos_dict.get(e["trabalhador_id"])
                    if not trab:
                        continue
                    ocorr = e.get("ocorrencia")
                    # Plantão entra em "normais" (conta como presença)
                    if ocorr is None or ocorr == "" or ocorr == "Plantão":
                        turnos_normais.append(e)
                    else:
                        turnos_ocorrencia.append(e)

                turnos_ordenados = turnos_normais + turnos_ocorrencia

                excecoes_no_dia = 0
                for e in escalas_dia:
                    if e.get("ocorrencia") in {
                        "Férias", "Licença médica", "Licença pessoal",
                        "Usufruto do Banco de Horas", "PEPS", "Outros",
                    }:
                        excecoes_no_dia += 1

                denominador = total_trabalhadores_ativos - excecoes_no_dia
                numerador = len(turnos_normais)  # inclui Plantão

                if denominador > 0:
                    percentual = (numerador / denominador) * 100

                # ============================================
                # DETECTA SE O DIA TEM APENAS PLANTÃO
                # ============================================
                # Verifica se TODOS os escalados são Plantão (e há pelo menos 1)
                tipos_ocorrencia_no_dia = set()
                for e in escalas_dia:
                    if e.get("trabalhador_id") in todos_dict:
                        tipos_ocorrencia_no_dia.add(e.get("ocorrencia"))

                apenas_plantao = (
                        len(escalas_dia) > 0
                        and tipos_ocorrencia_no_dia == {"Plantão"}
                )

                # ============================================
                # 2º: DEFINE CORES DO DIA
                # ============================================
                if dia_especial:
                    if dia_especial["tipo"] == "Feriado":
                        bg = "#e8f5e9"
                        border = "#4caf50"
                    else:
                        bg = "#fff8e1"
                        border = "#ffc107"
                elif dia_info['is_fim_semana']:
                    bg = "#fff5f5"
                    border = "#e74c3c"
                else:
                    bg = "#ffffff"
                    border = "#bdc3c7"

                # ============================================
                # 3º: BADGE DO PERCENTUAL
                # Prioridade:
                # 1. Dia especial / fim de semana → sempre verde
                # 2. Só Plantão → regra especial
                # 3. Dia útil normal → regra normal
                # ============================================
                badge_percentual = ""
                if percentual is not None:
                    if dia_especial or dia_info['is_fim_semana']:
                        # ============================================
                        # DIA ESPECIAL / FIM DE SEMANA → cinza
                        # ============================================
                        badge_percentual = (
                            f'<div style="position:absolute;top:4px;right:4px;'
                            f'background:#95a5a6;color:white;'
                            f'padding:2px 6px;border-radius:8px;'
                            f'font-size:0.75em;font-weight:bold;" '
                            f'title="Dia especial / fim de semana">'
                            f'{percentual:.0f}%</div>'
                        )
                    elif apenas_plantao:
                        # ============================================
                        # REGRA ESPECIAL: dia só com Plantão
                        # ≤ 10% → verde | > 10% → cinza
                        # ============================================
                        if percentual <= 10:
                            badge_percentual = (
                                f'<div style="position:absolute;top:4px;right:4px;'
                                f'background:#27ae60;color:white;'
                                f'padding:2px 6px;border-radius:8px;'
                                f'font-size:0.75em;font-weight:bold;" '
                                f'title="Plantão - presença mínima (≤10%)">'
                                f'{percentual:.0f}%</div>'
                            )
                        else:
                            badge_percentual = (
                                f'<div style="position:absolute;top:4px;right:4px;'
                                f'background:#95a5a6;color:white;'
                                f'padding:2px 6px;border-radius:8px;'
                                f'font-size:0.75em;font-weight:bold;" '
                                f'title="Plantão">'
                                f'{percentual:.0f}%</div>'
                            )
                    else:
                        # ============================================
                        # REGRA NORMAL: < 50% vermelho | ≥ 50% verde
                        # ============================================
                        if percentual < 50:
                            badge_percentual = (
                                f'<div style="position:absolute;top:4px;right:4px;'
                                f'background:#e74c3c;color:white;'
                                f'padding:2px 6px;border-radius:8px;'
                                f'font-size:0.75em;font-weight:bold;" '
                                f'title="Presença abaixo de 50%">'
                                f'⚠️ {percentual:.0f}%</div>'
                            )
                        else:
                            badge_percentual = (
                                f'<div style="position:absolute;top:4px;right:4px;'
                                f'background:#27ae60;color:white;'
                                f'padding:2px 6px;border-radius:8px;'
                                f'font-size:0.75em;font-weight:bold;" '
                                f'title="Presença adequada">'
                                f'{percentual:.0f}%</div>'
                            )

                # ============================================
                # 4º: MONTA O CARD
                # ============================================
                # Verifica se é o dia de hoje
                is_hoje = (dia_info['data'] == date.today())
                classe_hoje = "dia-hoje" if is_hoje else ""
                badge_hoje = '<div class="badge-hoje">HOJE</div>' if is_hoje else ""

                card_html = (
                    f'<div class="{classe_hoje}" '
                    f'style="position:relative;background:{bg};'
                    f'border-left:4px solid {border};'
                    f'border-radius:8px;padding:8px;margin:4px 0;min-height:100px;">'
                    f'{badge_hoje}'
                    f'{badge_percentual}'
                    f'<div style="font-weight:bold;font-size:1.1em;color:#2c3e50;">'
                    f'{dia_info["dia"]}</div>'
                    f'<div style="color:#7f8c8d;font-size:0.85em;margin-bottom:5px;">'
                    f'{dia_info["dia_semana_curto"]}</div>'
                )

                # Descrição do dia especial
                if dia_especial and dia_especial.get("descricao"):
                    card_html += (
                        f'<div style="color:{border};font-size:0.85em;'
                        f'font-weight:bold;margin:2px 0;line-height:1.1;'
                        f'word-wrap:break-word;">'
                        f'{dia_especial["descricao"]}</div>'
                    )
                elif dia_especial:
                    card_html += (
                        f'<div style="color:{border};font-size:0.85em;'
                        f'font-weight:bold;margin:2px 0;">'
                        f'{dia_especial["tipo"]}</div>'
                    )

                # ============================================
                # 5º: TURNOS — TODOS OS TRABALHADORES
                # Escalados aparecem normais; não escalados em sombra.
                # Ordem alfabética.
                # ============================================
                # Cria dicionário de escalados por trabalhador_id
                escalados_dict = {
                    e["trabalhador_id"]: e for e in turnos_ordenados
                }

                # Ordena TODOS os trabalhadores por nome (A-Z, case-insensitive)
                todos_ordenados = sorted(
                    todos_dict.values(),
                    key=lambda t: t.get("nome", "").lower()
                )

                for trab in todos_ordenados:
                    trab_id_iter = trab["id"]
                    e = escalados_dict.get(trab_id_iter)  # None se não escalado

                    # Verifica se é o próprio trabalhador logado
                    is_meu_turno = (trab_id_iter == trabalhador_logado_id)
                    classe_meu = "meu-turno" if is_meu_turno else ""

                    if e is None:
                        # ============================================
                        # NÃO ESCALADO — SOMBRA
                        # ============================================
                        card_html += (
                            f'<div class="trab-sombra">'
                            f'<span>{trab["nome"][:12]}</span>'
                            f'</div>'
                        )
                    else:
                        # ============================================
                        # ESCALADO — CARD NORMAL
                        # ============================================
                        ocorrencia = e.get("ocorrencia")

                        # Mostra turno apenas se NÃO houver ocorrência
                        if ocorrencia:
                            turno_txt = ""
                        else:
                            turno_txt = e.get("turno") or "Diurno"

                        # Cor do card
                        if ocorrencia:
                            cor_trab = "#ECEFF1"
                            cor_texto = "#37474F"
                        else:
                            cor_trab = trab.get("cor", "#3498db")
                            cor_texto = "white"

                        # Emoji por ocorrência
                        emoji_ocorr = ""
                        bg_emoji = "transparent"    # ← precisa estar aqui
                        cor_emoji = "white"         # ← precisa estar aqui
                        if ocorrencia == "Falta sem justificativa":
                            emoji_ocorr = "🚫"
                        elif ocorrencia == "Licença médica":
                            emoji_ocorr = "🏥"
                        elif ocorrencia == "Licença pessoal":
                            emoji_ocorr = "📋"
                        elif ocorrencia == "Férias":
                            emoji_ocorr = "🏖️"
                        elif ocorrencia == "Plantão":
                            emoji_ocorr = "🚨"
                            bg_emoji = "#FFF200"      # amarelo
                            cor_emoji = "#000000"     # fonte preta
                        elif ocorrencia == "Usufruto do Banco de Horas":
                            emoji_ocorr = "⏰"
                        elif ocorrencia == "PEPS":
                            emoji_ocorr = "📝"
                        elif ocorrencia == "Outros":
                            emoji_ocorr = "📌"

                        # Nome exibido
                        if turno_txt:
                            nome_exibido = f'{trab["nome"][:12]} ({turno_txt[:7]})'
                        else:
                            nome_exibido = f'{trab["nome"][:12]}'

                        card_html += (
                            f'<div class="{classe_meu}" '
                            f'style="background:{cor_trab};color:{cor_texto};'
                            f'border-radius:5px;padding:3px 6px;margin:2px 0;'
                            f'font-size:0.85em;font-weight:bold;'
                            f'display:flex;justify-content:space-between;'
                            f'align-items:center;">'
                            f'<span>{nome_exibido}</span>'
                        )

                        if emoji_ocorr:
                            card_html += (
                                f'<span style="padding:2px 6px; '
                                f'border-radius:4px; '
                                f'background:{bg_emoji}; color:{cor_emoji}; '
                                f'font-size:0.85em; font-weight:bold;" '
                                f'title="{ocorrencia}">'
                                f'{emoji_ocorr}</span>'
                            )

                        card_html += '</div>'
                st.markdown(card_html, unsafe_allow_html=True)
                # Botões (admin/editor)
                if is_editor():
                    col_add, col_rm = st.columns(2)
                    with col_add:
                        with st.popover("➕"):
                            st.markdown(f"**{dia_info['data_formatada']}**")

                            if not trabalhadores_dict:
                                st.warning("Cadastre trabalhadores primeiro!")
                            else:
                                nomes = sorted([t["nome"] for t in trabalhadores_dict.values()])
                                trab_nome = st.selectbox("Trabalhador", nomes, key=f"add_{data_str}")
                                trab_id = [tid for tid, t in trabalhadores_dict.items() if t["nome"] == trab_nome][0]

                                ocorrencia_sel = st.selectbox(
                                    "Ocorrência",
                                    [
                                        "Nenhuma (dia normal)",
                                        "Falta sem justificativa",
                                        "Licença médica",
                                        "Licença pessoal",
                                        "Plantão",
                                        "Usufruto do Banco de Horas",
                                        "PEPS",
                                        "Outros",
                                    ],
                                    key=f"ocorr_{data_str}"
                                )
                                ocorrencia = None if ocorrencia_sel.startswith("Nenhuma") else ocorrencia_sel

                                turno = None
                                if ocorrencia is None or ocorrencia == "Plantão":
                                    turno = st.selectbox(
                                        "Turno",
                                        ["Manhã", "Tarde", "Diurno"],
                                        key=f"turno_normal_{data_str}"
                                    )

                                st.markdown("---")
                                st.markdown("**📅 Replicar:**")

                                dias_semana_abrev = ["Seg", "Ter", "Qua", "Qui", "Sex"]
                                data_atual_obj = dia_info['data']
                                inicio_semana = data_atual_obj - timedelta(days=data_atual_obj.weekday())

                                dias_selecionados = []
                                cols_dias = st.columns(5)

                                for i in range(5):
                                    dia_rep = inicio_semana + timedelta(days=i)
                                    dia_iso_rep = dia_rep.isoformat()

                                    if dia_rep.month == mes and dia_rep.year == ano:
                                        escalas_rep = escalas_por_data.get(dia_iso_rep, [])
                                        ja_existe = any(e["trabalhador_id"] == trab_id for e in escalas_rep)
                                    else:
                                        ja_existe = False

                                    with cols_dias[i]:
                                        marcado_padrao = (dia_rep == data_atual_obj) and not ja_existe
                                        label = f"{'🔴 ' if ja_existe else ''}{dias_semana_abrev[i]}"

                                        if st.checkbox(label, value=marcado_padrao, key=f"replicar_{data_str}_{i}"):
                                            dias_selecionados.append(dia_rep)

                                if st.button("Confirmar", key=f"btn_add_{data_str}", type="primary"):
                                    if not dias_selecionados:
                                        st.error("⚠️ Selecione pelo menos um dia!")
                                    else:
                                        with st.spinner("⏳ Adicionando..."):
                                            inseridos = 0
                                            erros = []

                                            for dia_rep in dias_selecionados:
                                                dia_iso_rep = dia_rep.isoformat()

                                                try:
                                                    escalas_dia_rep = repo.listar_escalas_por_data(dia_rep)
                                                except Exception:
                                                    escalas_dia_rep = []

                                                if any(e["trabalhador_id"] == trab_id for e in escalas_dia_rep):
                                                    erros.append(dia_rep.strftime('%d/%m'))
                                                    continue

                                                dados = {
                                                    "data": dia_iso_rep,
                                                    "trabalhador_id": trab_id,
                                                    "turno": None if (turno is None or turno == "Diurno") else turno,
                                                    "ocorrencia": ocorrencia,
                                                }
                                                novo_id = repo.adicionar_escala(dados)
                                                log_async("INSERT", "escalas", novo_id, dados_novos=dados)
                                                inseridos += 1

                                            get_escalas_mes.clear()

                                        if inseridos > 0:
                                            st.session_state["msg_escala"] = {
                                                "tipo": "success",
                                                "texto": f"✅ {inseridos} dia(s) adicionado(s)!"
                                            }
                                        if erros:
                                            st.session_state["msg_escala"] = {
                                                "tipo": "warning",
                                                "texto": f"⚠️ Já existiam: {', '.join(erros)}"
                                            }

                                        st.rerun()
                    with col_rm:
                        if escalas_dia:
                            with st.popover("🗑️"):
                                st.markdown(f"**Remover de {dia_info['data_formatada']}**")

                                # ============================================
                                # SEPARA EM 3 GRUPOS:
                                # 1. Normais/Plantão
                                # 2. Outras exceções (licença, falta, PEPS...)
                                # 3. Férias (SEMPRE POR ÚLTIMO)
                                # ============================================
                                categorias_excecao_rm = {
                                    "Falta sem justificativa", "Licença médica",
                                    "Licença pessoal",
                                    "Usufruto do Banco de Horas", "PEPS", "Outros",
                                }

                                escalas_normais = []
                                escalas_excecao = []
                                escalas_ferias = []  # ← NOVO: férias separadas

                                for e in escalas_dia:
                                    ocorr = e.get("ocorrencia")
                                    if ocorr == "Férias":
                                        escalas_ferias.append(e)
                                    elif ocorr in categorias_excecao_rm:
                                        escalas_excecao.append(e)
                                    else:
                                        # Dia normal (None) ou Plantão
                                        escalas_normais.append(e)

                                # Ordena cada grupo por nome do trabalhador
                                escalas_normais.sort(
                                    key=lambda e: todos_dict.get(e["trabalhador_id"], {}).get("nome", "").lower()
                                )
                                escalas_excecao.sort(
                                    key=lambda e: todos_dict.get(e["trabalhador_id"], {}).get("nome", "").lower()
                                )
                                escalas_ferias.sort(
                                    key=lambda e: todos_dict.get(e["trabalhador_id"], {}).get("nome", "").lower()
                                )

                                # ============================================
                                # GRUPO 1: NORMAIS / PLANTÃO
                                # ============================================
                                if escalas_normais:
                                    st.markdown("**Dias normais e plantões:**")
                                    for e in escalas_normais:
                                        trab = todos_dict.get(e["trabalhador_id"])
                                        if trab:
                                            pode_remover = is_admin() or (e["trabalhador_id"] in trabalhadores_dict)

                                            if pode_remover:
                                                if st.button(f"❌ {trab['nome']}", key=f"rm_{e['id']}"):
                                                    log_async("DELETE", "escalas", e["id"], dados_anteriores=e)
                                                    repo.remover_escala(e["id"])
                                                    get_escalas_mes.clear()
                                                    st.rerun()
                                            else:
                                                st.markdown(
                                                    f"<div style='padding:4px 8px; margin:2px 0; "
                                                    f"background:#f0f0f0; border-radius:4px; "
                                                    f"color:#999; font-size:0.85em;'>"
                                                    f"🔒 {trab['nome']}</div>",
                                                    unsafe_allow_html=True
                                                )

                                # ============================================
                                # GRUPO 2: EXCEÇÕES (licença, falta, PEPS, etc.)
                                # ============================================
                                if escalas_excecao:
                                    st.markdown("---")
                                    st.markdown("**Ocorrências (afastamentos):**")
                                    for e in escalas_excecao:
                                        trab = todos_dict.get(e["trabalhador_id"])
                                        if trab:
                                            ocorrencia = e.get("ocorrencia")

                                            pode_remover = is_admin() or (e["trabalhador_id"] in trabalhadores_dict)

                                            if pode_remover:
                                                if st.button(f"❌ {trab['nome']} ({ocorrencia})", key=f"rm_{e['id']}"):
                                                    log_async("DELETE", "escalas", e["id"], dados_anteriores=e)
                                                    repo.remover_escala(e["id"])
                                                    get_escalas_mes.clear()
                                                    st.rerun()
                                            else:
                                                st.markdown(
                                                    f"<div style='padding:4px 8px; margin:2px 0; "
                                                    f"background:#f0f0f0; border-radius:4px; "
                                                    f"color:#999; font-size:0.85em;'>"
                                                    f"🔒 {trab['nome']} ({ocorrencia})</div>",
                                                    unsafe_allow_html=True
                                                )

                                # ============================================
                                # GRUPO 3: FÉRIAS (SEMPRE POR ÚLTIMO)
                                # ============================================
                                if escalas_ferias:
                                    st.markdown("---")
                                    st.markdown("**🏖️ Férias:**")
                                    st.caption(
                                        "Para remover férias, use a aba **🏖️ Férias**."
                                    )
                                    for e in escalas_ferias:
                                        trab = todos_dict.get(e["trabalhador_id"])
                                        if trab:
                                            st.markdown(
                                                f"<div style='padding:4px 8px; margin:2px 0; "
                                                f"background:#E3F2FD; border-radius:4px; "
                                                f"color:#1565C0; font-size:0.85em; "
                                                f"border-left:3px solid #3498db;'>"
                                                f"🏖️ {trab['nome']} (Férias)</div>",
                                                unsafe_allow_html=True
                                            )

    # ============================================
    # LEGENDA 1: DIAS ESPECIAIS / FIM DE SEMANA
    # ============================================
    st.markdown("---")
    st.markdown(
        "<div style='display:flex; gap:20px; justify-content:center; "
        "font-size:1.1em; color:#555; flex-wrap:wrap;'>"
        "<div><span style='display:inline-block; width:14px; height:14px; "
        "background:#4caf50; border-radius:50%; vertical-align:middle; "
        "margin-right:6px;'></span>Feriado</div>"
        "<div><span style='display:inline-block; width:14px; height:14px; "
        "background:#ffc107; border-radius:50%; vertical-align:middle; "
        "margin-right:6px;'></span>Ponto Facultativo</div>"
        "<div><span style='display:inline-block; width:14px; height:14px; "
        "background:#e74c3c; border-radius:50%; vertical-align:middle; "
        "margin-right:6px;'></span>Fim de semana</div>"
        "</div>",
        unsafe_allow_html=True
    )

    # ============================================
    # LEGENDA 2: OCORRÊNCIAS
    # ============================================
    st.markdown(
        "<div style='display:flex; gap:15px; justify-content:center; "
        "font-size:0.9em; color:#555; margin-top:12px; flex-wrap:wrap;'>"
        "<div>🚫 Falta</div>"
        "<div>🏥 Lic. médica</div>"
        "<div>📋 Lic. pessoal</div>"
        "<div>🏖️ Férias</div>"
        "<div>🚨 Plantão</div>"
        "<div>⏰ Usufruto BH</div>"
        "<div>📝 PEPS</div>"
        "<div>📌 Outros</div>"
        "</div>",
        unsafe_allow_html=True
    )
    st.caption(
        "💡 Ocorrências (Licença, Férias, PEPS, etc.) são exceções do Art. 12 "
        "(§3º III) e não contam no limite de 50% de remotos."
    )


# ============================================
# ABA: TRABALHADORES
# ============================================
def aba_trabalhadores():
    st.markdown("### 👥 Trabalhadores")

    trabalhadores = get_trabalhadores()

    if "editando_trabalhador" not in st.session_state:
        st.session_state["editando_trabalhador"] = None

    if trabalhadores:
        for t in trabalhadores:
            # Modo edição
            if st.session_state["editando_trabalhador"] == t["id"]:
                st.markdown(f"#### ✏️ Editando: {t['nome']}")
                with st.form(f"form_edit_{t['id']}"):
                    col1, col2 = st.columns(2)
                    with col1:
                        nome = st.text_input("Nome", value=t["nome"], key=f"e_nome_{t['id']}")
                        email = st.text_input("E-mail", value=t["email"], key=f"e_email_{t['id']}")
                    with col2:
                        cargo = st.text_input("Cargo", value=t.get("cargo") or "", key=f"e_cargo_{t['id']}")
                        setor = st.text_input("Setor", value=t.get("setor") or "", key=f"e_setor_{t['id']}")

                    # Turno e Regime alinhados
                    col_turno, col_regime = st.columns(2)
                    with col_turno:
                        turno_pref = st.selectbox(
                            "Turno preferência",
                            ["Manhã", "Tarde", "Diurno"],
                            index=["Manhã", "Tarde", "Diurno"].index(t.get("turno_preferencia") or "Diurno"),
                            key=f"e_turno_{t['id']}"
                        )
                    with col_regime:
                        regime = st.selectbox(
                            "Regime",
                            ["presencial", "hibrido", "remoto"],
                            index=["presencial", "hibrido", "remoto"].index(t.get("regime_trabalho") or "presencial"),
                            key=f"e_regime_{t['id']}"
                        )

                    # Chefia e Exceção alinhados
                    col_chefia, col_excecao = st.columns(2)
                    with col_chefia:
                        is_chefia = st.checkbox("Cargo de chefia", value=t.get("is_chefia", False),
                                                key=f"e_chefia_{t['id']}")
                    with col_excecao:
                        excecao = st.checkbox("Exceção Art. 12", value=t.get("excecao_art12", False),
                                              key=f"e_excecao_{t['id']}")

                    cor_edit = st.color_picker(
                        "Cor do trabalhador",
                        t.get("cor", "#3498db"),
                        key=f"e_cor_{t['id']}"
                    )

                    col_salvar, col_cancelar = st.columns(2)
                    with col_salvar:
                        if st.form_submit_button("💾 Salvar", use_container_width=True):
                            dados_antigos = dict(t)
                            dados_novos = {
                                "nome": nome,
                                "email": email.lower(),
                                "cargo": cargo or None,
                                "setor": setor or None,
                                "turno_preferencia": turno_pref,
                                "is_chefia": is_chefia,
                                "regime_trabalho": regime,
                                "excecao_art12": excecao,
                                "cor": cor_edit,
                            }
                            repo.atualizar_trabalhador(t["id"], **dados_novos)
                            log_async("UPDATE", "trabalhadores", t["id"],
                                      dados_anteriores=dados_antigos, dados_novos=dados_novos)
                            get_trabalhadores.clear()
                            st.session_state["editando_trabalhador"] = None
                            st.success("✅ Salvo!")
                            st.rerun()
                    with col_cancelar:
                        if st.form_submit_button("❌ Cancelar", use_container_width=True):
                            st.session_state["editando_trabalhador"] = None
                            st.rerun()

                st.markdown("---")
                continue

            # Modo visualização
            col1, col2, col3, col4, col5 = st.columns([4, 1, 1, 1, 1])
            with col1:
                chefia = "👔 " if t.get("is_chefia") else ""
                cor_trab = t.get("cor", "#3498db")
                setor_txt = f' • {t.get("setor")}' if t.get("setor") else ''
                st.markdown(
                    f'<div class="card" style="border-left-color:{cor_trab};">'
                    f'{chefia}<b>{t["nome"]}</b><br>'
                    f'<small>{t.get("cargo", "—")}{setor_txt} • {t["email"]} • {t.get("turno_preferencia", "—")}</small>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with col2:
                st.markdown(f"**{'✅ Ativo' if t.get('ativo') else '❌ Inativo'}**")
            with col3:
                if st.button("✏️", key=f"edit_t_{t['id']}", help="Editar"):
                    st.session_state["editando_trabalhador"] = t["id"]
                    st.rerun()
            with col4:
                if t.get("ativo"):
                    if st.button("Desativar", key=f"toggle_t_{t['id']}"):
                        repo.atualizar_trabalhador(t["id"], ativo=False)
                        log_async("UPDATE", "trabalhadores", t["id"],
                                  dados_anteriores=t, dados_novos={**t, "ativo": False})
                        get_trabalhadores.clear()
                        st.rerun()
                else:
                    if st.button("Ativar", key=f"toggle_t_{t['id']}"):
                        repo.atualizar_trabalhador(t["id"], ativo=True)
                        log_async("UPDATE", "trabalhadores", t["id"],
                                  dados_anteriores=t, dados_novos={**t, "ativo": True})
                        limpar_cache()
                        st.rerun()
            with col5:
                if st.button("🗑️", key=f"del_t_{t['id']}"):
                    for u in get_usuarios():
                        if u.get("trabalhador_id") == t["id"]:
                            repo.atualizar_usuario(u["id"], trabalhador_id=None)
                    log_async("DELETE", "trabalhadores", t["id"], dados_anteriores=t)
                    repo.remover_trabalhador(t["id"])
                    get_trabalhadores.clear()
                    st.rerun()
    else:
        st.info("Nenhum trabalhador cadastrado.")

    if is_admin():
        st.markdown("---")
        st.markdown("### ➕ Adicionar Trabalhador")

        if "form_trab_counter" not in st.session_state:
            st.session_state["form_trab_counter"] = 0

        form_key = f"form_trabalhador_{st.session_state['form_trab_counter']}"

        with st.form(form_key, clear_on_submit=False):
            nome_novo = st.text_input("Nome", key=f"nome_{form_key}")
            email_novo = st.text_input("E-mail", key=f"email_{form_key}")

            # Cargo e Setor alinhados
            col_cargo, col_setor = st.columns(2)
            with col_cargo:
                cargo_novo = st.text_input("Cargo", key=f"cargo_{form_key}")
            with col_setor:
                setor_novo = st.text_input("Setor", key=f"setor_{form_key}")

            # Turno e Regime alinhados
            col_turno, col_regime = st.columns(2)
            with col_turno:
                turno_pref_novo = st.selectbox("Turno preferência", ["Manhã", "Tarde", "Diurno"],
                                               key=f"turno_{form_key}")
            with col_regime:
                regime_novo = st.selectbox("Regime", ["presencial", "hibrido", "remoto"],
                                           key=f"regime_{form_key}")

            # Chefia e Exceção alinhados
            col_chefia, col_excecao = st.columns(2)
            with col_chefia:
                is_chefia_novo = st.checkbox("Cargo de chefia", key=f"chefia_{form_key}")
            with col_excecao:
                excecao_novo = st.checkbox("Exceção Art. 12 (não conta no limite 50%)",
                                           key=f"excecao_{form_key}")

            cor_novo = st.color_picker("Cor do trabalhador", "#3498db", key=f"cor_{form_key}")

            if st.form_submit_button("Adicionar"):
                # Valida ANTES de limpar
                campos_faltando = []
                if not nome_novo:
                    campos_faltando.append("Nome")
                if not email_novo:
                    campos_faltando.append("E-mail")

                if campos_faltando:
                    st.error(f"⚠️ Preencha os campos obrigatórios: {', '.join(campos_faltando)}")
                else:
                    dados = {
                        "nome": nome_novo,
                        "email": email_novo.lower(),
                        "cargo": cargo_novo or None,
                        "setor": setor_novo or None,
                        "is_chefia": is_chefia_novo,
                        "turno_preferencia": turno_pref_novo,
                        "regime_trabalho": regime_novo,
                        "excecao_art12": excecao_novo,
                        "ativo": True,
                        "cor": cor_novo,
                    }
                    novo_id = repo.adicionar_trabalhador(dados)
                    log_async("INSERT", "trabalhadores", novo_id, dados_novos=dados)
                    get_trabalhadores.clear()
                    # Só incrementa o contador (para limpar) se o cadastro deu certo
                    st.session_state["form_trab_counter"] += 1
                    st.success(f"✅ {nome_novo} adicionado!")
                    st.rerun()


# ============================================
# ABA: FÉRIAS
# ============================================
def aba_ferias():
    st.markdown("### 🏖️ Gerenciar Férias")
    st.caption(
        "Cada trabalhador tem direito a **30 dias por ano de competência**, "
        "divididos em até **3 períodos**, sem sobreposição, com "
        "**intervalo mínimo de 10 dias consecutivos** entre os períodos."
    )

    # ============================================
    # FILTRA TRABALHADORES CONFORME ROLE
    # ============================================
    todos_trabalhadores = get_trabalhadores(apenas_ativos=True)

    if not todos_trabalhadores:
        st.warning("Cadastre trabalhadores primeiro!")
        return

    if is_admin() or is_editor():
        # Admin e editor veem todos
        trabalhadores = todos_trabalhadores
    else:
        # Viewer só vê a si mesmo
        usuario = get_usuario_logado()
        trab_id_logado = usuario.get("trabalhador_id") if usuario else None

        if not trab_id_logado:
            st.warning(
                "⚠️ Seu usuário não está vinculado a um trabalhador. "
                "Contate o administrador."
            )
            return

        trabalhadores = [
            t for t in todos_trabalhadores
            if t["id"] == trab_id_logado
        ]

    # ============================================
    # SELETOR DE TRABALHADOR
    # ============================================
    col1, col2 = st.columns(2)

    with col1:
        if is_admin() or is_editor():
            # Admin/editor escolhem
            nomes = ["Selecione..."] + sorted([t["nome"] for t in trabalhadores])
            trab_sel = st.selectbox("Trabalhador", nomes, key="ferias_trab")
        else:
            # Viewer só vê o próprio (sem selectbox)
            trab_sel = trabalhadores[0]["nome"]
            st.text_input(
                "Trabalhador",
                value=trab_sel,
                disabled=True,
                key="ferias_trab_viewer"
            )

    if trab_sel == "Selecione...":
        st.info("👆 Selecione um trabalhador para gerenciar as férias.")
        return

    trab_id = [t["id"] for t in trabalhadores if t["nome"] == trab_sel][0]

    with col2:
        anos = [2026, 2027, 2028, 2029, 2030]
        ano_sel = st.selectbox("Ano de competência", anos, key="ferias_ano")

    # Resumo
    resumo = ferias_service.resumo_por_ano(trab_id, ano_sel)

    col_dias, col_rest, col_periodos = st.columns(3)
    with col_dias:
        st.metric("Dias usados", f"{resumo['dias_usados']}/30")
    with col_rest:
        st.metric("Dias restantes", resumo["dias_restantes"])
    with col_periodos:
        st.metric("Períodos", f"{resumo['total_periodos']}/3")

    # Barra de progresso
    progresso = resumo["dias_usados"] / 30
    st.progress(progresso, text=f"{resumo['dias_usados']} de 30 dias")

    st.markdown("---")

    # ============================================
    # LISTA PERÍODOS (com numeração + edição)
    # ============================================
    st.markdown("#### 📋 Períodos cadastrados")

    # Inicializa estado de edição
    if "editando_ferias" not in st.session_state:
        st.session_state["editando_ferias"] = None

    if resumo["periodos"]:
        for idx, p in enumerate(resumo["periodos"], start=1):
            data_ini = date.fromisoformat(p["data_inicio"])
            data_fim = date.fromisoformat(p["data_fim"])

            # ============================================
            # MODO EDIÇÃO
            # ============================================
            if st.session_state["editando_ferias"] == p["id"]:
                st.markdown(f"**✏️ Editando {idx}º Período**")
                with st.form(f"form_edit_ferias_{p['id']}"):
                    col_a, col_b = st.columns(2)
                    with col_a:
                        novo_inicio = st.date_input(
                            "Nova data de início",
                            value=data_ini,
                            min_value=date(ano_sel, 1, 1),
                            max_value=date(ano_sel + 1, 12, 31),
                            key=f"edit_ini_{p['id']}",
                            format="DD/MM/YYYY"
                        )
                    with col_b:
                        novo_fim = st.date_input(
                            "Nova data de fim",
                            value=data_fim,
                            min_value=date(ano_sel, 1, 1),
                            max_value=date(ano_sel + 1, 12, 31),
                            key=f"edit_fim_{p['id']}",
                            format="DD/MM/YYYY"
                        )

                    nova_obs = st.text_input(
                        "Observações (opcional)",
                        value=p.get("observacoes") or "",
                        key=f"edit_obs_{p['id']}"
                    )

                    col_salvar, col_cancelar = st.columns(2)
                    with col_salvar:
                        if st.form_submit_button("💾 Salvar", use_container_width=True):
                            try:
                                # Valida (excluindo o próprio período)
                                outros_periodos = [
                                    x for x in resumo["periodos"]
                                    if x["id"] != p["id"]
                                ]
                                valido, erros = RegrasFerias.validar_novo_periodo(
                                    novo_inicio, novo_fim, outros_periodos
                                )

                                if not valido:
                                    for e in erros:
                                        st.error(f"❌ {e}")
                                else:
                                    # Atualiza (com sincronização da escala)
                                    dias = (novo_fim - novo_inicio).days + 1
                                    ferias_service.atualizar(
                                        p["id"],
                                        trabalhador_id=trab_id,
                                        data_inicio=novo_inicio,
                                        data_fim=novo_fim,
                                        dias=dias,
                                        observacoes=nova_obs or None,
                                    )
                                    get_escalas_mes.clear()
                                    st.session_state["editando_ferias"] = None
                                    st.success("✅ Período atualizado!")
                                    st.rerun()
                            except Exception as e:
                                st.error(f"❌ {e}")
                    with col_cancelar:
                        if st.form_submit_button("❌ Cancelar", use_container_width=True):
                            st.session_state["editando_ferias"] = None
                            st.rerun()

                st.markdown("---")
                continue

            # ============================================
            # MODO VISUALIZAÇÃO
            # ============================================
            col_info, col_edit, col_del = st.columns([5, 1, 1])

            with col_info:
                st.markdown(
                    f"**{idx}º Período:** "
                    f"**{data_ini.strftime('%d/%m/%Y')}** a "
                    f"**{data_fim.strftime('%d/%m/%Y')}** — "
                    f"**{p['dias']} dias**"
                    + (f" — _{p['observacoes']}_" if p.get("observacoes") else "")
                )

            with col_edit:
                if st.button("✏️", key=f"edit_ferias_{p['id']}", help="Editar"):
                    st.session_state["editando_ferias"] = p["id"]
                    st.rerun()

            with col_del:
                if st.button("🗑️", key=f"rm_ferias_{p['id']}", help="Remover"):
                    ferias_service.remover(p["id"])
                    get_escalas_mes.clear()
                    st.rerun()
    else:
        st.info("Nenhum período cadastrado para este ano.")

    st.markdown("---")

    # Formulário de adicionar
    st.markdown("#### ➕ Adicionar Período")

    # Verifica se pode adicionar mais
    pode_adicionar = resumo["total_periodos"] < RegrasFerias.MAX_PERIODOS

    if not pode_adicionar:
        st.warning(
            f"⚠️ Limite de {RegrasFerias.MAX_PERIODOS} períodos atingido. "
            f"Remova um período para adicionar outro."
        )
    elif resumo["dias_restantes"] <= 0:
        st.warning("⚠️ Todos os 30 dias já foram utilizados.")
    else:
        # Mostra qual será o número do período
        proximo_num = resumo["total_periodos"] + 1
        st.markdown(f"**Adicionando {proximo_num}º Período**")

        with st.form("form_ferias"):
            col_a, col_b = st.columns(2)
            with col_a:
                data_inicio = st.date_input(
                    "Data de início",
                    value=date(ano_sel, 1, 1),
                    min_value=date(ano_sel, 1, 1),
                    max_value=date(ano_sel + 1, 12, 31),
                    key="ferias_inicio",
                    format="DD/MM/YYYY"
                )
            with col_b:
                data_fim = st.date_input(
                    "Data de fim",
                    value=date(ano_sel, 1, 15),
                    min_value=date(ano_sel, 1, 1),
                    max_value=date(ano_sel + 1, 12, 31),
                    key="ferias_fim",
                    format="DD/MM/YYYY"
                )

            observacoes = st.text_input("Observações (opcional)")

            st.caption(
                f"💡 Máximo: {resumo['dias_restantes']} dias restantes. "
                f"Intervalo mínimo entre períodos: "
                f"{RegrasFerias.INTERVALO_MINIMO_ENTRE_PERIODOS} dias."
            )

            if st.form_submit_button("Adicionar", type="primary"):
                try:
                    ferias_service.adicionar(
                        trab_id, ano_sel, data_inicio, data_fim,
                        observacoes,
                        created_by=get_usuario_logado().get("email", "")
                    )
                    # Limpa o cache da escala para forçar atualização
                    get_escalas_mes.clear()
                    st.success(f"✅ {proximo_num}º Período adicionado!")
                    st.rerun()
                except ValueError as e:
                    st.error(f"❌ {e}")

    # ============================================
    # MANUTENÇÃO (apenas admin)
    # ============================================
    if is_admin():
        st.markdown("---")
        with st.expander("🧹 Manutenção - Limpar férias órfãs"):
            st.caption(
                "Remove entradas de 'Férias' na escala que **não têm correspondência** "
                "na tabela de férias. Use se houver inconsistências (entradas antigas "
                "que não foram removidas corretamente)."
            )

            if st.button("🧹 Limpar férias órfãs", type="secondary"):
                with st.spinner("🔍 Reconciliando..."):
                    stats = ferias_service.reconciliar_ferias()

                st.success(
                    f"✅ Reconciliação concluída!\n\n"
                    f"- **Removidas:** {stats['removidas']} entradas órfãs\n"
                    f"- **Mantidas:** {stats['mantidas']} entradas válidas\n"
                    f"- **Total analisado:** {stats['total_escalas_ferias']} entradas de férias"
                )
                get_escalas_mes.clear()
                st.rerun()


# ============================================
# ABA: RELATÓRIOS
# ============================================
def aba_relatorios():
    st.markdown("### 📊 Relatórios")

    # ============================================
    # FILTROS NO TOPO
    # ============================================
    col_ano, col_mes = st.columns(2)

    hoje = date.today()
    ano_atual = hoje.year
    anos = CalendarService.get_anos_disponiveis()

    if ano_atual in anos:
        index_ano = anos.index(ano_atual)
    else:
        index_ano = 0

    with col_ano:
        ano_rel = st.selectbox("Ano de competência", anos, index=index_ano, key="rel_ano")

    with col_mes:
        meses = CalendarService.get_meses(ano_rel)
        # "Todos os meses" primeiro, para deixar claro que é a opção global
        opcoes_mes = ["📅 Todos os meses"] + [m[1] for m in meses]

        # Mês atual como padrão (se o ano for o atual)
        if ano_rel == ano_atual:
            mes_atual_nome = CalendarService.NOMES_MESES[hoje.month - 1]
            index_mes = opcoes_mes.index(mes_atual_nome) if mes_atual_nome in opcoes_mes else 0
        else:
            index_mes = 0

        mes_rel = st.selectbox("Mês", opcoes_mes, index=index_mes, key="rel_mes")

        # Converte o label para o valor de comparação
        if mes_rel == "📅 Todos os meses":
            mes_rel_valor = "Todos"
        else:
            mes_rel_valor = mes_rel

    # ============================================
    # BUSCA DADOS
    # ============================================
    todos_trabalhadores = get_trabalhadores(apenas_ativos=True)
    todos_dict = {t["id"]: t for t in todos_trabalhadores}
    total_ativos = len(todos_trabalhadores)

    dias_especiais = get_dias_especiais(ano_rel)
    dias_especiais_set = {d["data"]: d for d in dias_especiais}

    # ============================================
    # COLETA DADOS DO PERÍODO
    # ============================================
    if mes_rel_valor == "Todos":
        meses_buscar = [m[0] for m in CalendarService.get_meses(ano_rel)]
    else:
        meses_buscar = [
            m[0] for m in CalendarService.get_meses(ano_rel) if m[1] == mes_rel_valor
        ]

    escalas_periodo = []
    for m in meses_buscar:
        escalas_periodo.extend(get_escalas_mes(ano_rel, m))

    # Mostra o período selecionado
    if mes_rel_valor == "Todos":
        st.info(f"📅 **Período analisado:** Ano completo de {ano_rel}")
    else:
        st.info(f"📅 **Período analisado:** {mes_rel_valor} de {ano_rel}")

    # ============================================
    # 1. DIAS EM DIA NORMAL POR TRABALHADOR
    # ============================================
    dias_normais_por_trab = {}
    for t in todos_trabalhadores:
        dias_normais_por_trab[t["id"]] = 0

    for e in escalas_periodo:
        trab_id = e["trabalhador_id"]
        ocorr = e.get("ocorrencia")
        # Conta apenas se for dia normal (None/vazio)
        if (ocorr is None or ocorr == "") and trab_id in dias_normais_por_trab:
            dias_normais_por_trab[trab_id] += 1

    # Prepara DataFrame
    dados_grafico1 = []
    for trab_id, qtd in dias_normais_por_trab.items():
        trab = todos_dict.get(trab_id)
        if trab:
            dados_grafico1.append({
                "Trabalhador": trab["nome"],
                "Dias Normais": qtd,
            })

    df1 = pd.DataFrame(dados_grafico1).sort_values("Dias Normais", ascending=True)

    # ============================================
    # 2. DIAS ÚTEIS NORMAIS (para o gráfico de pizza)
    # ============================================
    # Lista todos os dias do período
    dias_uteis_normais = []
    for m in meses_buscar:
        from calendar import monthrange
        ultimo_dia = monthrange(ano_rel, m)[1]
        for dia in range(1, ultimo_dia + 1):
            d = date(ano_rel, m, dia)
            data_iso = d.isoformat()

            # Exclui fim de semana
            if d.weekday() >= 5:
                continue
            # Exclui dia especial
            if data_iso in dias_especiais_set:
                continue

            # Verifica se é "só plantão" (exclui)
            escalas_dia = [e for e in escalas_periodo if e["data"] == data_iso]
            if escalas_dia:
                tipos = set(e.get("ocorrencia") for e in escalas_dia if e["trabalhador_id"] in todos_dict)
                if tipos == {"Plantão"}:
                    continue

            # Verifica % de presença do dia
            # Exceções do Art. 12 (não contam no denominador)
            excecoes = sum(
                1 for e in escalas_dia
                if e.get("ocorrencia") in {
                    "Férias", "Licença médica", "Licença pessoal",
                    "Usufruto do Banco de Horas", "PEPS", "Outros",
                }
            )
            # Presença = dia normal + plantão
            presencas = sum(
                1 for e in escalas_dia
                if e.get("ocorrencia") in {None, "", "Plantão"}
            )

            denominador = total_ativos - excecoes
            if denominador <= 0:
                continue

            percentual_dia = (presencas / denominador) * 100
            dias_uteis_normais.append({
                "data": data_iso,
                "percentual": percentual_dia,
                "cumpre_50": percentual_dia >= 50,
            })

    # Conta dias que cumprem/não cumprem
    dias_cumpre = sum(1 for d in dias_uteis_normais if d["cumpre_50"])
    dias_nao_cumpre = len(dias_uteis_normais) - dias_cumpre

    # ============================================
    # RENDERIZA OS 2 GRÁFICOS
    # ============================================
    st.markdown("---")

    col_g1, col_g2 = st.columns([3, 2])

    # ============================================
    # GRÁFICO 1: BARRAS HORIZONTAIS
    # ============================================
    with col_g1:
        st.markdown("#### Dias em Presencial por Trabalhador")

        if not df1.empty and df1["Dias Normais"].sum() > 0:
            fig1 = px.bar(
                df1,
                x="Dias Normais",
                y="Trabalhador",
                orientation="h",
                text="Dias Normais",
                color="Dias Normais",
                color_continuous_scale="Reds",
            )
            fig1.update_traces(
                textposition="outside",
                textfont=dict(size=12, color="#1f2937", family="Arial Black"),
            )
            fig1.update_layout(
                height=max(300, len(df1) * 35 + 100),
                margin=dict(l=20, r=40, t=20, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial", color="#1f2937"),
                xaxis=dict(
                    title="Quantidade de dias",
                    showgrid=True,
                    gridcolor="#e2e8f0",
                ),
                yaxis=dict(title=""),
                coloraxis_showscale=False,
                showlegend=False,
            )
            st.plotly_chart(fig1, use_container_width=True)
        else:
            st.info("Nenhum dia presencial registrado no período.")

    # ============================================
    # GRÁFICO 2: PIZZA/DONUT (50% cumprido)
    # ============================================
    with col_g2:
        st.markdown("#### Cumprimento do Mínimo Diário de 50% Presencial")

        if len(dias_uteis_normais) > 0:
            fig2 = go.Figure(data=[go.Pie(
                labels=["Cumpre ≥ 50%", "Não cumpre < 50%"],
                values=[dias_cumpre, dias_nao_cumpre],
                hole=0.55,
                rotation=160,
                marker=dict(
                    colors=["#27ae60", "#94070A"],
                    line=dict(color="white", width=2),
                ),
                textinfo="none",  # ← remove TODOS os textos
                hovertemplate="<b>%{label}</b><br>%{value} dias<br>%{percent}<extra></extra>",
            )])

            # Texto central (donut)
            total_dias_analisados = dias_cumpre + dias_nao_cumpre
            pct_cumprimento = (dias_cumpre / total_dias_analisados * 100) if total_dias_analisados > 0 else 0

            fig2.add_annotation(
                text=f"<b>{pct_cumprimento:.0f}%</b><br><span style='font-size:11px'>cumprimento</span>",
                x=0.5, y=0.5,
                font=dict(size=20, color="#1f2937"),
                showarrow=False,
            )

            fig2.update_layout(
                height=350,
                margin=dict(l=20, r=20, t=30, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial", color="#1f2937"),
                showlegend=True,
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=-0.1,
                    xanchor="center",
                    x=0.5,
                ),
            )
            st.plotly_chart(fig2, use_container_width=True)
        else:
            st.info("Nenhum dia útil no período para análise.")

    # ============================================
    # RODAPÉ: estatísticas (colunas centralizadas)
    # ============================================
    st.markdown("---")

    col_esq, col_centro, col_dir = st.columns([1, 3, 1])

    with col_centro:
        col_s1, col_s2, col_s3 = st.columns(3)

        with col_s1:
            st.markdown(f"""
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.06);">
                <div style="font-size: 2.2em; font-weight: 700; color: #1f2937;">{len(dias_uteis_normais)}</div>
                <div style="font-size: 0.85em; color: #64748b;">📋 Dias úteis analisados</div>
            </div>
            """, unsafe_allow_html=True)

        with col_s2:
            st.markdown(f"""
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-left: 4px solid #27ae60; border-radius: 12px; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.06);">
                <div style="font-size: 2.2em; font-weight: 700; color: #27ae60;">{dias_cumpre}</div>
                <div style="font-size: 0.85em; color: #64748b;">✅ Cumprem ≥ 50%</div>
            </div>
            """, unsafe_allow_html=True)

        with col_s3:
            st.markdown(f"""
            <div style="background: #ffffff; border: 1px solid #e2e8f0; border-left: 4px solid #e74c3c; border-radius: 12px; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.06);">
                <div style="font-size: 2.2em; font-weight: 700; color: #e74c3c;">{dias_nao_cumpre}</div>
                <div style="font-size: 0.85em; color: #64748b;">❌ NÃO cumprem</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown(
        "<div style='text-align: center; font-size: 0.85em; color: #64748b; margin-top: 12px;'>"
        "💡 <b>Critério:</b> Considera apenas <b>dias úteis normais</b>, "
        "excluindo fins de semana, feriados, pontos facultativos e dias só de Plantão."
        "</div>",
        unsafe_allow_html=True
    )

    # ============================================
    # SEÇÃO 2: ANÁLISE POR TRABALHADOR
    # ============================================
    st.markdown("---")
    st.markdown("## 👤 Análise por Trabalhador")
    st.caption(
        "Os filtros de **Ano** e **Mês** acima se aplicam a esta seção também."
    )

    # Seletor de trabalhador
    if not todos_trabalhadores:
        st.info("Nenhum trabalhador cadastrado.")
        return

    nomes_trab = ["Todos os trabalhadores"] + sorted(
        [t["nome"] for t in todos_trabalhadores]
    )

    col_trab, col_metrica = st.columns([2, 1])

    with col_trab:
        trab_sel = st.selectbox(
            "Trabalhador",
            nomes_trab,
            key="rel_trab_sel"
        )

    with col_metrica:
        metrica_sel = st.selectbox(
            "Métrica",
            [
                #"📊 Ocorrências (contagem)",
                #"📈 Dias normais vs ocorrências",
                #"🍩 Distribuição de ocorrências",
                "📅 Férias no período",
            ],
            key="rel_metrica_sel"
        )

    # ============================================
    # COLETA DADOS DO(S) TRABALHADOR(ES)
    # ============================================
    if trab_sel == "Todos os trabalhadores":
        trab_ids_sel = [t["id"] for t in todos_trabalhadores]
    else:
        trab_ids_sel = [
            t["id"] for t in todos_trabalhadores if t["nome"] == trab_sel
        ]

    # Filtra escalas do período para o(s) trabalhador(es)
    escalas_sel = [
        e for e in escalas_periodo
        if e["trabalhador_id"] in trab_ids_sel
    ]

    # ============================================
    # GRÁFICO: OCORRÊNCIAS (CONTAGEM)
    # ============================================
    if metrica_sel == "📊 Ocorrências (contagem)":
        # Conta por tipo de ocorrência
        contagem_ocorr = {
            "Dia normal": 0,
            "Plantão": 0,
            "Falta sem justificativa": 0,
            "Licença médica": 0,
            "Licença pessoal": 0,
            "Férias": 0,
            "Usufruto do Banco de Horas": 0,
            "PEPS": 0,
            "Outros": 0,
        }

        for e in escalas_sel:
            ocorr = e.get("ocorrencia")
            if ocorr is None or ocorr == "":
                contagem_ocorr["Dia normal"] += 1
            elif ocorr in contagem_ocorr:
                contagem_ocorr[ocorr] += 1

        # Remove categorias com 0
        contagem_ocorr = {k: v for k, v in contagem_ocorr.items() if v > 0}

        if contagem_ocorr:
            df_ocorr = pd.DataFrame([
                {"Ocorrência": k, "Quantidade": v}
                for k, v in contagem_ocorr.items()
            ]).sort_values("Quantidade", ascending=True)

            fig_ocorr = px.bar(
                df_ocorr,
                x="Quantidade",
                y="Ocorrência",
                orientation="h",
                text="Quantidade",
                color="Ocorrência",
                color_discrete_map={
                    "Dia normal": "#27ae60",
                    "Plantão": "#FFC107",
                    "Falta sem justificativa": "#e74c3c",
                    "Licença médica": "#c0392b",
                    "Licença pessoal": "#e67e22",
                    "Férias": "#3498db",
                    "Usufruto do Banco de Horas": "#f39c12",
                    "PEPS": "#9b59b6",
                    "Outros": "#95a5a6",
                },
            )
            fig_ocorr.update_traces(
                textposition="outside",
                textfont=dict(size=12, color="#1f2937", family="Arial Black"),
            )
            fig_ocorr.update_layout(
                height=max(300, len(df_ocorr) * 45 + 100),
                margin=dict(l=20, r=40, t=20, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial", color="#1f2937"),
                xaxis=dict(title="Quantidade", showgrid=True, gridcolor="#e2e8f0"),
                yaxis=dict(title=""),
                showlegend=False,
            )
            st.plotly_chart(fig_ocorr, use_container_width=True)
        else:
            st.info("Nenhum registro no período.")

    # ============================================
    # GRÁFICO: DIAS NORMAIS VS OCORRÊNCIAS
    # ============================================
    elif metrica_sel == "📈 Dias normais vs ocorrências":
        normais = sum(1 for e in escalas_sel
                      if e.get("ocorrencia") in {None, ""})
        ocorrencias = len(escalas_sel) - normais

        fig_nv = go.Figure(data=[go.Bar(
            x=["Dia normal", "Ocorrência"],
            y=[normais, ocorrencias],
            marker_color=["#27ae60", "#e74c3c"],
            text=[normais, ocorrencias],
            textposition="outside",
            textfont=dict(size=14, color="#1f2937", family="Arial Black"),
        )])
        fig_nv.update_layout(
            height=400,
            margin=dict(l=20, r=20, t=30, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(family="Arial", color="#1f2937"),
            yaxis=dict(title="Quantidade de dias", showgrid=True, gridcolor="#e2e8f0"),
            xaxis=dict(title=""),
            showlegend=False,
        )
        st.plotly_chart(fig_nv, use_container_width=True)

    # ============================================
    # GRÁFICO: DISTRIBUIÇÃO (DONUT)
    # ============================================
    elif metrica_sel == "🍩 Distribuição de ocorrências":
        # Conta por tipo (excluindo dia normal)
        contagem = {}
        for e in escalas_sel:
            ocorr = e.get("ocorrencia")
            if ocorr and ocorr != "":
                contagem[ocorr] = contagem.get(ocorr, 0) + 1

        if contagem:
            fig_donut = go.Figure(data=[go.Pie(
                labels=list(contagem.keys()),
                values=list(contagem.values()),
                hole=0.55,
                marker=dict(
                    colors=[
                        {"Plantão": "#FFC107", "Falta sem justificativa": "#e74c3c",
                         "Licença médica": "#c0392b", "Licença pessoal": "#e67e22",
                         "Férias": "#3498db", "Usufruto do Banco de Horas": "#f39c12",
                         "PEPS": "#9b59b6", "Outros": "#95a5a6"}.get(k, "#95a5a6")
                        for k in contagem.keys()
                    ],
                    line=dict(color="white", width=2),
                ),
                textinfo="none",
                hovertemplate="<b>%{label}</b><br>%{value} dia(s)<br>%{percent}<extra></extra>",
            )])

            total_ocorr = sum(contagem.values())
            fig_donut.add_annotation(
                text=f"<b>{total_ocorr}</b><br><span style='font-size:11px'>ocorrências</span>",
                x=0.5, y=0.5,
                font=dict(size=20, color="#1f2937"),
                showarrow=False,
            )

            fig_donut.update_layout(
                height=450,
                margin=dict(l=20, r=20, t=30, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial", color="#1f2937"),
                showlegend=True,
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=-0.15,
                    xanchor="center",
                    x=0.5,
                ),
            )
            st.plotly_chart(fig_donut, use_container_width=True)
        else:
            st.info("Nenhuma ocorrência no período.")

    # ============================================
    # FÉRIAS NO PERÍODO
    # ============================================
    elif metrica_sel == "📅 Férias no período":
        # Busca férias do(s) trabalhador(es)
        # IMPORTANTE: busca TODOS os períodos (sem filtrar pelo ano ainda)
        # porque a numeração (1º, 2º, 3º) é baseada em TODOS os períodos
        # do trabalhador naquele ano de competência

        todos_ferias_por_trab = {}
        for trab_id in trab_ids_sel:
            try:
                todos_ferias_por_trab[trab_id] = ferias_service.listar_por_trabalhador(trab_id)
            except Exception:
                todos_ferias_por_trab[trab_id] = []

        # Numera cada período ANTES de filtrar pelo período de exibição
        # A numeração é por (trabalhador_id, ano_competencia), ordenada por data_inicio
        ferias_com_numero = []
        for trab_id, ferias_trab in todos_ferias_por_trab.items():
            # Agrupa por ano de competência
            por_ano = {}
            for f in ferias_trab:
                ano_comp = int(f["ano_competencia"])
                if ano_comp not in por_ano:
                    por_ano[ano_comp] = []
                por_ano[ano_comp].append(f)

            # Ordena e numera cada grupo
            for ano_comp, lista in por_ano.items():
                lista.sort(key=lambda x: x["data_inicio"])
                for idx, f in enumerate(lista, start=1):
                    ferias_com_numero.append({
                        **f,
                        "numero_periodo": idx,
                    })

        # Agora filtra pelo período de exibição (mês/ano)
        ferias_sel = []
        periodo_ini = date(ano_rel, meses_buscar[0], 1)
        from calendar import monthrange
        ultimo_mes = meses_buscar[-1]
        periodo_fim = date(ano_rel, ultimo_mes, monthrange(ano_rel, ultimo_mes)[1])

        for f in ferias_com_numero:
            data_ini_f = date.fromisoformat(f["data_inicio"])
            data_fim_f = date.fromisoformat(f["data_fim"])

            # Verifica se tem interseção com o período filtrado
            if not (data_fim_f < periodo_ini or data_ini_f > periodo_fim):
                ferias_sel.append(f)

        if ferias_sel:
            st.markdown(f"**{len(ferias_sel)} período(s) de férias encontrado(s):**")

            # ============================================
            # MONTA A TABELA (com status para TODOS os períodos)
            # ============================================
            hoje_data = date.today()

            dados_ferias = []
            for f in ferias_sel:
                trab = todos_dict.get(f["trabalhador_id"], {})
                data_ini_obj = date.fromisoformat(f["data_inicio"])
                data_fim_obj = date.fromisoformat(f["data_fim"])

                # ============================================
                # DETERMINA O STATUS
                # ============================================
                if hoje_data > data_fim_obj:
                    # Já passou
                    status = "✅ Concluída"
                    status_key = "concluida"
                elif hoje_data < data_ini_obj:
                    # Ainda vai acontecer
                    status = "⏳ A gozar"
                    status_key = "a_gozar"
                else:
                    # Hoje está dentro do período
                    status = "🟡 Vigente"
                    status_key = "vigente"

                dados_ferias.append({
                    "Trabalhador": trab.get("nome", "—"),
                    "Ano Competência": int(f["ano_competencia"]),
                    "Período": f"{f['numero_periodo']}º",
                    "Início": data_ini_obj.strftime("%d/%m/%Y"),
                    "Fim": data_fim_obj.strftime("%d/%m/%Y"),
                    "Dias": f["dias"],
                    "Status": status,
                    "_status_key": status_key,
                })

            df_ferias = pd.DataFrame(dados_ferias)

            # Ordena por trabalhador → ano → período
            df_ferias = df_ferias.sort_values(
                ["Trabalhador", "Ano Competência", "Período"]
            ).reset_index(drop=True)

            # ============================================
            # RENDERIZA COM DESTAQUE POR STATUS
            # ============================================
            df_exibir = df_ferias.drop(columns=["_status_key"]).copy()

            def estilizar(row):
                idx = row.name
                status_key = df_ferias.loc[idx, "_status_key"]

                if status_key == "vigente":
                    # Amarelo institucional + borda dourada
                    return [
                        'background-color: #FFF3CD; color: #856404; '
                        'font-weight: bold; border-left: 4px solid #C9A227;'
                    ] * len(row)
                elif status_key == "concluida":
                    # Cinza suave + borda cinza escuro
                    return [
                        'background-color: #E2E8F0; color: #475569; '
                        'font-weight: 500; border-left: 4px solid #94A3B8;'
                    ] * len(row)
                else:  # a_gozar
                    # Branco + borda cinza clara
                    return [
                        'background-color: #FFFFFF; color: #334155; '
                        'border-left: 4px solid #CBD5E1;'
                    ] * len(row)

            styled_df = df_exibir.style.apply(estilizar, axis=1)

            st.dataframe(styled_df, use_container_width=True, hide_index=True)

            # ============================================
            # LEGENDA
            # ============================================
            st.markdown(
                "<div style='display: flex; gap: 20px; justify-content: center; "
                "font-size: 0.85em; color: #64748b; margin-top: 12px; flex-wrap: wrap;'>"
                "<div>🟡 <b>Vigente</b> — inclui a data atual</div>"
                "<div>✅ <b>Concluída</b> — já terminou</div>"
                "<div>⏳ <b>A gozar</b> — ainda vai acontecer</div>"
                "</div>",
                unsafe_allow_html=True
            )
            st.caption(f"📅 Data de referência: {hoje_data.strftime('%d/%m/%Y')}")

            # ============================================
            # GRÁFICO: BARRAS HORIZONTAIS EMPILHADAS POR STATUS
            # ============================================
            # Monta DataFrame com uma linha por (trabalhador, status)
            dados_grafico = []
            for _, row in df_ferias.iterrows():
                dados_grafico.append({
                    "Trabalhador": row["Trabalhador"],
                    "Status": row["Status"],
                    "Dias": row["Dias"],
                    "_status_key": row["_status_key"],
                })

            df_grafico = pd.DataFrame(dados_grafico)

            # ============================================
            # AGRUPA DADOS
            # ============================================
            df_agg = df_grafico.groupby(
                ["Trabalhador", "Status", "_status_key"]
            ).agg({"Dias": "sum"}).reset_index()

            # ============================================
            # ORDENAÇÃO DOS TRABALHADORES
            # Prioridade: vigente → a gozar → concluída → total
            # ============================================
            df_totais = df_agg.groupby("Trabalhador")["Dias"].sum().reset_index()
            df_totais.columns = ["Trabalhador", "Total"]

            pivot = df_agg.pivot_table(
                index="Trabalhador",
                columns="_status_key",
                values="Dias",
                aggfunc="sum",
                fill_value=0,
            ).reset_index()

            # Garante que todas as colunas existam
            for col in ["vigente", "a_gozar", "concluida"]:
                if col not in pivot.columns:
                    pivot[col] = 0

            pivot = pivot.merge(df_totais, on="Trabalhador")

            # Ordena: vigente (desc) → a_gozar (desc) → concluida (desc) → total (desc)
            pivot = pivot.sort_values(
                ["vigente", "a_gozar", "concluida", "Total"],
                ascending=[False, False, False, False],
            )

            # ← DEFINE ordem_trabalhadores AQUI
            ordem_trabalhadores = pivot["Trabalhador"].tolist()

            # ============================================
            # MAPA DE CORES (MESMAS DA TABELA)
            # ============================================
            mapa_cores = {
                "✅ Concluída": "#E2E8F0",
                "🟡 Vigente": "#FFF3CD",
                "⏳ A gozar": "#FFFFFF",
            }

            mapa_cores_texto = {
                "✅ Concluída": "#475569",
                "🟡 Vigente": "#856404",
                "⏳ A gozar": "#334155",
            }

            mapa_legenda = {
                "✅ Concluída": "Concluídas",
                "🟡 Vigente": "Vigentes",
                "⏳ A gozar": "A gozar",
            }

            # ============================================
            # ORDEM DE EMPILHAMENTO
            # ============================================
            ordem_status = ["Concluídas", "Vigentes", "A gozar"]
            df_agg["_ordem"] = df_agg["Status"].apply(
                lambda s: next(
                    (i for i, o in enumerate(ordem_status) if o in s),
                    99
                )
            )
            df_agg = df_agg.sort_values(["_ordem", "Status"])

            # ============================================
            # RENOMEIA OS STATUS (sem emojis)
            # ============================================
            df_agg["Status_limpo"] = df_agg["Status"].map(mapa_legenda)

            # ============================================
            # CRIA O GRÁFICO
            # ============================================
            fig_ferias = px.bar(
                df_agg,
                x="Dias",
                y="Trabalhador",
                color="Status_limpo",
                orientation="h",
                text="Dias",
                color_discrete_map={
                    mapa_legenda[k]: v for k, v in mapa_cores.items()
                },
                barmode="stack",
                category_orders={
                    "Status_limpo": list(mapa_legenda.values()),
                    "Trabalhador": ordem_trabalhadores,
                },
            )

            # Aplica cor do texto + borda (para barras brancas aparecerem)
            for trace in fig_ferias.data:
                status_limpo = trace.name
                chave_orig = next(
                    (k for k, v in mapa_legenda.items() if v == status_limpo),
                    None
                )
                cor_texto = mapa_cores_texto.get(chave_orig, "#FFFFFF") if chave_orig else "#FFFFFF"

                trace.textfont = dict(
                    size=11,
                    color=cor_texto,
                    family="Arial Black",
                )

                trace.marker.line = dict(
                    color="#94A3B8",
                    width=1,
                )

            fig_ferias.update_traces(
                textposition="inside",
                insidetextanchor="middle",
            )

            fig_ferias.update_layout(
                height=max(300, df_agg["Trabalhador"].nunique() * 50 + 150),
                margin=dict(l=20, r=40, t=20, b=80),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Arial", color="#1f2937"),
                xaxis=dict(
                    title="Dias de férias",
                    showgrid=True,
                    gridcolor="#e2e8f0",
                ),
                yaxis=dict(title=""),
                legend=dict(
                    orientation="h",
                    yanchor="top",
                    y=-0.25,
                    xanchor="center",
                    x=0.5,
                    title="",
                    bgcolor="rgba(255,255,255,0.9)",
                    bordercolor="#e2e8f0",
                    borderwidth=1,
                ),
                bargap=0.3,
            )

            st.plotly_chart(fig_ferias, use_container_width=True)
        else:
            st.info("Nenhum período de férias no período selecionado.")

# ============================================
# ABA: USUÁRIOS (admin)
# ============================================
def aba_usuarios():
    st.markdown("### 🔐 Usuários")

    usuarios = get_usuarios()
    trabalhadores = {t["id"]: t for t in get_trabalhadores()}

    if usuarios:
        for u in usuarios:
            trab = trabalhadores.get(u.get("trabalhador_id"))
            col1, col2, col3, col4, col5 = st.columns([4, 1, 1, 1, 1])
            with col1:
                st.markdown(
                    f'<div class="card" style="border-left-color:#9b59b6;">'
                    f'<b>{u["email"]}</b><br>'
                    f'<small>Role: {u["role"]} • '
                    f'Trabalhador: {trab["nome"] if trab else "—"} • '
                    f'{"Senha temporária" if u.get("senha_temporaria") else "Senha definida"}</small>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with col2:
                novo_role = st.selectbox(
                    "Role", ["viewer", "editor", "admin"],
                    index=["viewer", "editor", "admin"].index(u.get("role", "viewer")),
                    key=f"role_{u['id']}"
                )
                if novo_role != u.get("role"):
                    if st.button("Salvar role", key=f"save_role_{u['id']}"):
                        repo.atualizar_usuario(u["id"], role=novo_role)
                        log_async("UPDATE", "usuarios", u["id"],
                                  dados_anteriores=u, dados_novos={**u, "role": novo_role})
                        get_usuarios.clear()
                        st.rerun()
            with col3:
                if u.get("ativo"):
                    if st.button("Desativar", key=f"toggle_u_{u['id']}"):
                        repo.atualizar_usuario(u["id"], ativo=False)
                        log_async("UPDATE", "usuarios", u["id"],
                                  dados_anteriores=u, dados_novos={**u, "ativo": False})
                        get_usuarios.clear()
                        st.rerun()
                else:
                    if st.button("Ativar", key=f"toggle_u_{u['id']}"):
                        repo.atualizar_usuario(u["id"], ativo=True)
                        log_async("UPDATE", "usuarios", u["id"],
                                  dados_anteriores=u, dados_novos={**u, "ativo": True})
                        get_usuarios.clear()
                        st.rerun()
            with col4:
                if st.button("🔑", key=f"reset_u_{u['id']}", help="Resetar senha"):
                    nova_temp = gerar_senha_temporaria()
                    repo.atualizar_usuario(
                        u["id"],
                        senha_hash=gerar_hash_senha(nova_temp),
                        senha_temporaria=True
                    )
                    log_async("UPDATE", "usuarios", u["id"],
                              dados_anteriores=u, dados_novos={**u, "senha_temporaria": True})
                    get_usuarios.clear()
                    st.success(f"Nova senha: `{nova_temp}`")
                    st.info("Repasse ao usuário. Ele trocará no próximo login.")
            with col5:
                if st.button("🗑️", key=f"del_u_{u['id']}"):
                    log_async("DELETE", "usuarios", u["id"], dados_anteriores=u)
                    repo.remover_usuario(u["id"])
                    get_usuarios.clear()
                    st.rerun()

    st.markdown("---")
    st.markdown("### ➕ Adicionar Usuário")

    if "form_user_counter" not in st.session_state:
        st.session_state["form_user_counter"] = 0

    user_form_key = f"form_usuario_{st.session_state['form_user_counter']}"

    with st.form(user_form_key):
        email = st.text_input("E-mail")
        col1, col2 = st.columns(2)
        with col1:
            role = st.selectbox("Role", ["viewer", "editor", "admin"])
        with col2:
            trabalhadores_lista = get_trabalhadores(apenas_ativos=True)
            opcoes_trab = {"— Nenhum —": None}
            for t in trabalhadores_lista:
                opcoes_trab[t["nome"]] = t["id"]
            trab_nome = st.selectbox("Vincular a trabalhador", list(opcoes_trab.keys()))
            trab_id = opcoes_trab[trab_nome]

        if st.form_submit_button("Criar usuário"):
            if not email:
                st.error("⚠️ E-mail é obrigatório!")
            else:
                senha_temp = gerar_senha_temporaria()
                dados = {
                    "email": email.lower(),
                    "senha_hash": gerar_hash_senha(senha_temp),
                    "senha_temporaria": True,
                    "role": role,
                    "trabalhador_id": trab_id,
                    "ativo": True,
                }
                novo_id = repo.adicionar_usuario(dados)
                log_async("INSERT", "usuarios", novo_id, dados_novos={**dados, "senha_hash": "***"})
                get_usuarios.clear()
                st.session_state["form_user_counter"] += 1
                st.success("✅ Usuário criado!")
                st.info(f"**Senha temporária:** `{senha_temp}` — Anote e repasse ao usuário!")
                st.rerun()


# ============================================
# ABA: DIAS ESPECIAIS
# ============================================
def aba_dias_especiais():
    st.markdown("### 📆 Dias Especiais (Feriados / Facultativos)")

    anos = [2026, 2027, 2028, 2029, 2030]
    ano = st.selectbox("Ano", anos, key="ano_dias")

    dias = get_dias_especiais(ano)

    if dias:
        dias_ordenados = sorted(dias, key=lambda d: d["data"])

        from collections import defaultdict
        por_mes = defaultdict(list)
        for d in dias_ordenados:
            mes = int(d["data"][5:7])
            por_mes[mes].append(d)

        MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
                 "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]

        for mes_num in sorted(por_mes.keys()):
            mes_nome = MESES[mes_num - 1]

            st.markdown(
                f"<h4 style='margin-top:20px; margin-bottom:8px; "
                f"color:#2c3e50;'>{mes_nome}</h4>",
                unsafe_allow_html=True
            )

            for d in por_mes[mes_num]:
                data_fmt = d["data"]
                ano_d, mes_d, dia_d = data_fmt.split("-")
                data_br = f"{dia_d}/{mes_d}/{ano_d}"

                ato = repo.buscar_ato_normativo(d.get("ato_normativo_id")) if d.get("ato_normativo_id") else None

                cor_tipo = "#4caf50" if d["tipo"] == "Feriado" else "#f39c12"

                # ============================================
                # ⚠️ COLOQUE AQUI A URL DO DOCUMENTO
                # ============================================
                LINK_ATO_2026 = "https://www.cnmp.mp.br/portal/images/NORMAS/PORTARIAS/SG/2026/035_2026_PORTARIA_SG.pdf"

                # Mapa de links por ano (caso tenha atos de outros anos)
                LINKS_ATOS = {
                    2026: LINK_ATO_2026,
                    # 2027: "https://...",
                    # 2028: "https://...",
                }

                col1, col2 = st.columns([6, 1])
                with col1:
                    # Monta a menção ao ato (com hyperlink fixo por ano)
                    if ato:
                        ano_ato = ato.get("ano", 2026)
                        link = LINKS_ATOS.get(ano_ato)

                        if link:
                            ato_html = (
                                f" • 📜 <a href='{link}' "
                                f"target='_blank' rel='noopener noreferrer' "
                                f"style='color:#2980b9; text-decoration:underline; "
                                f"font-weight:bold;'>"
                                f"{ato['titulo']}</a>"
                            )
                        else:
                            ato_html = f" • 📜 {ato['titulo']}"
                    else:
                        ato_html = ""

                    st.markdown(
                        f"<div style='margin-left:20px; padding:6px 10px; "
                        f"border-left:3px solid {cor_tipo}; "
                        f"background:#f8f9fa; border-radius:4px; margin-bottom:6px;'>"
                        f"<span style='color:#555; font-family:monospace;'>{data_br}</span> — "
                        f"<strong style='color:{cor_tipo};'>{d['tipo']}</strong>"
                        f"{(' — ' + d['descricao']) if d.get('descricao') else ''}"
                        f"{ato_html}"
                        f"</div>",
                        unsafe_allow_html=True
                    )
                with col2:
                    if is_editor():
                        if st.button("🗑️", key=f"del_d_{d['id']}"):
                            repo.remover_dia_especial(d["id"])
                            get_dias_especiais.clear()
                            st.rerun()
    else:
        st.info(f"Nenhum dia especial cadastrado para {ano}.")

    if is_editor():
        st.markdown("---")
        st.markdown("### ➕ Adicionar Dia Especial")
        st.caption("💡 Para cadastrar em lote via PDF, use a aba '📜 Atos Normativos'.")

        with st.form("form_dia"):
            col1, col2 = st.columns(2)
            with col1:
                data_dia = st.date_input("Data",
                                         min_value=date(ano, 1, 1),
                                         max_value=date(ano, 12, 31))
            with col2:
                tipo = st.selectbox("Tipo", ["Feriado", "Ponto Facultativo"])
            descricao = st.text_input("Descrição (opcional)")

            if st.form_submit_button("Adicionar"):
                dados = {
                    "data": data_dia.isoformat(),
                    "tipo": tipo,
                    "descricao": descricao,
                }
                repo.adicionar_dia_especial(dados)
                get_dias_especiais.clear()
                st.success("✅ Dia especial adicionado!")
                st.rerun()


# ============================================
# ABA: LOGS (admin)
# ============================================
def aba_logs():
    st.markdown("### 📝 Logs de Auditoria")

    logs = repo.listar_logs(limite=200)

    if logs:
        for l in logs:
            st.markdown(
                f"**{l['timestamp'][:19]}** — `{l['usuario_email']}` — "
                f"**{l['acao']}** em `{l['entidade']}` (ID: {l.get('entidade_id', '—')})"
            )
    else:
        st.info("Nenhum log registrado.")

# ============================================
# ABA: IMPORTAÇÃO
# ============================================
def aba_importacao():
    st.markdown("### 📥 Importar Escala (Restaurar Backup)")
    st.caption(
        "⚠️ **Atenção:** A importação **substitui** todos os turnos existentes."
    )

    arquivo = st.file_uploader("Selecione o JSON de backup", type=["json"])

    if arquivo:
        try:
            dados_importados = json.loads(arquivo.read().decode("utf-8"))
        except Exception as e:
            st.error(f"❌ Erro ao ler o JSON: {e}")
            return

        valido, msg = export_service.validar_importacao(dados_importados)
        if not valido:
            st.error(f"❌ {msg}")
            return

        st.success(f"✅ {len(dados_importados)} turnos encontrados no arquivo")

        with st.expander("👁️ Pré-visualizar dados"):
            st.dataframe(pd.DataFrame(dados_importados).head(20), use_container_width=True)

        st.markdown("---")

        # ============================================
        # DETECTA O PERÍODO DO ARQUIVO
        # ============================================
        datas_arquivo = [item["data"] for item in dados_importados if item.get("data")]
        if datas_arquivo:
            data_min = min(datas_arquivo)
            data_max = max(datas_arquivo)
            st.info(
                f"📅 **Período do arquivo:** {data_min} a {data_max} "
                f"({len(datas_arquivo)} registros)"
            )

        # ============================================
        # ESCOLHA DO MODO
        # ============================================
        st.markdown("#### ⚙️ Escolha o modo de importação:")

        modo = st.radio(
            "Modo",
            [
                "🔴 Substituir TUDO (apaga todo o banco)",
                "🟡 Substituir apenas o período do arquivo",
                "🟢 Adicionar (mesclar — mantém o existente)",
            ],
            index=1,  # Padrão: substituir período (mais seguro)
            key="modo_import"
        )

        # Descrições
        if "Substituir TUDO" in modo:
            st.error(
                "⚠️ **PERIGO:** TODOS os turnos do banco serão apagados "
                "(inclusive de outros meses/anos) e substituídos pelos do arquivo."
            )
            modo_tecnico = "substituir_tudo"
            label_confirmar = "Confirmo que quero APAGAR TUDO e substituir"
            label_botao = "🔴 Importar e Substituir TUDO"
        elif "Substituir apenas o período" in modo:
            st.warning(
                f"⚠️ Serão apagados apenas os turnos do período "
                f"**{data_min} a {data_max}**, e inseridos os do arquivo. "
                f"O restante do banco fica intacto."
            )
            modo_tecnico = "substituir_periodo"
            label_confirmar = f"Confirmo que quero substituir o período {data_min} a {data_max}"
            label_botao = "🟡 Importar e Substituir Período"
        else:
            st.info(
                "ℹ️ Apenas adiciona os turnos do arquivo. "
                "Os turnos já existentes (mesmo trabalhador e data) serão **ignorados**."
            )
            modo_tecnico = "adicionar"
            label_confirmar = "Confirmo que quero adicionar (mesclar)"
            label_botao = "🟢 Importar e Adicionar"

        # ============================================
        # CONFIRMAÇÃO
        # ============================================
        confirmar = st.checkbox(label_confirmar, key="confirm_import")

        if confirmar:
            if st.button(label_botao, type="primary"):
                with st.spinner("⏳ Importando dados..."):
                    try:
                        resultado = export_service.importar(
                            dados_importados,
                            modo=modo_tecnico
                        )

                        get_escalas_mes.clear()
                        st.cache_data.clear()

                        # Mensagem de sucesso
                        msg = (
                            f"✅ Importação concluída!\n\n"
                            f"- **Removidos:** {resultado['removidos']}\n"
                            f"- **Inseridos:** {resultado['inseridos']}\n"
                            f"- **Pulados (já existiam):** {resultado['pulados']}"
                        )
                        st.success(msg)
                        st.balloons()

                    except Exception as e:
                        st.error(f"❌ Erro na importação: {e}")
                        
# ============================================
# MAIN
# ============================================
def main():
    processar_logs_pendentes()

    if not is_logado():
        tela_login()
        return

    usuario = get_usuario_logado()

    if usuario.get("senha_temporaria"):
        tela_troca_senha()
        return

    st.markdown('<h1 class="header-title">📋 COGSD | Escala</h1>', unsafe_allow_html=True)
    st.markdown(
        f'<p class="header-subtitle">Logado como: {usuario["email"]} '
        f'({get_role()})</p>', unsafe_allow_html=True
    )
    st.markdown("---")

    with st.sidebar:
        st.markdown(f"### 👤 {usuario['email']}")
        st.markdown(f"**Role:** {get_role()}")
        st.markdown("---")

        with st.expander("🔑 Trocar senha"):
            with st.form("form_troca_senha_logado"):
                senha_atual = st.text_input("Senha atual", type="password")
                nova_senha = st.text_input("Nova senha", type="password")
                confirmar = st.text_input("Confirmar nova senha", type="password")
                trocar = st.form_submit_button("Trocar senha")

                if trocar:
                    if not verificar_senha(senha_atual, usuario["senha_hash"]):
                        st.error("❌ Senha atual incorreta")
                    elif len(nova_senha) < 6:
                        st.error("Nova senha deve ter pelo menos 6 caracteres")
                    elif nova_senha != confirmar:
                        st.error("Senhas não coincidem")
                    else:
                        novo_hash = gerar_hash_senha(nova_senha)
                        repo.atualizar_usuario(usuario["id"], senha_hash=novo_hash)
                        log.registrar("UPDATE", "usuarios", usuario["id"],
                                      None, {"acao": "troca_senha_propria"})
                        st.success("✅ Senha alterada! Faça login novamente.")
                        fazer_logout()
                        st.rerun()

        if st.button("🔄 Recarregar", use_container_width=True):
            limpar_cache()
            st.rerun()

        if st.button("🚪 Sair", use_container_width=True):
            log_async("LOGOUT", "usuarios", dados_novos={"email": usuario["email"]})
            processar_logs_pendentes()
            fazer_logout()
            st.rerun()

    # ============================================
    # TABS POR ROLE
    # ============================================
    if is_admin():
        tabs = st.tabs([
            "📅 Escala",
            "👥 Trabalhadores",
            "🏖️ Férias",                    # ← NOVA
            "📆 Dias Especiais",
            "📊 Relatórios",
            "📤 Exportar / Importar",
            "🔐 Usuários",
            "📝 Logs",
        ])
        (tab_escala, tab_trab, tab_ferias, tab_dias,
         tab_rel, tab_export, tab_users, tab_logs) = tabs

        with tab_escala:
            aba_escala()
        with tab_trab:
            aba_trabalhadores()
        with tab_ferias:
            aba_ferias()
        with tab_dias:
            aba_dias_especiais()
        with tab_rel:
            aba_relatorios()
        with tab_export:
            sub_tab_exp, sub_tab_imp = st.tabs(["📤 Exportar", "📥 Importar"])
            with sub_tab_exp:
                aba_exportacao()
            with sub_tab_imp:
                aba_importacao()
        with tab_users:
            aba_usuarios()
        with tab_logs:
            aba_logs()

    elif is_editor():
        tabs = st.tabs([
            "📅 Escala",
            "🏖️ Férias",
            "📆 Dias Especiais",
            "📊 Relatórios",
            "📤 Exportar",
        ])
        tab_escala, tab_ferias, tab_dias, tab_rel, tab_export = tabs

        with tab_escala:
            aba_escala()
        with tab_ferias:
            aba_ferias()
        with tab_dias:
            aba_dias_especiais()
        with tab_rel:
            aba_relatorios()
        with tab_export:
            aba_exportacao()

    else:
        # VIEWER: vê apenas Escala, Relatórios e Exportar
        tabs = st.tabs([
            "📅 Escala",
            "🏖️ Férias",
            "📊 Relatórios",
            "📆 Dias Especiais",
        ])
        tab_escala, tab_ferias, tab_rel, tab_dias = tabs

        with tab_escala:
            aba_escala()
        with tab_ferias:
            aba_ferias()
        with tab_rel:
            aba_relatorios()
        with tab_dias:
            aba_dias_especiais()


# ============================================
# ABA: EXPORTAÇÃO
# ============================================
def aba_exportacao():
    st.markdown("### 📤 Exportar Escala")
    st.caption("Exporte os dados da escala em JSON, CSV ou XLSX.")

    col1, col2 = st.columns(2)
    with col1:
        opcao_periodo = st.radio(
            "Período",
            ["Mês específico", "Completa (todo o banco)"],
            horizontal=True
        )

    ano_sel = None
    mes_sel = None
    if opcao_periodo == "Mês específico":
        with col2:
            anos = CalendarService.get_anos_disponiveis()
            ano_sel = st.selectbox("Ano", anos, key="export_ano")
            meses = CalendarService.get_meses(ano_sel)
            mes_nome_sel = st.selectbox(
                "Mês",
                [m[1] for m in meses],
                key="export_mes"
            )
            mes_sel = [m[0] for m in meses if m[1] == mes_nome_sel][0]

    dados = export_service.get_dados_escala(ano_sel, mes_sel)

    if not dados:
        st.warning("Nenhum dado encontrado para exportar.")
        return

    st.success(f"✅ {len(dados)} registros prontos para exportação")

    with st.expander("👁️ Pré-visualizar dados"):
        st.dataframe(pd.DataFrame(dados).head(20), use_container_width=True)

    st.markdown("---")
    st.markdown("#### Escolha o formato:")

    nome_base = f"escala_{ano_sel}_{mes_sel:02d}" if ano_sel else "escala_completa"

    col_json, col_csv, col_xlsx = st.columns(3)

    with col_json:
        st.download_button(
            label="📄 JSON",
            data=export_service.to_json(dados),
            file_name=f"{nome_base}.json",
            mime="application/json",
            use_container_width=True
        )

    with col_csv:
        st.download_button(
            label="📊 CSV",
            data=export_service.to_csv(dados),
            file_name=f"{nome_base}.csv",
            mime="text/csv",
            use_container_width=True
        )

    with col_xlsx:
        st.download_button(
            label="📗 XLSX",
            data=export_service.to_xlsx(dados),
            file_name=f"{nome_base}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

if __name__ == "__main__":
    main()