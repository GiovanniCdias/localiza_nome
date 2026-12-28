"""
localiza_nome: cruza cada DOE da pasta entrada/ com as planilhas da pasta BASE_DADOS/.

Uso:  python main.py
Resultado: saida/NOME_DO_PDF_resultado.xlsx
"""
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

try:
    from cruzamento import cruzar, ler_base
    from exportacao import salvar
    from leitura import ler_doe
    from letras import FONTES_DE_SIMBOLOS, MAPAS_POR_FONTE
    from letras.identificar import analisar_pdf_seguro
except ModuleNotFoundError as falta:
    sys.exit(f"Falta a biblioteca '{falta.name}'. Rode: python -m pip install -r requirements.txt")


def registrar_erro(titulo, detalhe):
    """Anota o erro em saida/erros.log, para quem for dar suporte."""
    Path("saida").mkdir(exist_ok=True)
    with open(Path("saida") / "erros.log", "a", encoding="utf-8") as arquivo:
        arquivo.write(f"{datetime.now():%d/%m/%Y %H:%M} - {titulo}\n{detalhe}\n")


def processar(pdf, base, avisos_base):
    print(f"\n{pdf.name}\n   abrindo as páginas (etapa mais demorada)...")
    paginas = {}  # cada página é aberta uma só vez e reaproveitada na leitura
    analise = analisar_pdf_seguro(str(pdf), MAPAS_POR_FONTE, fontes_ignoradas=FONTES_DE_SIMBOLOS,
                                  guardadas=paginas)
    if analise.aprendidas:
        print(f"   letras novas aprendidas: {', '.join(sorted(set(analise.aprendidas)))}")
    doc = ler_doe(pdf, analise.mapas_automaticos, guardadas=paginas)
    citados = cruzar(base, doc)

    avisos = list(avisos_base) + analise.avisos_aprendizado
    if analise.erro:
        avisos.append(f"A decifração de letras falhou: {analise.erro}")
    if doc.sem_texto:
        avisos.append(f"Páginas do PDF com pouco ou nenhum texto (conferir à mão): {doc.sem_texto}")
    if doc.ilegiveis:
        detalhe = ", ".join(f"{p} ({n} letras)" for p, n in doc.ilegiveis)
        avisos.append(f"Páginas do PDF com letras não decifradas: {detalhe}. "
                      "Nomes afetados saem como Revisar; confira essas páginas.")
        pendentes = sorted({f"{r.codigo_unicode} ({r.estilo})" for r in analise.pendentes})
        if pendentes:
            avisos.append(f"Letras pendentes, não reconhecidas com segurança: {', '.join(pendentes)}")

    saida = Path("saida") / f"{pdf.stem}_resultado.xlsx"
    try:
        salvar(saida, base, citados, avisos)
    except PermissionError:   # resultado anterior aberto no Excel: grava com outro nome
        saida = saida.with_name(f"{saida.stem}_{datetime.now():%H%M%S}.xlsx")
        salvar(saida, base, citados, avisos)
    print(f"   {len(citados)} linhas de citação no resultado")
    for aviso in avisos:
        print(f"   AVISO: {aviso}")
    print(f"   Planilha: {saida}")


def main():
    os.chdir(Path(__file__).resolve().parent)
    for pasta in ("entrada", "BASE_DADOS", "saida"):
        Path(pasta).mkdir(exist_ok=True)

    pdfs = sorted(p for p in Path("entrada").iterdir() if p.suffix.lower() == ".pdf")
    if not pdfs:
        sys.exit("Coloque o PDF do DOE na pasta entrada/")
    base, avisos = ler_base("BASE_DADOS")
    if base.empty:
        sys.exit("\n".join(["Nenhum registro na pasta BASE_DADOS/"] + avisos))
    print(f"{len(base)} registros lidos da BASE_DADOS")

    for pdf in pdfs:
        try:
            processar(pdf, base, avisos)
        except Exception as erro:
            registrar_erro(pdf.name, traceback.format_exc())
            print(f"   ERRO em {pdf.name}: {type(erro).__name__}: {erro}")
            print("   Detalhes em saida/erros.log")


if __name__ == "__main__":
    main()
