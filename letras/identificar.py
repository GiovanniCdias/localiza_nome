"""
identificar.py - identificacao automatica de caracteres desconhecidos.

Sao "desconhecidos" os codigos PUA (ex.: \\ue01b) e os codigos "(cid:N)"
(fontes sem ToUnicode) que ainda nao tem mapeamento.

Fluxo:
    1. Detecta (fonte, codigo) que ainda nao tem mapeamento.
    2. Extrai o desenho de cada glifo na fonte embutida do PDF.
    3. Compara com os glifos ja confirmados (biblioteca.py).
    4. Classifica cada glifo em:

        CONFIAVEL         desenho IDENTICO a um unico texto confirmado,
                          no mesmo estilo de fonte, sem contradicao.
                          Este e o unico caso aplicado automaticamente.
        CONFERENCIA       ha sugestoes (desenho parecido, ambiguo ou de
                          outro estilo), mas uma pessoa precisa decidir.
                          NADA e aplicado.
        NAO_IDENTIFICADO  sem correspondencia aceitavel ou sem como ler
                          o glifo. NADA e aplicado.

Regra de seguranca: so correspondencia exata automatica. Semelhanca
visual, por maior que seja, nunca e aplicada sozinha. Em qualquer duvida
o caractere original permanece no texto.
"""

import hashlib
import hmac
import json
import os
import pickle
import re
import secrets
import zlib
import unicodedata
from dataclasses import dataclass, field

import pdfplumber
from fontTools.agl import toUnicode as texto_do_nome_agl

from . import (ESPACO_ENTRE_PALAVRAS, FONTES_DE_SIMBOLOS, MARGEM_CABECALHO, TOLERANCIA_VERTICAL,
               eh_fonte_de_simbolos)
from . import biblioteca as biblioteca_modulo
from .biblioteca import Biblioteca, referencia_de_desenho
from .glifos import (
    carregar_fontes_embutidas,
    cid_do_codigo,
    desenhar_glifo,
    eh_codigo_cid,
    estilo_da_fonte,
    localizar_glifo,
    similaridade,
)

CONFIAVEL = "confiavel"
CONFERENCIA = "conferencia"
NAO_IDENTIFICADO = "nao_identificado"

# Semelhanca minima (0 a 1) para listar uma sugestao.
LIMIAR_SUGESTAO = 0.85
MAX_SUGESTOES = 3

JANELA_CONTEXTO = 14
MAX_CONTEXTOS = 3

PUA_INICIO = "\ue000"
PUA_FIM = "\uf8ff"

# Nomes de glifo que nao dizem nada sobre o caractere.
_NOME_GENERICO = re.compile(
    r"^(\.notdef|(uni|u)[0-9A-Fa-f]{4,6}|glyph\d+|g\d+|cid\d+|gid\d+)$"
)


@dataclass
class Candidato:
    """Texto possivel para um glifo."""

    texto: str
    pontuacao: float  # 1.0 = desenho identico
    tipo: str         # "exata" ou "visual"
    estilo: str
    origem: str       # origem da referencia na biblioteca


@dataclass
class ResultadoGlifo:
    """Resultado da analise de um (fonte, codigo)."""

    fonte: str
    codigo: str
    ocorrencias: int
    paginas: list
    status: str
    texto: str = None
    candidatos: list = field(default_factory=list)
    motivo: str = ""
    assinatura: str = ""
    estilo: str = ""
    nome_glifo: str = ""
    bitmap: object = None
    contextos: list = field(default_factory=list)

    @property
    def id(self):
        return f"{self.fonte}|{self.codigo_unicode}"

    @property
    def codigo_unicode(self):
        """U+XXXX para codigos PUA, ou CID:N para codigos (cid:N)."""
        cid = cid_do_codigo(self.codigo)
        if cid is not None:
            return f"CID:{cid}"
        return f"U+{ord(self.codigo):04X}"


