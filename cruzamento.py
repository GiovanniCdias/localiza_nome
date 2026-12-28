"""Lê as planilhas e procura cada nome no DOE (com Pandas)."""
import csv
import io
import re
from pathlib import Path

import pandas as pd

from leitura import normalizar_texto

EXTENSOES = {".xlsx", ".xlsm", ".csv"}
COLUNAS = ["Nome", "Matrícula", "BASE DE ORIGEM", "Página", "Tema", "Status de correspondência"]

DATA = r"(?<!\d)\d{1,2}[./]\d{1,2}[./](?:19|20)\d{2}(?!\d)"
NUMERO = r"\d[\d./\-]{4,}\d(?:\s?/ \d{1,3}(?!\d))?"   # aceita também "5903144/ 2"
SEPARADOR = r"[\s,;:|()\-–—]*"
ROTULO = r"(?:MATRICULA|MAT\b|ID\.? ?FUNC)[A-Z./]*\s*(?:N[O°.]*)?\s*:?\s*"
# cargo entre o nome e o rótulo, sem vírgula nem "E FULANO", que indicariam outra pessoa
CARGO = (r"(?:(?:OCUPANTE|CARGO|FUNCAO|PROFESSOR|ESPECIALISTA|ASSISTENTE|ANALISTA|AUXILIAR|SERVENTE|TECNICO|"
         r"ASSESSOR|COORDENADOR|DIRETOR|VIGIA|AGENTE|MERENDEIRA|MOTORISTA|SECRETARIO|GERENTE|LOTAD)"
         r"(?:(?! E [A-Z]{3}|SERVIDOR|SUBSTITUI|\d{5})[^,;|]){0,70}?)?")
DEPOIS = re.compile(
    SEPARADOR + r"(?:" + DATA + SEPARADOR + r")?"   # pula uma data entre o nome e a matrícula
    r"(?:" + ROTULO + r")?(?!" + DATA + r")(" + NUMERO + r")")
COM_CARGO = re.compile(SEPARADOR + CARGO + SEPARADOR + ROTULO + r"(" + NUMERO + r")")
ANTES = re.compile("(" + NUMERO + r")[\s|\-–—]*(?:NOME\s*:\s*)?$")
JANELA = 200
# sobrenome logo após o nome: o nome da lista pode ser só parte de um nome maior
CONTINUA = re.compile(
    r" (?:(?:DA|DE|DO|DOS|DAS|E) )?(?:SILVA|SANTOS|SOUZA|SOUSA|OLIVEIRA|LIMA|PEREIRA|COSTA|FERREIRA|"
    r"RODRIGUES|ALMEIDA|NASCIMENTO|ALVES|CARVALHO|GOMES|MARTINS|ARAUJO|RIBEIRO|BARBOSA|LOPES|SOARES|"
    r"VIEIRA|MOREIRA|MENDES|BATISTA|NUNES|MARQUES|CARDOSO|TEIXEIRA|DIAS|MONTEIRO|FREITAS|MORAES|MORAIS|"
    r"CUNHA|RAMOS|REIS|PINHEIRO|CRUZ|CORREA|MIRANDA|JUNIOR|FILHO|NETO)(?![A-Z])")


# ---------------------------------------------------------------- planilhas

def _linhas_csv(texto, separador):
    """
    Devolve (registros, linhas com aspas suspeitas). Uma quebra de linha só é unida
    quando está entre aspas bem formadas; na dúvida, cada linha fica separada, para
    um registro nunca engolir outro.
    """
    fisicas = list(io.StringIO(texto, newline=""))   # quebra só em \r e \n
    leitor = csv.reader(fisicas, delimiter=separador)
    registros, suspeitas, inicio = [], [], 0
    for registro in leitor:
        trecho = fisicas[inicio:leitor.line_num]
        if len(trecho) > 1 and not _aspas_confiaveis(trecho, registro, separador):
            suspeitas.append(inicio + 1)
            registro_por_linha = csv.reader(trecho, delimiter=separador, quoting=csv.QUOTE_NONE)
            registros += [[campo.strip('"') for campo in r] for r in registro_por_linha]
        else:
            # "ANA PAULA\nLIMA" vira "ANA PAULA LIMA"
            registros.append([" ".join(c.split()) if "\n" in c or "\r" in c else c for c in registro])
        inicio = leitor.line_num
    return registros, suspeitas


