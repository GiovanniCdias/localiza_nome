"""Mapas de letras confirmados e reconstrução do texto (PDFs com letras codificadas)."""

MAPA_VERDANA = {
    "\ue01b": "A", "\ue01c": "B", "\ue01d": "C",
    "\ue01e": "D", "\ue01f": "E", "\ue020": "F",
    "\ue021": "G", "\ue022": "H", "\ue023": "I",
    "\ue024": "J", "\ue026": "L", "\ue027": "M",
    "\ue028": "N", "\ue029": "O", "\ue02a": "P",
    "\ue02b": "Q", "\ue02c": "R", "\ue02d": "S",
    "\ue02e": "T", "\ue02f": "U", "\ue030": "V",
    "\ue032": "X", "\ue033": "Y", "\ue034": "Z",
    "\ue039": "a", "\ue03a": "b", "\ue03b": "c",
    "\ue03c": "d", "\ue03d": "e", "\ue03e": "f",
    "\ue03f": "g", "\ue040": "h", "\ue041": "i",
    "\ue042": "j", "\ue044": "l", "\ue045": "m",
    "\ue046": "n", "\ue047": "o", "\ue048": "p",
    "\ue049": "q", "\ue04a": "r", "\ue04b": "s",
    "\ue065": "Â", "\ue067": "Ã", "\ue076": "é",
}


MAPA_NEGRITO = {
    "\ue016": "C", "\ue019": "F", "\ue01c": "I",
    "\ue022": "O", "\ue027": "T", "\ue028": "U",
    "\ue029": "V", "\ue02b": "X",
    "\ue02e": "a", "\ue030": "c", "\ue031": "d",
    "\ue032": "e", "\ue036": "i", "\ue038": "l",
    "\ue039": "m", "\ue03a": "n", "\ue03b": "o",
    "\ue03c": "p", "\ue03e": "r", "\ue03f": "s",
    "\ue040": "t", "\ue041": "u", "\ue043": "x",
    "\ue052": "Ã", "\ue053": "Ç", "\ue056": "Í",
    "\ue05a": "Ú", "\ue060": "ê",
}


MAPA_FONTE_ESPECIAL = {
    "\ue05f": "fi",
}


MAPAS_POR_FONTE = {
    "AAAAAA+IZGDXC_Verdana": MAPA_VERDANA,
    "CAAAAA+MFEBBU_Verdana-Bold": MAPA_NEGRITO,
    "FAAAAA+LMOXJW_Verdana": MAPA_FONTE_ESPECIAL,
}


FONTES_DE_SIMBOLOS = ("wingdings", "symbol")


# Medidas em pontos usadas para montar o texto da página.
MARGEM_CABECALHO = 39      # do topo, ocupados pelo cabeçalho do jornal
ESPACO_ENTRE_PALAVRAS = 0.8
TOLERANCIA_VERTICAL = 2.0  # letras nesta diferença de altura estão na mesma linha


def eh_fonte_de_simbolos(nome_fonte, fontes=FONTES_DE_SIMBOLOS):
    """Fontes de símbolos não são texto corrompido."""
    return any(simbolo in nome_fonte.lower() for simbolo in fontes)


def corrigir_caractere(caractere, mapas_extra=None):
    """
    Converte caracteres PUA conforme a fonte utilizada.

    Os mapas confirmados (MAPAS_POR_FONTE) tem prioridade. Depois deles,
    mapas_extra (identificacao automatica, so correspondencias
    confiaveis) e consultado. Sem mapeamento, o caractere original e
    preservado.
    """

    fonte = caractere["fontname"]
    texto = caractere["text"]

    mapa = MAPAS_POR_FONTE.get(fonte, {})

    if texto in mapa:
        return mapa[texto]

    if mapas_extra:
        return mapas_extra.get(fonte, {}).get(texto, texto)

    return texto