@dataclass
class Analise:
    """Resultado completo da analise de um PDF."""

    resultados: list = field(default_factory=list)
    mapas_automaticos: dict = field(default_factory=dict)
    erro: str = None
    aprendidas: list = field(default_factory=list)  # letras novas gravadas
    avisos_aprendizado: list = field(default_factory=list)

    @property
    def confiaveis(self):
        return [r for r in self.resultados if r.status == CONFIAVEL]

    @property
    def pendentes(self):
        """Tudo que nao foi aplicado automaticamente."""
        return [r for r in self.resultados if r.status != CONFIAVEL]


# --------------------------------------------------------------------------
# Deteccao
# --------------------------------------------------------------------------

def _eh_pua(texto):
    return len(texto) == 1 and PUA_INICIO <= texto <= PUA_FIM


def _eh_desconhecivel(texto):
    """Codigo que so pode ser lido pelo desenho: PUA ou (cid:N)."""
    return _eh_pua(texto) or eh_codigo_cid(texto)


def guardar_pagina(guardadas, indice, pagina):
    """Guarda, compactado na memória, o que foi extraído da página, para não abri-la de novo."""
    objetos = {tipo: itens for tipo, itens in pagina.objects.items() if tipo != "image"}
    guardadas[indice] = zlib.compress(pickle.dumps(objetos, pickle.HIGHEST_PROTOCOL), 1)


def recuperar_pagina(guardadas, indice, pagina):
    """Devolve à página o que foi guardado. Sem cópia, o pdfplumber a lê de novo."""
    if indice in guardadas:
        pagina._objects = pickle.loads(zlib.decompress(guardadas.pop(indice)))


def _detectar_desconhecidos(pdf, mapas_conhecidos, fontes_ignoradas, guardadas=None, numeros=None):
    """
    Varre todas as paginas e retorna dict
    (fonte, codigo) -> {"ocorrencias", "paginas", "exemplos"}.

    Um exemplo e (indice_da_pagina, caractere), usado para montar contexto.
    """

    achados = {}

    for indice, pagina in enumerate(pdf.pages):
        if indice:
            pdf.pages[indice - 1].flush_cache()
        if guardadas is not None:
            guardar_pagina(guardadas, indice, pagina)
        if numeros is not None:
            numeros.update(_numeros_da_pagina(pagina.chars))
            numeros.update(_edicao_da_pagina(pagina.chars))
        for caractere in pagina.chars:
            texto = caractere["text"]
            fonte = caractere["fontname"]

            if not _eh_desconhecivel(texto):
                continue

            if eh_fonte_de_simbolos(fonte, fontes_ignoradas):
                continue

            if texto in mapas_conhecidos.get(fonte, {}):
                continue

            registro = achados.setdefault(
                (fonte, texto),
                {"ocorrencias": 0, "paginas": set(), "exemplos": []},
            )
            registro["ocorrencias"] += 1
            registro["paginas"].add(indice + 1)

            if len(registro["exemplos"]) < MAX_CONTEXTOS:
                registro["exemplos"].append((indice, caractere))

    return achados


# --------------------------------------------------------------------------
# Classificacao
# --------------------------------------------------------------------------

def _texto_do_nome_do_glifo(nome):
    """Texto que o NOME do glifo indica, ou None se o nome for generico."""

    if not nome or _NOME_GENERICO.match(nome):
        return None

    try:
        texto = texto_do_nome_agl(nome)
    except Exception:
        return None

    if not texto or any(_eh_pua(letra) for letra in texto):
        return None

    return texto


def _normalizar_comparacao(texto):
    return unicodedata.normalize("NFKC", texto)