def _aspas_confiaveis(trecho, registro, separador):
    """Um registro de várias linhas tem aspas bem fechadas e não contém outros registros?"""
    try:
        list(csv.reader(trecho, delimiter=separador, strict=True))
    except csv.Error:
        return False
    # separador junto de uma matrícula dentro de um só campo indica linhas engolidas
    return not any(("\n" in c or "\r" in c) and separador in c and re.search(NUMERO, c) for c in registro)


def _abas(caminho):
    """Devolve (nome da aba, tabela sem cabeçalho, aviso ou None), com tudo como texto."""
    if caminho.suffix.lower() == ".csv":
        dados = caminho.read_bytes()
        try:
            texto = dados.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = dados.decode("cp1252")
        separador = ";" if any(";" in l for l in texto.splitlines()[:20]) else ","
        registros, suspeitas = _linhas_csv(texto, separador)
        aviso = None
        if suspeitas:
            aviso = (f"{caminho.name}: aspas não fechadas ou mal colocadas a partir da linha "
                     f"{', '.join(map(str, suspeitas))}; o trecho foi lido linha por linha, confira o arquivo")
        yield "csv", pd.DataFrame(registros).fillna(""), aviso
    else:
        abas = pd.read_excel(caminho, sheet_name=None, header=None, dtype=str,
                             keep_default_na=False, engine="openpyxl")
        for nome, tabela in abas.items():
            yield nome, tabela.fillna(""), None


def _cabecalho(tabela):
    """Procura, nas 20 primeiras linhas, as colunas NOME e MATRICULA."""
    for linha in range(min(20, len(tabela))):
        titulos = [normalizar_texto(v) for v in tabela.iloc[linha]]
        nomes = [i for i, v in enumerate(titulos) if v.startswith("NOME")]
        matriculas = [i for i, v in enumerate(titulos) if "MATRIC" in v]
        if nomes and matriculas:
            exata = [i for i in nomes if titulos[i] == "NOME"]
            return linha, (exata or nomes)[0], matriculas[0]
    return None


def ler_base(pasta):
    """Devolve (tabela com as colunas nome e matricula, avisos)."""
    partes, avisos = [], []
    for caminho in sorted(Path(pasta).iterdir()):
        if caminho.name.startswith(("~$", ".")):
            continue
        if caminho.suffix.lower() not in EXTENSOES:
            avisos.append(f"{caminho.name}: formato não lido (use .xlsx, .xlsm ou .csv)")
            continue
        try:
            abas = list(_abas(caminho))
        except Exception as erro:   # uma planilha com defeito não derruba as outras
            avisos.append(f"{caminho.name}: não foi possível abrir ({type(erro).__name__}); confira o arquivo")
            continue
        for aba, tabela, aviso in abas:
            if aviso:
                avisos.append(aviso)
            achado = _cabecalho(tabela)
            if achado is None:
                avisos.append(f"{caminho.name} / aba {aba}: sem as colunas NOME e MATRICULA, ignorada")
                continue
            linha, col_nome, col_matricula = achado
            dados = tabela.iloc[linha + 1:, [col_nome, col_matricula]].astype(str)
            dados.columns = ["nome", "matricula"]
            dados = dados.apply(lambda c: c.str.strip())
            dados = dados[dados["nome"] != ""]
            if dados.empty:
                avisos.append(f"{caminho.name} / aba {aba}: nenhuma linha preenchida")
            partes.append(dados.assign(arquivo=caminho.name))
    if not partes:
        return pd.DataFrame(columns=["nome", "matricula", "arquivo"]), avisos
    return pd.concat(partes, ignore_index=True), avisos


