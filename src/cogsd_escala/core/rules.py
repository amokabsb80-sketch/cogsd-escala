# src/cogsd_escala/core/rules.py
"""Regras de negócio do COGSD"""

from datetime import date, timedelta
from typing import List, Tuple
import math


class RegrasFrequencia:
    """Regras de frequência semanal"""

    # Frequência padrão
    MIN_DIAS_NORMAL = 2
    MIN_DIAS_CHEFIA = 3

    # Frequência especial (2+ dias especiais na semana)
    MIN_DIAS_NORMAL_ESPECIAL = 1
    MIN_DIAS_CHEFIA_ESPECIAL = 2

    @classmethod
    def min_dias_semana(cls, is_chefia: bool,
                        dias_especiais_semana: int) -> int:
        """
        Calcula mínimo de dias na semana

        Args:
            is_chefia: True se tem cargo de chefia
            dias_especiais_semana: qtd de feriados + pontos facultativos
        """
        if dias_especiais_semana >= 2:
            return cls.MIN_DIAS_CHEFIA_ESPECIAL if is_chefia else cls.MIN_DIAS_NORMAL_ESPECIAL
        return cls.MIN_DIAS_CHEFIA if is_chefia else cls.MIN_DIAS_NORMAL

    @classmethod
    def get_semana(cls, data_alvo: date) -> Tuple[date, date]:
        """Retorna (início, fim) da semana de uma data"""
        inicio = data_alvo - timedelta(days=data_alvo.weekday())
        fim = inicio + timedelta(days=6)
        return inicio, fim


class RegraArt12:
    """Regra de limite de 50% em trabalho remoto/híbrido (Art. 12)"""

    PERCENTUAL_MAXIMO = 0.50

    @classmethod
    def max_remotos_por_dia(cls, lotacao_efetiva: int) -> int:
        """Calcula o máximo de servidores remotos por dia (arredonda para cima)"""
        return math.ceil(lotacao_efetiva * cls.PERCENTUAL_MAXIMO)

    @classmethod
    def verificar_limite(cls, remotos_no_dia: int,
                         lotacao_efetiva: int,
                         excecoes: int = 0) -> Tuple[bool, str]:
        """
        Verifica se o limite foi respeitado

        Returns:
            (ok, mensagem)
        """
        remotos_validos = remotos_no_dia - excecoes
        maximo = cls.max_remotos_por_dia(lotacao_efetiva)

        if remotos_validos > maximo:
            return False, f"Limite excedido: {remotos_validos} remotos (máx: {maximo})"
        return True, f"Dentro do limite: {remotos_validos}/{maximo}"


# Adicionar em src/cogsd_escala/core/rules.py