def _candidatos_visuais(desenho, estilo, biblioteca):
    """Melhores candidatos por semelhanca visual (mesmo estilo)."""

    melhores = {}

    for ref in biblioteca.referencias:
        if ref.estilo != estilo:
            continue

        nota = similaridade(desenho.bitmap, ref.bitmap_matriz())

        if nota < LIMIAR_SUGESTAO:
            continue

        atual = melhores.get(ref.texto)
        if atual is None or nota > atual.pontuacao:
            melhores[ref.texto] = Candidato(
                texto=ref.texto,
                pontuacao=round(nota, 4),
                tipo="visual",
                estilo=ref.estilo,
                origem=ref.origem,
            )

    ordenados = sorted(
        melhores.values(), key=lambda c: c.pontuacao, reverse=True
    )
    return ordenados[:MAX_SUGESTOES]


def _classificar(resultado, desenho, biblioteca):
    """Preenche status, texto, candidatos e motivo de um resultado."""

    estilo = resultado.estilo
    exatas = biblioteca.buscar_exata(desenho.assinatura)
    mesmo_estilo = [r for r in exatas if r.estilo == estilo]
    outro_estilo = [r for r in exatas if r.estilo != estilo]

    textos = sorted({r.texto for r in mesmo_estilo})

    # --- desenho identico encontrado ------------------------------------
    if textos:
        resultado.candidatos = [
            Candidato(
                texto=t,
                pontuacao=1.0,
                tipo="exata",
                estilo=estilo,
                origem=next(r.origem for r in mesmo_estilo if r.texto == t),
            )
            for t in textos
        ]

        if len(textos) > 1:
            resultado.status = CONFERENCIA
            resultado.motivo = (
                "desenho identico a mais de um texto confirmado: "
                + ", ".join(repr(t) for t in textos)
            )
            return

        contradicao = [r for r in outro_estilo if r.texto != textos[0]]
        if contradicao:
            resultado.status = CONFERENCIA
            resultado.motivo = (
                "desenho identico tambem em outro estilo de fonte, "
                "com texto diferente"
            )
            return

        # Confere o nome do glifo, quando ele for informativo.
        nome_indica = _texto_do_nome_do_glifo(desenho.nome_glifo)
        if nome_indica is not None and (
            _normalizar_comparacao(nome_indica)
            != _normalizar_comparacao(textos[0])
        ):
            resultado.status = CONFERENCIA
            resultado.motivo = (
                f"o nome do glifo ({desenho.nome_glifo}) indica "
                f"{nome_indica!r}, mas o desenho confirmado e "
                f"{textos[0]!r}"
            )
            return

        resultado.status = CONFIAVEL
        resultado.texto = textos[0]
        resultado.motivo = "desenho identico a glifo confirmado"
        return

    # --- identico, mas so em outro estilo --------------------------------
    if outro_estilo:
        resultado.candidatos = [
            Candidato(
                texto=r.texto,
                pontuacao=1.0,
                tipo="exata",
                estilo=r.estilo,
                origem=r.origem,
            )
            for r in outro_estilo
        ]
        resultado.status = CONFERENCIA
        resultado.motivo = (
            "desenho identico so em outro estilo de fonte "
            f"({outro_estilo[0].estilo}); o estilo deste glifo e {estilo}"
        )
        return

    # --- semelhanca visual (nunca automatica) -----------------------------
    visuais = _candidatos_visuais(desenho, estilo, biblioteca)

    if visuais:
        resultado.candidatos = visuais
        resultado.status = CONFERENCIA
        resultado.motivo = (
            "nenhum desenho identico; ha glifos parecidos para conferir"
        )
        return

    resultado.status = NAO_IDENTIFICADO
    resultado.motivo = "nenhum glifo confirmado e parecido o bastante"


# --------------------------------------------------------------------------
# Contexto de leitura (ajuda a conferencia humana)
# --------------------------------------------------------------------------

def _texto_do_caractere(caractere, mapas_conhecidos, mapas_automaticos):
    fonte, texto = caractere["fontname"], caractere["text"]
    for mapa in (mapas_conhecidos, mapas_automaticos):
        if texto in mapa.get(fonte, {}):
            return mapa[fonte][texto]
    return "?" if _eh_desconhecivel(texto) else texto


