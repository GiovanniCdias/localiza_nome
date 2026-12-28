"""Lê o DOE inteiro (texto corrido e tabelas) na ordem de leitura."""
import re
import unicodedata

import pdfplumber

from letras import (ESPACO_ENTRE_PALAVRAS, MARGEM_CABECALHO, TOLERANCIA_VERTICAL,
                    corrigir_caractere, eh_fonte_de_simbolos)
from letras.identificar import recuperar_pagina

CABECALHOS_TABELA = {"MATRICULA", "NOME", "CARGO", "A CONTAR"}
# títulos de atos que o Diário às vezes imprime sem negrito
ATOS_SEM_NEGRITO = {"REVOGAR", "RETIFICAR", "TORNAR SEM EFEITO", "ERRATA", "SUSPENDER"}
TITULO_DE_ATO = re.compile(r"(PORTARIA|EDITAL|ATO:|TERMO|CONTRATO|DECRETO|RESOLUCAO)")


def sem_acentos(texto):
    """Mantém o mesmo tamanho do original, para recortar trechos pela posição."""
    saida = []
    for c in texto:
        base = unicodedata.normalize("NFKD", c)[0].upper()
        saida.append(base[0] if base else " ")
    return "".join(saida)


def normalizar_texto(valor):
    return " ".join(sem_acentos(str(valor)).split())


class Documento:
    def __init__(self):
        self.partes, self.tamanho = [], 0
        self.paginas, self.temas = [], []  # (posição, valor)
        self.ilegiveis, self.sem_texto = [], []
        self.tabelas = []  # (início, fim) de cada linha de tabela no texto

    def acrescentar(self, linha, negrito=False):
        linha = " ".join(linha.split())
        if not linha:
            return
        plano = normalizar_texto(linha)
        titulo_de_ato = negrito and TITULO_DE_ATO.match(plano)   # "PORTARIA ..." não é tema
        if plano.startswith("PROTOCOLO:"):  # fim de uma matéria
            self.temas.append((self.tamanho, ""))
        elif (not titulo_de_ato and (negrito or plano in ATOS_SEM_NEGRITO) and linha.isupper()
              and 4 <= len(linha) <= 60 and not any(c.isdigit() for c in linha)
              and plano not in CABECALHOS_TABELA):
            self.temas.append((self.tamanho, linha))
        if re.search(r"[^\W\d_]-$", linha):    # MEN-/DES vira MENDES
            linha = linha[:-1]
        elif not re.search(r"\d-$", linha):    # entre números o hífen fica
            linha += " "
        if linha.rstrip().endswith("|"):
            self.tabelas.append((self.tamanho, self.tamanho + len(linha)))
        self.partes.append(linha)
        self.tamanho += len(linha)

    def fechar(self):
        self.texto = "".join(self.partes)
        self.plano = sem_acentos(self.texto)


def _linhas(caracteres, meio):
    """Agrupa letras em linhas, separando as duas colunas do jornal."""
    grupos = []
    for c in sorted(caracteres, key=lambda c: (c["top"], c["x0"])):
        if grupos and abs(c["top"] - grupos[-1][0]["top"]) <= TOLERANCIA_VERTICAL:
            grupos[-1].append(c)
        else:
            grupos.append([c])
    for grupo in grupos:
        grupo.sort(key=lambda c: c["x0"])
        trecho = [grupo[0]]
        for c in grupo[1:]:
            anterior = trecho[-1]
            if c["x0"] - anterior["x1"] > 8 and anterior["x1"] <= meio + 12 and c["x0"] >= meio - 12:
                yield trecho
                trecho = []
            trecho.append(c)
        yield trecho


def _texto(letras, mapas):
    saida, anterior = "", None
    for c in letras:
        if anterior is not None and c["x0"] - anterior["x1"] > ESPACO_ENTRE_PALAVRAS:
            saida += " "
        saida += corrigir_caractere(c, mapas)
        anterior = c
    return saida


def _dentro(c, caixa):
    x, y = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
    return caixa[0] <= x <= caixa[2] and caixa[1] <= y <= caixa[3]