# ---------------------------------------------------------------- correspondência

def separar(matricula):
    """'5484030-2' -> ('5484030', '2'). Sem separador, o vínculo fica vazio."""
    partes = re.split(r"[-/]", str(matricula).replace(".", "").replace(" ", ""))
    base = re.sub(r"\D", "", partes[0])
    return base, re.sub(r"\D", "", partes[1]) if len(partes) > 1 else ""


def confere(lista, doe):
    base, vinculo = separar(lista)
    dbase, dvinculo = separar(doe)
    if not base or not dbase:
        return False
    if vinculo and dvinculo:
        return base == dbase and int(vinculo) == int(dvinculo)
    return base + vinculo == dbase + dvinculo


def _na_linha_da_tabela(matricula, plano, inicio, fim, tabelas):
    """Há uma célula só com o nome e outra só com a matrícula, na mesma linha?"""
    for a, b in tabelas:
        if a <= inicio and fim <= b:
            celulas = [c.strip() for c in plano[a:b].split("|")]
            return plano[inicio:fim] in celulas and any(
                re.fullmatch(NUMERO, c) and confere(matricula, c) for c in celulas)
    return False


def analisar(matricula, plano, inicio, fim, tabelas=()):
    """Devolve (status, motivo). Só confirma quando a matrícula está ligada ao nome."""
    vizinha = (DEPOIS.match(plano, fim, fim + 75)
               or ANTES.search(plano[max(0, inicio - 30):inicio]))
    com_cargo = COM_CARGO.match(plano, fim, fim + 140)
    achadas = [m.group(1) for m in (vizinha, com_cargo) if m and not re.fullmatch(DATA, m.group(1))]
    if (any(confere(matricula, a) for a in achadas)
            or _na_linha_da_tabela(matricula, plano, inicio, fim, tabelas)):
        return "Confirmado", ""
    if not achadas:
        perto = re.findall(NUMERO, plano[max(0, inicio - JANELA):fim + JANELA])
        if any(confere(matricula, outra) for outra in perto):
            return "Revisar", "Nome confere, matrícula próxima sem ligação clara com o nome"
        return "Revisar", "Nome confere, sem matrícula no trecho"
    base = separar(matricula)[0]
    if not base:
        return "Revisar", "Nome confere, lista sem matrícula"
    if any(separar(a)[0] == base for a in achadas):
        return "Revisar", "Nome e matrícula conferem, vínculo diferente ou ausente"
    return "Revisar", "Nome confere, matrícula diferente (possível homônimo)"


def _chave(palavra):
    """Iguala grafias comuns: Souza/Sousa, Luiz/Luis, Thais/Tais, Raphael/Rafael, Mattos/Matos."""
    palavra = palavra.replace("PH", "F").replace("TH", "T").replace("Y", "I").replace("Z", "S")
    return re.sub(r"(.)\1+", r"\1", palavra)


def _padrao_parecido(nome):
    trocas = {"F": "(?:F|PH)+", "T": "(?:TH?)+", "I": "[IY]+", "S": "[SZ]+", " ": " "}
    miolo = "".join(trocas.get(c, re.escape(c) + "+") for c in " ".join(map(_chave, nome.split())))
    return r"(?<![A-Z])" + miolo + r"(?![A-Z])"


def _procurar(nome, plano, indice):
    """Devolve (posições com a grafia exata, posições com grafia parecida)."""
    partes = re.findall(r"[A-Z']+", nome)
    if len(nome.split()) < 2 or not all(_chave(p) in indice for p in partes):
        return [], []
    padrao = re.compile(_padrao_parecido(nome))
    achados = [m for m in (padrao.match(plano, p) for p in indice[_chave(partes[0])]) if m]
    return ([m.span() for m in achados if m.group() == nome],
            [m.span() for m in achados if m.group() != nome])