def _montar_contexto(pagina, alvo, mapas_conhecidos, mapas_automaticos):
    """Trecho da linha ao redor do caractere, com [?] no glifo alvo."""

    linha = [
        c for c in pagina.chars
        if abs(c["top"] - alvo["top"]) <= TOLERANCIA_VERTICAL
    ]
    linha.sort(key=lambda c: c["x0"])

    pecas = []
    posicao_alvo = None
    anterior = None

    for c in linha:
        if anterior is not None and c["x0"] - anterior["x1"] > ESPACO_ENTRE_PALAVRAS:
            pecas.append(" ")
        if c["fontname"] == alvo["fontname"] and c["text"] == alvo["text"]:
            # Toda ocorrencia do mesmo glifo desconhecido vira [?].
            if c["x0"] == alvo["x0"] and c["top"] == alvo["top"]:
                posicao_alvo = len(pecas)
            pecas.append("[?]")
        else:
            pecas.append(
                _texto_do_caractere(c, mapas_conhecidos, mapas_automaticos)
            )
        anterior = c

    if posicao_alvo is None:
        return ""

    inicio = max(0, posicao_alvo - JANELA_CONTEXTO)
    fim = posicao_alvo + JANELA_CONTEXTO + 1
    return "".join(pecas[inicio:fim]).strip()


def _juntar_contextos(pdf, analise, achados, mapas_conhecidos):
    """Contexto de leitura para quem vai conferir os pendentes."""

    for resultado in analise.pendentes:
        registro = achados[(resultado.fonte, resultado.codigo)]
        for indice, caractere in registro["exemplos"]:
            contexto = _montar_contexto(
                pdf.pages[indice],
                caractere,
                mapas_conhecidos,
                analise.mapas_automaticos,
            )
            if contexto and contexto not in resultado.contextos:
                resultado.contextos.append(contexto)


# --------------------------------------------------------------------------
# Funcao principal
# --------------------------------------------------------------------------

def _examinar_glifo(resultado, fontes, conflitos, biblioteca):
    """Localiza, desenha e classifica um glifo; se não der, registra o motivo."""

    fonte = fontes.get(resultado.fonte)

    if resultado.fonte in conflitos:
        resultado.motivo = (
            "o mesmo nome de fonte aparece com programas "
            "diferentes no PDF"
        )
        return

    if fonte is None:
        resultado.motivo = (
            "fonte sem programa TrueType/CFF embutido que o "
            "programa saiba ler (ex.: Type1 ou Type3); "
            "nao ha desenho para comparar"
        )
        return

    nome_glifo, falha = localizar_glifo(fonte, resultado.codigo)
    if falha:
        resultado.motivo = falha
        return

    try:
        desenho = desenhar_glifo(fonte.ttf, nome_glifo)
    except Exception as erro:
        resultado.motivo = f"falha ao desenhar o glifo: {erro}"
        return

    resultado.nome_glifo = nome_glifo
    resultado.assinatura = desenho.assinatura
    resultado.bitmap = desenho.bitmap

    if desenho.vazio:
        resultado.motivo = "glifo sem desenho (espaco ou vazio)"
        return

    _classificar(resultado, desenho, biblioteca)


def _aprender_do_proprio_pdf(fontes, conflitos, biblioteca):
    """Junta à biblioteca, só na memória, os desenhos das letras legíveis deste PDF."""
    da_base = {(r.estilo, r.assinatura) for r in biblioteca.referencias}
    novas = {}
    for nome, fonte in fontes.items():
        if nome in conflitos:
            continue
        estilo = estilo_da_fonte(nome)
        for cid, texto in fonte.cid_para_texto.items():
            if not (1 <= len(texto) <= 3 and texto.isalpha()) or any(map(_eh_pua, texto)):
                continue
            glifo = fonte.nome_do_glifo(fonte.gid_do_cid(cid))
            if not glifo:
                continue
            try:
                desenho = desenhar_glifo(fonte.ttf, glifo)
            except Exception:
                continue
            if desenho.vazio or (estilo, desenho.assinatura) in da_base:
                continue
            novas[estilo, desenho.assinatura, texto] = referencia_de_desenho(
                texto, nome, desenho, origem="automatico")
    return Biblioteca(biblioteca.referencias + list(novas.values()))