class RegrasFerias:
    """Regras de cadastro de férias"""

    DIAS_POR_ANO = 30  # Total por ano de competência
    MAX_PERIODOS = 3  # Máximo de períodos
    INTERVALO_MINIMO_ENTRE_PERIODOS = 10  # Dias consecutivos entre períodos

    @classmethod
    def validar_periodo(cls, data_inicio: date, data_fim: date) -> tuple[bool, str]:
        """Valida um período individual de férias"""
        if data_fim < data_inicio:
            return False, "Data de fim deve ser posterior à data de início"

        return True, "OK"

    @classmethod
    def validar_intervalo_entre_periodos(cls, novo_inicio: date, novo_fim: date,
                                         periodos_existentes: list) -> tuple[bool, str]:
        """
        Verifica se há pelo menos 10 dias consecutivos entre os períodos.

        Significa que, se um período termina em 10/01,
        o próximo só pode começar em 21/01 ou depois (10 dias de intervalo).
        """
        for p in periodos_existentes:
            p_inicio = date.fromisoformat(p["data_inicio"])
            p_fim = date.fromisoformat(p["data_fim"])

            # Verifica sobreposição (fim de um >= início do outro)
            if not (novo_fim < p_inicio or novo_inicio > p_fim):
                return False, (
                    f"Sobreposição com período existente: "
                    f"{p_inicio.strftime('%d/%m/%Y')} a {p_fim.strftime('%d/%m/%Y')}"
                )

            # Verifica intervalo mínimo (10 dias entre)
            # Se o novo vem DEPOIS do existente
            if novo_inicio > p_fim:
                dias_intervalo = (novo_inicio - p_fim).days - 1
                if dias_intervalo < cls.INTERVALO_MINIMO_ENTRE_PERIODOS:
                    return False, (
                        f"Intervalo insuficiente entre períodos. "
                        f"Após {p_fim.strftime('%d/%m/%Y')}, o próximo "
                        f"período só pode começar em "
                        f"{(p_fim + __import__('datetime').timedelta(days=cls.INTERVALO_MINIMO_ENTRE_PERIODOS + 1)).strftime('%d/%m/%Y')} "
                        f"(atual: {dias_intervalo} dias de intervalo, "
                        f"mínimo: {cls.INTERVALO_MINIMO_ENTRE_PERIODOS})"
                    )

            # Se o novo vem ANTES do existente
            if novo_fim < p_inicio:
                dias_intervalo = (p_inicio - novo_fim).days - 1
                if dias_intervalo < cls.INTERVALO_MINIMO_ENTRE_PERIODOS:
                    return False, (
                        f"Intervalo insuficiente entre períodos. "
                        f"Antes de {p_inicio.strftime('%d/%m/%Y')}, o "
                        f"período anterior deve terminar até "
                        f"{(p_inicio - __import__('datetime').timedelta(days=cls.INTERVALO_MINIMO_ENTRE_PERIODOS + 1)).strftime('%d/%m/%Y')} "
                        f"(atual: {dias_intervalo} dias de intervalo, "
                        f"mínimo: {cls.INTERVALO_MINIMO_ENTRE_PERIODOS})"
                    )

        return True, "OK"

    @classmethod
    def validar_total_anual(cls, periodos: list, novo_dias: int) -> tuple[bool, str]:
        """Verifica se o total de dias não ultrapassa 30 por ano"""
        total_atual = sum(p["dias"] for p in periodos)
        total_novo = total_atual + novo_dias

        if total_novo > cls.DIAS_POR_ANO:
            return False, (
                f"Total de dias ultrapassa o limite de {cls.DIAS_POR_ANO} "
                f"(atual: {total_atual}, novo: {novo_dias}, total: {total_novo})"
            )

        return True, "OK"

    @classmethod
    def validar_max_periodos(cls, periodos: list) -> tuple[bool, str]:
        """Verifica se não ultrapassou o máximo de 3 períodos"""
        if len(periodos) >= cls.MAX_PERIODOS:
            return False, (
                f"Limite de {cls.MAX_PERIODOS} períodos atingido. "
                f"Para adicionar outro, remova um existente."
            )
        return True, "OK"

    @classmethod
    def validar_novo_periodo(cls, data_inicio: date, data_fim: date,
                             periodos_existentes: list) -> tuple[bool, list]:
        """
        Validação completa de um novo período

        Returns:
            (valido, lista_de_erros)
        """
        erros = []

        # 1. Valida período individual
        ok, msg = cls.validar_periodo(data_inicio, data_fim)
        if not ok:
            erros.append(msg)

        # 2. Verifica máximo de períodos
        ok, msg = cls.validar_max_periodos(periodos_existentes)
        if not ok:
            erros.append(msg)

        # 3. Verifica sobreposição + intervalo
        ok, msg = cls.validar_intervalo_entre_periodos(
            data_inicio, data_fim, periodos_existentes
        )
        if not ok:
            erros.append(msg)

        # 4. Verifica total anual
        if data_inicio <= data_fim:
            dias = (data_fim - data_inicio).days + 1
            ok, msg = cls.validar_total_anual(periodos_existentes, dias)
            if not ok:
                erros.append(msg)

        return len(erros) == 0, erros