def pessoas_unicas(base):
    """
    Uma linha por pessoa (nome normalizado + matrícula), com as três planilhas juntas.
    "1234567-1" e "1234567/1" são a mesma matrícula; fica a primeira grafia lida.
    """
    base = base.assign(
        chave=base["nome"].map(normalizar_texto),
        # só o separador é igualado: dígitos, pontos e vínculo continuam como estão
        chave_matricula=[re.sub(r"\s*[-/]\s*", "-", str(m).strip()) for m in base["matricula"]])
    if "arquivo" not in base:
        base["arquivo"] = ""
    # todas as bases em que a pessoa está, sem criar linha a mais
    base["arquivo"] = base.groupby(["chave", "chave_matricula"], sort=False)["arquivo"].transform(
        lambda nomes: "; ".join(sorted(set(nomes) - {""})))
    return (base.drop_duplicates(["chave", "chave_matricula"])
            .drop(columns="chave_matricula")
            .reset_index(drop=True))


def _ocorrencias(nomes, plano):
    """Onde cada nome aparece no texto: linhas (chave, inicio, fim, parecido, lacuna)."""
    indice = {}   # palavra (grafia igualada) -> posições no texto
    for m in re.finditer(r"[A-Z']+", plano):
        indice.setdefault(_chave(m.group()), []).append(m.start())
    linhas = []
    for nome in nomes:
        for parecido, trechos in enumerate(_procurar(nome, plano, indice)):
            linhas += [(nome, i, f, bool(parecido), False) for i, f in trechos]
    return linhas


LACUNA = r"[\ue000\ue002-\uf8ff]"   # letra que não foi decifrada (\ue001 é marcador)


def _molde_da_palavra(quebrada):
    """Palavras que podem estar por trás de uma palavra com letras não decifradas."""
    return re.compile("".join("[A-Z]{1,2}" if re.match(LACUNA, c) else re.escape(c) for c in quebrada))


def _padrao_com_lacunas(nome):
    """O nome inteiro, aceitando uma lacuna no lugar de qualquer letra."""
    letras = "".join(" " if c == " " else f"(?:{re.escape(c)}|{LACUNA})" for c in nome)
    # "FF" pode ter virado uma só lacuna (ligadura)
    letras = letras.replace(f"(?:F|{LACUNA})(?:F|{LACUNA})", f"(?:FF|F{LACUNA}|{LACUNA}F?)")
    return re.compile(r"(?<![A-Z])" + letras + r"(?![A-Z])")


def _com_lacunas(nomes, plano):
    """Nomes em que alguma letra não foi decifrada; linhas no formato de _ocorrencias."""
    quebradas = [(m.start(), m.group()) for m in re.finditer(
        r"(?:[A-Z']|" + LACUNA + r")*" + LACUNA + r"(?:[A-Z']|" + LACUNA + r")*", plano)]
    por_palavra = {}
    for nome in nomes:
        if len(nome.split()) > 1:
            for palavra in nome.split():
                por_palavra.setdefault(palavra, []).append(nome)
    achados = set()
    for posicao, quebrada in quebradas:
        if not re.search("[A-Z]", quebrada):
            continue
        for palavra in filter(_molde_da_palavra(quebrada).fullmatch, por_palavra):
            for nome in por_palavra[palavra]:
                trecho = _padrao_com_lacunas(nome)
                for m in trecho.finditer(plano, max(0, posicao - 80), posicao + 80):
                    if re.search(LACUNA, m.group()):
                        achados.add((nome, m.start(), m.end()))
    return [(*achado, False, True) for achado in sorted(achados)]   # (..., parecido, lacuna)