def _caminho_das_observacoes():
    return os.path.join(os.path.dirname(biblioteca_modulo.CAMINHO_PADRAO), "aprendizado_pendente.json")


# Dois PDFs são o "mesmo conteúdo" quando metade ou mais dos números do menor está no outro.
SOBREPOSICAO_DE_MESMO_CONTEUDO = 0.5
MINIMO_DE_NUMEROS = 30   # com menos que isso não há como afirmar que o conteúdo é outro


DATA_OU_ANOS = re.compile(
    r"(?<!\d)(?:\d{1,2}([./-])\d{1,2}\1(?:19|20)\d{2}|(?:19|20)\d{2}[-/](?:19|20)\d{2})(?!\d)")
ROTULO_DE_PAGINA = re.compile(r"(?:p[aá]g(?:ina)?|folhas?|fls?)\.?(?:n[º°o]\.?)?:?$", re.IGNORECASE)


def _numeros_da_pagina(letras):
    """
    Números com 5 dígitos ou mais que identificam o conteúdo (matrículas, processos,
    protocolos, CNPJs, valores).

    Ficam de fora os incidentais: cabeçalho, datas, intervalos de anos e paginação
    rotulada. O rodapé não é cortado por posição, porque no DOE há matrículas e
    protocolos na parte de baixo da página.
    """
    trechos, atual, anterior = [], "", None
    for c in letras:
        texto = c["text"]
        if c["top"] < MARGEM_CABECALHO:
            continue
        junto = (anterior is not None and abs(c["top"] - anterior["top"]) < 2
                 and -1 < c["x0"] - anterior["x1"] < 1.5)
        numerico = texto.isdigit() or texto in "./-"
        if not junto or not numerico:
            trechos.append(atual)
            atual = ""
        if numerico:
            atual += texto
        anterior = c
    # o rótulo ("Página", "fl.") é procurado no texto que vem antes de cada número
    corrido = "".join(c["text"] for c in letras if c["top"] >= MARGEM_CABECALHO
                      and not c["text"].isspace())
    trechos.append(atual)
    numeros, inicio = set(), 0
    for trecho in trechos:
        if not trecho:
            continue
        posicao = corrido.find(trecho, inicio)
        if posicao >= 0:
            inicio = posicao + len(trecho)
            if ROTULO_DE_PAGINA.search(corrido[max(0, posicao - 14):posicao]):
                continue
        digitos = re.sub(r"\D", "", DATA_OU_ANOS.sub(" ", trecho))
        if len(digitos) >= 5:
            numeros.add(digitos)
    return numeros


NUMERO_DA_EDICAO = re.compile(r"N[º°](\d{1,3}(?:\.\d{3})+)")


def _edicao_da_pagina(letras):
    """Número da edição do Diário, lido no cabeçalho: {"edicao:36883"} ou vazio."""
    cabecalho = "".join(c["text"] for c in letras
                        if c["top"] < MARGEM_CABECALHO and not c["text"].isspace())
    achado = NUMERO_DA_EDICAO.search(cabecalho)
    return {"edicao:" + achado.group(1).replace(".", "")} if achado else set()


def _edicoes(conteudo):
    return {item for item in conteudo if item.startswith("edicao:")}


def _mesmo_conteudo(a, b):
    """Mesma edição do Diário, ou metade ou mais dos números em comum."""
    if _edicoes(a) & _edicoes(b):
        return True
    a, b = a - _edicoes(a), b - _edicoes(b)
    return len(a & b) >= SOBREPOSICAO_DE_MESMO_CONTEUDO * min(len(a), len(b))


