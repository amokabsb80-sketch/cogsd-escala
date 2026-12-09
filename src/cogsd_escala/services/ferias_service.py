# src/cogsd_escala/services/ferias_service.py
"""Serviço de gerenciamento de férias"""

from datetime import date
from typing import List, Dict, Optional, Tuple
from ..core.rules import RegrasFerias


class FeriasService:
    """Gerencia cadastro e validação de férias"""

    def __init__(self, repo):
        self.repo = repo

    def listar_por_trabalhador(self, trabalhador_id: str,
                               ano_competencia: int = None) -> List[Dict]:
        """Lista férias de um trabalhador (opcionalmente filtrado por ano)"""
        ferias = self.repo.listar_ferias_por_trabalhador(trabalhador_id)

        if ano_competencia:
            ferias = [f for f in ferias if f["ano_competencia"] == ano_competencia]

        return ferias

    def resumo_por_ano(self, trabalhador_id: str, ano: int) -> Dict:
        """
        Retorna resumo do ano:
        - dias usados
        - dias restantes
        - periodos cadastrados
        """
        ferias = self.listar_por_trabalhador(trabalhador_id, ano)

        dias_usados = sum(f["dias"] for f in ferias)
        dias_restantes = RegrasFerias.DIAS_POR_ANO - dias_usados

        return {
            "ano": ano,
            "dias_usados": dias_usados,
            "dias_restantes": dias_restantes,
            "total_periodos": len(ferias),
            "periodos": ferias,
        }

    def validar_novo_periodo(self, trabalhador_id: str, ano: int,
                             data_inicio: date, data_fim: date) -> Tuple[bool, List[str]]:
        """Valida um novo período de férias"""
        periodos_existentes = self.listar_por_trabalhador(trabalhador_id, ano)
        return RegrasFerias.validar_novo_periodo(
            data_inicio, data_fim, periodos_existentes
        )

    def adicionar(self, trabalhador_id: str, ano_competencia: int,
                  data_inicio: date, data_fim: date,
                  observacoes: str = "", created_by: str = "",
                  sincronizar_escala: bool = True) -> str:
        """Adiciona um período de férias e sincroniza com a escala"""
        # Valida
        valido, erros = self.validar_novo_periodo(
            trabalhador_id, ano_competencia, data_inicio, data_fim
        )

        if not valido:
            raise ValueError("; ".join(erros))

        # Calcula dias
        dias = (data_fim - data_inicio).days + 1

        # Salva
        novo = {
            "trabalhador_id": trabalhador_id,
            "ano_competencia": ano_competencia,
            "data_inicio": data_inicio.isoformat(),
            "data_fim": data_fim.isoformat(),
            "dias": dias,
            "observacoes": observacoes,
            "created_by": created_by,
        }

        ferias_id = self.repo.adicionar_ferias(novo)
        print(f"🔵 DEBUG: Férias salvas com ID {ferias_id}")

        # Sincroniza com a escala (adiciona cada dia com ocorrência "Férias")
        if sincronizar_escala:
            print(f"🔵 DEBUG: Sincronizando {data_inicio} a {data_fim}...")
            dias = self.sincronizar_com_escala(trabalhador_id, data_inicio, data_fim)
            print(f"🔵 DEBUG: {dias} dias sincronizados")

        return ferias_id

    def atualizar(self, ferias_id: str, trabalhador_id: str = None,
                  data_inicio: date = None, data_fim: date = None,
                  **campos):
        """Atualiza um período de férias e re-sincroniza a escala"""
        ferias_antigas = self.repo.buscar_ferias(ferias_id)

        if not ferias_antigas:
            raise ValueError(f"Férias {ferias_id} não encontrada")

        # ============================================
        # CORREÇÃO: inclui as datas no dict de campos
        # (senão a tabela `ferias` não é atualizada)
        # ============================================
        if data_inicio:
            campos["data_inicio"] = data_inicio.isoformat()
        if data_fim:
            campos["data_fim"] = data_fim.isoformat()

        # Recalcula dias se as datas mudaram
        if data_inicio and data_fim:
            campos["dias"] = (data_fim - data_inicio).days + 1

        # Atualiza o registro no banco
        self.repo.atualizar_ferias(ferias_id, **campos)

        # Re-sincroniza a escala (se as datas mudaram)
        if data_inicio and data_fim:
            data_ini_antiga = date.fromisoformat(ferias_antigas["data_inicio"])
            data_fim_antiga = date.fromisoformat(ferias_antigas["data_fim"])
            trab_id = trabalhador_id or ferias_antigas["trabalhador_id"]

            # Remove no período expandido (min → max)
            data_min = min(data_ini_antiga, data_inicio)
            data_max = max(data_fim_antiga, data_fim)

            self.remover_da_escala(trab_id, data_min, data_max)

            # Re-sincroniza com as novas datas
            self.sincronizar_com_escala(trab_id, data_inicio, data_fim)

    def sincronizar_com_escala(self, trabalhador_id: str, data_inicio: date,
                               data_fim: date, turno: str = "Diurno") -> int:
        """
        Cria entradas na escala para cada dia do período de férias.
        Remove entradas existentes no mesmo período antes de criar.

        Returns:
            Número de dias sincronizados
        """
        from datetime import timedelta

        dias_sincronizados = 0
        dia_corrente = data_inicio

        while dia_corrente <= data_fim:
            # Remove entradas existentes neste dia para este trabalhador
            escalas_dia = self.repo.listar_escalas_por_data(dia_corrente)
            for e in escalas_dia:
                if e["trabalhador_id"] == trabalhador_id:
                    self.repo.remover_escala(e["id"])

            # Adiciona nova entrada com ocorrência "Férias" (SEM turno)
            nova_escala = {
                "data": dia_corrente.isoformat(),
                "trabalhador_id": trabalhador_id,
                "turno": None,  # ← Sem turno quando é ocorrência
                "ocorrencia": "Férias",
            }
            self.repo.adicionar_escala(nova_escala)
            dias_sincronizados += 1

            dia_corrente += timedelta(days=1)

        return dias_sincronizados

    def remover_da_escala(self, trabalhador_id: str, data_inicio: date,
                          data_fim: date) -> int:
        """Remove TODAS as entradas de 'Férias' do trabalhador no período (DELETE direto)"""
        return self.repo.remover_ferias_do_trabalhador_periodo(
            trabalhador_id, data_inicio, data_fim
        )

    def remover(self, ferias_id: str):
        """Remove um período de férias e limpa a escala"""
        print(f"🔵 DEBUG: Removendo férias {ferias_id}")

        # Busca o registro antes de remover
        ferias = self.repo.buscar_ferias(ferias_id)

        if ferias:
            print(f"🔵 DEBUG: Férias encontradas: {ferias['data_inicio']} a {ferias['data_fim']}")

            # Remove as entradas da escala
            data_ini = date.fromisoformat(ferias["data_inicio"])
            data_fim = date.fromisoformat(ferias["data_fim"])

            try:
                dias = self.remover_da_escala(ferias["trabalhador_id"], data_ini, data_fim)
                print(f"🔵 DEBUG: {dias} dias removidos da escala")
            except Exception as e:
                print(f"🔴 ERRO ao remover da escala: {e}")
        else:
            print(f"🔴 DEBUG: Férias {ferias_id} não encontradas")

        # Remove o registro de férias
        self.repo.remover_ferias(ferias_id)
        print(f"🔵 DEBUG: Férias {ferias_id} removidas do banco")

    def reconciliar_ferias(self) -> dict:
        """
        Remove entradas de 'Férias' na tabela escalas que NÃO têm
        correspondência na tabela ferias (dados órfãos).

        Returns:
            Dict com estatísticas
        """
        from datetime import timedelta

        # Pega todas as férias cadastradas
        todas_ferias = self.repo.listar_todas_ferias()

        # Cria um set de (trabalhador_id, data) válidos
        datas_validas = set()
        for f in todas_ferias:
            data_ini = date.fromisoformat(f["data_inicio"])
            data_fim = date.fromisoformat(f["data_fim"])
            dia = data_ini
            while dia <= data_fim:
                datas_validas.add((f["trabalhador_id"], dia.isoformat()))
                dia += timedelta(days=1)

        # Busca todas as entradas de 'Férias' na escala
        escalas_ferias = self.repo.listar_escalas_por_ocorrencia("Férias")

        # Remove as que NÃO estão em datas_validas
        removidas = 0
        mantidas = 0
        for e in escalas_ferias:
            chave = (e["trabalhador_id"], e["data"])
            if chave in datas_validas:
                mantidas += 1
            else:
                self.repo.remover_escala(e["id"])
                removidas += 1

        return {
            "total_escalas_ferias": len(escalas_ferias),
            "total_ferias_cadastradas": len(todas_ferias),
            "removidas": removidas,
            "mantidas": mantidas,
        }