def _avaliar(linha, plano, tabelas):
    """Status e motivo de uma ocorrência (linha da tabela de citações)."""
    status, motivo = analisar(linha.matricula, plano, linha.inicio, linha.fim, tabelas)
    if linha.lacuna:   # com letra desconhecida, também nunca confirma sozinho
        trecho = re.sub(LACUNA, "?", plano[linha.inicio:linha.fim])
        matricula = "matrícula confere" if status == "Confirmado" else "matrícula não confirmada"
        return f"Revisar: Letra não decifrada no DOE ({trecho}); {matricula}"
    if linha.parecido:   # grafia diferente nunca é confirmada sozinha
        motivo = "matrícula confere" if status == "Confirmado" else (
            motivo.removeprefix("Nome confere, ").removeprefix("Nome e "))
        return f"Revisar: Grafia parecida no DOE ({plano[linha.inicio:linha.fim]}); {motivo}"
    resto = CONTINUA.match(plano, linha.fim)
    if status != "Confirmado" and resto:
        motivo += f"; pode ser parte de um nome maior ({plano[linha.inicio:resto.end()]})"
    return f"{status}: {motivo}" if motivo else status


def _so_matricula(pessoas, plano):
    """Pessoas cuja matrícula aparece no DOE, mas o nome não."""
    numeros = pd.DataFrame(
        [(separar(m.group())[0], m.start()) for m in re.finditer(NUMERO, plano)],
        columns=["numero", "inicio"]).drop_duplicates("numero")
    numeros = numeros[numeros["numero"].str.len() >= 6]
    return (pessoas.assign(numero=pessoas["matricula"].map(lambda v: separar(v)[0]))
            .merge(numeros, on="numero"))


def _marcar(citacoes, coluna, marcas):
    """Acrescenta a marca (página ou tema) em vigor na posição de cada citação."""
    tabela = pd.DataFrame(marcas, columns=["inicio", coluna]).astype({"inicio": "int64"})
    return pd.merge_asof(citacoes, tabela, on="inicio")


def cruzar(base, doc):
    """Devolve a tabela de citações: uma linha por pessoa, página, tema e status."""
    plano = doc.plano
    pessoas = pessoas_unicas(base).rename_axis("ordem").reset_index()

    nomes = pessoas["chave"].unique()
    ocorrencias = pd.DataFrame(
        _ocorrencias(nomes, plano) + _com_lacunas(nomes, plano),
        columns=["chave", "inicio", "fim", "parecido", "lacuna"],
    ).astype({"inicio": "int64", "fim": "int64", "parecido": bool, "lacuna": bool})   # vale se vazia
    pelo_nome = pessoas.merge(ocorrencias, on="chave")
    pelo_nome["status"] = pd.Series(
        [_avaliar(linha, plano, doc.tabelas) for linha in pelo_nome.itertuples()],
        index=pelo_nome.index, dtype=object)

    ausentes = pessoas[~pessoas["ordem"].isin(pelo_nome["ordem"])]
    pela_matricula = _so_matricula(ausentes, plano).assign(
        status="Revisar: Matrícula aparece no DOE, mas o nome não confere", parecido=False)

    citacoes = pd.concat([pelo_nome, pela_matricula], ignore_index=True)
    citacoes = citacoes.astype({"inicio": "int64"}).sort_values("inicio", kind="stable")
    citacoes = _marcar(citacoes, "marca_pagina", doc.paginas)
    citacoes = _marcar(citacoes, "Tema", doc.temas)
    citacoes["Página"] = citacoes["marca_pagina"].map(lambda m: m[1] or m[0])   # impressa ou a do PDF
    citacoes["Tema"] = citacoes["Tema"].fillna("").where(
        ~citacoes["status"].str.contains("Matrícula aparece", regex=False), "")

    citacoes = citacoes.sort_values(["ordem", "parecido", "inicio"], kind="stable").rename(
        columns={"nome": "Nome", "matricula": "Matrícula", "arquivo": "BASE DE ORIGEM", "status": "Status de correspondência"})
    return (citacoes[["chave"] + COLUNAS]
            .drop_duplicates()
            .sort_values(["chave", "Matrícula", "Página"], kind="stable"))