def _chave_local(pasta):
    """
    Chave aleatória deste computador. Sem ela, os resumos da anotação não permitem
    descobrir as matrículas e os documentos por tentativa.
    """
    caminho = os.path.join(pasta, "chave_aprendizado.key")
    if not os.path.isfile(caminho):
        os.makedirs(pasta, exist_ok=True)
        with open(caminho, "xb") as arquivo:
            arquivo.write(secrets.token_bytes(32))
    with open(caminho, "rb") as arquivo:
        chave = arquivo.read()
    if len(chave) != 32:
        raise ValueError("chave de aprendizado danificada")
    return chave


def _resumo(chave, valor):
    return hmac.new(chave, valor.encode("ascii"), hashlib.sha256).hexdigest()


def _ler_observacoes(caminho, id_da_chave):
    """{(estilo, assinatura, texto): [números de cada conteúdo diferente que a confirmou]}."""
    if not os.path.isfile(caminho):
        return {}
    with open(caminho, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    # formato antigo ou outra chave: não há como comparar, então não serve de prova
    if isinstance(dados, list) or dados.get("versao") != 3 or dados.get("chave") != id_da_chave:
        return {}
    documentos = [set(d) for d in dados["documentos"]]
    return {(i["estilo"], i["assinatura"], i["texto"]): [documentos[n] for n in i["documentos"]]
            for i in dados["letras"]}


def _gravar_observacoes(caminho, observacoes, id_da_chave):
    documentos, letras = [], []
    for (estilo, assinatura, texto), conteudos in sorted(observacoes.items()):
        indices = []
        for conteudo in conteudos:
            lista = sorted(conteudo)
            if lista not in documentos:
                documentos.append(lista)
            indices.append(documentos.index(lista))
        letras.append({"estilo": estilo, "assinatura": assinatura, "texto": texto, "documentos": indices})
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho + ".tmp", "w", encoding="utf-8") as arquivo:
        json.dump({"versao": 3, "chave": id_da_chave, "documentos": documentos, "letras": letras},
                  arquivo, ensure_ascii=False)
    os.replace(caminho + ".tmp", caminho)


def _guardar_aprendizado(analise, base, ampliada, conteudo):
    """
    Grava na biblioteca só o que dois PDFs de conteúdo diferente confirmaram.

    Nome, metadados e bytes do arquivo não contam: vale o conteúdo (ver
    _numeros_da_pagina). Um recorte ou uma regravação do mesmo DOE não é outra
    evidência. Enquanto há uma só, a letra fica anotada em
    mapas/aprendizado_pendente.json e vale apenas na execução atual.
    """
    da_base = {(r.estilo, r.assinatura) for r in base.referencias}
    novos = [r for r in analise.confiaveis if (r.estilo, r.assinatura) not in da_base]
    if not novos:
        return
    letras = ", ".join(sorted({r.texto for r in novos}))
    caminho = _caminho_das_observacoes()
    try:
        chave_local = _chave_local(os.path.dirname(caminho))
        id_da_chave = _resumo(chave_local, "identificacao-da-chave")
        edicoes = _edicoes(conteudo)   # número público: fica legível na anotação
        conteudo = {_resumo(chave_local, numero) for numero in conteudo - edicoes} | edicoes
        observacoes = _ler_observacoes(caminho, id_da_chave)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as erro:
        analise.avisos_aprendizado.append(
            f"Não foi possível ler o aprendizado pendente ({type(erro).__name__}). As letras {letras} "
            "foram usadas nesta execução, mas NÃO foram salvas na biblioteca.")
        return

    promovidas = {}
    for r in novos:
        chave = (r.estilo, r.assinatura, r.texto)
        conteudos = observacoes.setdefault(chave, [])
        if (edicoes and len(conteudo - edicoes) >= MINIMO_DE_NUMEROS
                and not any(_mesmo_conteudo(conteudo, outro) for outro in conteudos)):
            conteudos.append(conteudo)
        textos = {t for e, a, t in observacoes if (e, a) == chave[:2]}
        if len(conteudos) >= 2 and len(textos) == 1:
            referencia = next(x for x in ampliada.buscar_exata(r.assinatura)
                              if x.estilo == r.estilo and x.texto == r.texto)
            if base.adicionar(referencia) == "adicionada":
                promovidas[chave] = r.texto

    if promovidas:
        try:
            base.salvar()
        except OSError as erro:
            analise.avisos_aprendizado.append(
                f"A biblioteca não pôde ser atualizada ({type(erro).__name__}). As letras "
                f"{', '.join(sorted(set(promovidas.values())))} foram usadas nesta execução, mas NÃO "
                "foram salvas em mapas/biblioteca_glifos.json.")
        else:
            analise.aprendidas = sorted(set(promovidas.values()))
            for chave in promovidas:
                del observacoes[chave]
    try:
        _gravar_observacoes(caminho, observacoes, id_da_chave)
    except OSError as erro:
        analise.avisos_aprendizado.append(
            f"Não foi possível anotar o aprendizado ({type(erro).__name__}). As letras {letras} "
            "foram usadas nesta execução, mas a anotação NÃO foi salva na pasta mapas/.")