def _celula(letras, caixa, meio, mapas):
    linhas = _linhas([c for c in letras if _dentro(c, caixa)], meio * 4)  # sem separar colunas
    texto = "\n".join(_texto(l, mapas) for l in linhas)
    # palavra quebrada dentro da célula se junta; hífen de matrícula fica
    texto = re.sub(r"(?<=[^\W\d_])-\n", "", texto).replace("-\n", "-")
    return " ".join(texto.split())


def _blocos_da_pagina(pagina, letras, mapas):
    """Devolve (topo, x0, x1, [(texto, negrito)]) de linhas e tabelas."""
    meio = pagina.width / 2
    blocos, usadas = [], set()
    for tabela in pagina.find_tables():
        if tabela.bbox[1] < MARGEM_CABECALHO or len(tabela.rows[0].cells) < 2:
            continue
        internas = [c for c in letras if _dentro(c, tabela.bbox)]
        usadas.update(map(id, internas))
        linhas = [(" | ".join(_celula(internas, c, meio, mapas) for c in linha.cells if c) + " |", False)
                  for linha in tabela.rows]
        blocos.append((tabela.bbox[1], tabela.bbox[0], tabela.bbox[2], linhas))
    for linha in _linhas([c for c in letras if id(c) not in usadas], meio):
        visiveis = [c for c in linha if c["text"].strip()]
        if not visiveis:
            continue
        negrito = sum("bold" in c["fontname"].lower() for c in visiveis) >= 0.9 * len(visiveis)
        blocos.append((visiveis[0]["top"], visiveis[0]["x0"], visiveis[-1]["x1"],
                       [(_texto(linha, mapas), negrito)]))
    return blocos


def _ordem_de_leitura(blocos, meio):
    """Coluna esquerda e depois a direita; o que ocupa a largura toda divide a página."""
    esquerda, direita = [], []
    for bloco in sorted(blocos, key=lambda b: (b[0], b[1])):
        if bloco[2] <= meio + 15:
            esquerda.append(bloco)
        elif bloco[1] >= meio - 15:
            direita.append(bloco)
        else:
            yield from esquerda + direita
            esquerda, direita = [], []
            yield bloco
    yield from esquerda + direita


def _numero_impresso(cabecalho):
    """Número da página impresso no cabeçalho do Diário (no início ou no fim)."""
    texto = re.sub(r"[\ue000-\uf8ff]", " ", cabecalho).strip()
    achado = re.match(r"(\d{1,4})(?![\d.])", texto) or re.search(r"(?<![\d.])(\d{1,4})$", texto)
    if achado and not 1900 < int(achado.group(1)) < 2100:
        return int(achado.group(1))
    return ""


def ler_doe(caminho, mapas, avisar=print, guardadas=None):
    doc = Documento()
    with pdfplumber.open(caminho) as pdf:
        total = len(pdf.pages)
        for numero, pagina in enumerate(pdf.pages, 1):
            if numero % 25 == 0 or numero == total:
                avisar(f"   lendo página {numero} de {total}")
            recuperar_pagina(guardadas or {}, numero - 1, pagina)
            cabecalho = [c for c in pagina.chars if c["top"] < MARGEM_CABECALHO]
            topo = " ".join(_texto(l, mapas) for l in _linhas(cabecalho, pagina.width))
            doc.paginas.append((doc.tamanho, (numero, _numero_impresso(topo))))
            letras = [c for c in pagina.chars
                      if c["top"] >= MARGEM_CABECALHO and not eh_fonte_de_simbolos(c["fontname"])]
            if len(letras) < 200:
                doc.sem_texto.append(numero)
            # letra ainda codificada (marcadores soltos, como U+E001, não contam)
            ruins = sum(1 for c in letras
                        if re.match(r"\(cid:|[\ue000-\uf8ff]", corrigir_caractere(c, mapas))
                        and c["text"] != "\ue001")
            if ruins:
                doc.ilegiveis.append((numero, ruins))
            for bloco in _ordem_de_leitura(_blocos_da_pagina(pagina, letras, mapas), pagina.width / 2):
                for linha, negrito in bloco[3]:
                    doc.acrescentar(linha, negrito)
            pagina.close()
    doc.fechar()
    return doc
