"""Calcula o resumo e grava o Excel (abas Resultado, Resumo e Avisos)."""
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

from cruzamento import COLUNAS, pessoas_unicas

LARGURAS = [40, 18, 32, 10, 34, 66]
CORES = {"Confirmado": "E2F0D9", "Revisar": "FFF2CC"}


def resumir(base, citados):
    """Conta pessoas (nome + matrícula), não ocorrências."""
    total = len(pessoas_unicas(base))
    confirmada = (citados.assign(ok=citados["Status de correspondência"] == "Confirmado")
                  .groupby(["chave", "Matrícula"])["ok"].any())
    return pd.DataFrame({
        "Situação": ["Pessoas pesquisadas", "Confirmadas", "Somente para revisar", "Não localizadas"],
        "Total": [total, int(confirmada.sum()), int((~confirmada).sum()), total - len(confirmada)]})


def _formatar(aba, larguras):
    for coluna, largura in zip(aba.columns, larguras):
        aba.column_dimensions[coluna[0].column_letter].width = largura
        titulo = coluna[0].value
        for celula in coluna:
            if celula.data_type == "f":
                celula.data_type = "s"  # texto do PDF ou da lista nunca vira fórmula
            celula.alignment = Alignment(wrap_text=True, vertical="top")
            if celula.row == 1:
                celula.font = Font(bold=True, color="FFFFFF")
                celula.fill = PatternFill("solid", fgColor="1F4E78")
            elif titulo == "Status de correspondência":
                cor = CORES.get(str(celula.value).split(":")[0])
                if cor:
                    celula.fill = PatternFill("solid", fgColor=cor)
    aba.freeze_panes = "A2"


def salvar(caminho, base, citados, avisos):
    abas = [("Resultado", citados[COLUNAS], LARGURAS),
            ("Resumo", resumir(base, citados), [30, 12])]
    if avisos:
        abas.append(("Avisos", pd.DataFrame({"Aviso": avisos}), [110]))
    with pd.ExcelWriter(caminho, engine="openpyxl") as escritor:
        for titulo, tabela, larguras in abas:
            limpa = tabela.map(lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)
            limpa.to_excel(escritor, sheet_name=titulo, index=False)
            _formatar(escritor.sheets[titulo], larguras)
        resultado = escritor.sheets["Resultado"]
        resultado.auto_filter.ref = resultado.dimensions
