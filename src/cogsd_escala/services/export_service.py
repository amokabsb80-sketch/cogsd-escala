# src/cogsd_escala/services/export_service.py
"""Serviço de exportação e importação de dados"""

import json
import pandas as pd
from io import BytesIO
from typing import List, Dict, Optional
from datetime import date


class ExportService:
    """Gerencia exportação e importação de escalas"""

    def __init__(self, repo):
        self.repo = repo

    def get_dados_escala(self, ano: Optional[int] = None,
                         mes: Optional[int] = None) -> List[Dict]:
        """Busca dados para exportação (com filtro opcional de mês/ano)"""
        if ano and mes:
            escalas = self.repo.listar_escalas_do_mes(ano, mes)
        else:
            escalas = self.repo.listar_todas_escalas()

        trabalhadores = {t["id"]: t for t in self.repo.listar_trabalhadores()}

        dados = []
        for e in escalas:
            trab = trabalhadores.get(e["trabalhador_id"], {})
            dados.append({
                "id": e["id"],
                "data": e["data"],
                "turno": e.get("turno"),
                "ocorrencia": e.get("ocorrencia"),
                "trabalhador_id": e["trabalhador_id"],
                "trabalhador_nome": trab.get("nome", "—"),
                "trabalhador_setor": trab.get("setor"),
                "trabalhador_cargo": trab.get("cargo"),
            })

        dados.sort(key=lambda x: x["data"])
        return dados

    def to_json(self, dados: List[Dict]) -> bytes:
        """Converte dados para JSON (bytes)"""
        return json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")

    def to_csv(self, dados: List[Dict]) -> bytes:
        """Converte dados para CSV (bytes)"""
        df = pd.DataFrame(dados)
        return df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")

    def to_xlsx(self, dados: List[Dict]) -> bytes:
        """Converte dados para XLSX (bytes)"""
        df = pd.DataFrame(dados)
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Escala")
        return buffer.getvalue()

    def validar_importacao(self, dados: List) -> tuple[bool, str]:
        """Valida estrutura do JSON de importação"""
        if not isinstance(dados, list):
            return False, "O JSON deve conter uma lista de turnos."

        if not dados:
            return False, "O arquivo está vazio."

        campos_obrigatorios = {"data", "trabalhador_id"}
        for i, item in enumerate(dados[:5]):
            if not isinstance(item, dict):
                return False, f"Item {i + 1} não é um objeto válido."
            if not campos_obrigatorios.issubset(item.keys()):
                return False, (
                    f"Item {i + 1} não tem os campos obrigatórios: "
                    f"{campos_obrigatorios}"
                )

        return True, "OK"

    def importar(self, dados: List[Dict]) -> int:
        """Importa (substitui) todas as escalas"""
        # Limpa tudo
        self.repo.limpar_tudo()

        # Insere os novos
        inseridos = 0
        for item in dados:
            novo = {
                "data": item["data"],
                "trabalhador_id": item["trabalhador_id"],
                "turno": item.get("turno"),
                "ocorrencia": item.get("ocorrencia"),
            }
            self.repo.adicionar_escala(novo)
            inseridos += 1

        return inseridos