def analisar_pdf(
    caminho_pdf,
    mapas_conhecidos=None,
    biblioteca=None,
    fontes_ignoradas=FONTES_DE_SIMBOLOS,
    guardadas=None,
):
    """
    Analisa os caracteres PUA e (cid:N) sem mapeamento de um PDF.

    mapas_conhecidos: dict fonte -> {codigo: texto} ja em uso.
    biblioteca: glifos confirmados; se omitida, carrega a biblioteca padrao.

    Retorna Analise. Em Analise.mapas_automaticos ficam SOMENTE os
    mapeamentos classificados como CONFIAVEL.
    """

    mapas_conhecidos = mapas_conhecidos or {}
    persistir = biblioteca is None   # só a biblioteca padrão é atualizada em disco
    biblioteca = biblioteca if biblioteca is not None else Biblioteca.carregar()

    analise = Analise()

    with pdfplumber.open(caminho_pdf) as pdf:
        numeros = set()
        achados = _detectar_desconhecidos(
            pdf, mapas_conhecidos, fontes_ignoradas, guardadas, numeros
        )

        if not achados:
            return analise

        fontes, conflitos = carregar_fontes_embutidas(pdf)
        base = biblioteca
        biblioteca = _aprender_do_proprio_pdf(fontes, conflitos, base)

        for (nome_fonte, codigo), registro in sorted(achados.items()):
            resultado = ResultadoGlifo(
                fonte=nome_fonte,
                codigo=codigo,
                ocorrencias=registro["ocorrencias"],
                paginas=sorted(registro["paginas"]),
                status=NAO_IDENTIFICADO,
                estilo=estilo_da_fonte(nome_fonte),
            )
            analise.resultados.append(resultado)
            _examinar_glifo(resultado, fontes, conflitos, biblioteca)

        for resultado in analise.confiaveis:
            analise.mapas_automaticos.setdefault(resultado.fonte, {})[
                resultado.codigo
            ] = resultado.texto

        if persistir:
            _guardar_aprendizado(analise, base, biblioteca, numeros)

        _juntar_contextos(pdf, analise, achados, mapas_conhecidos)

    return analise


def analisar_pdf_seguro(caminho_pdf, mapas_conhecidos=None, **opcoes):
    """
    Igual a analisar_pdf, mas nunca interrompe a extracao.

    Se algo falhar, retorna uma Analise sem mapeamentos automaticos e com
    a mensagem de erro; o texto original e preservado.
    """

    try:
        return analisar_pdf(caminho_pdf, mapas_conhecidos, **opcoes)
    except Exception as erro:
        return Analise(erro=f"{type(erro).__name__}: {erro}")
