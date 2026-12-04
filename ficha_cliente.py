"""Ficha do cliente no EasyJur a partir do contrato assinado no ZapSign (pedido do Dr. Lucas, 28/11/2026).

O contrato assinado é a fonte mais segura de quem é o cliente. Os kits feitos por modelo no ZapSign devolvem pela API
os campos preenchidos (nome completo, CPF, RG, endereço, telefone...), e o signatário traz o telefone usado na
assinatura, o mesmo do WhatsApp. Com isso:
- a pessoa do EasyJur é achada pelo telefone (com o primeiro nome batendo) ou pelo nome completo, uma só;
- só os campos VAZIOS da ficha são preenchidos; o que a equipe cadastrou nunca é trocado. O nome curto ("Ana")
  vira o nome completo do contrato quando todas as palavras dele estão no nome do contrato;
- a pessoa ganha o tipo "cliente" (assinou contrato com o escritório).
Assim a confirmação de cliente do pasta_cliente passa a achar a pessoa pelo telefone. Sem IA. O log não leva nome,
CPF nem telefone, e o estado guarda só o código dos documentos já vistos.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

INTERVALO = timedelta(minutes=30)
JANELA = timedelta(days=90)           # contratos assinados nos últimos 90 dias
TENTAR_POR = timedelta(days=7)        # contrato sem cadastro no EasyJur: tenta de novo por 7 dias
PAGINAS = 2                           # o ZapSign lista do mais antigo ao mais novo: as 2 últimas páginas bastam
CONTRATO = re.compile(r"contrato|honor|kit|procura", re.I)
_estado = {"ultima": None}
_mem = {}

# campo do modelo do ZapSign -> campo da ficha do EasyJur
LIMITES = {"estado_civil": 20, "rg": 30, "rg_orgao": 30, "nacionalidade": 200, "profissao": 200, "estado": 2}
CAMPOS = {"RG": "rg", "ORGAO_EMISSOR": "rg_orgao", "NACIONALIDADE": "nacionalidade", "ESTADO_CIVIL": "estado_civil",
          "PROFISSAO": "profissao", "UF": "estado", "CEP": "cep", "EMAIL_CLIENTE": "email"}


def _so_digitos(s):
    return re.sub(r"\D", "", s or "")


def _tel(numero, pais="55"):
    n = _so_digitos(numero)
    if not n:
        return ""
    if len(n) in (10, 11):
        n = (_so_digitos(pais) or "55") + n
    return n


def _cpf(s):
    n = _so_digitos(s)
    return f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}" if len(n) == 11 else ""


def _respostas(doc):
    return {(a.get("variable") or "").strip().upper(): str(a.get("value") or "").strip()
            for a in doc.get("answers") or [] if str(a.get("value") or "").strip()}


def signatario_cliente(doc, d):
    """O signatário que é o cliente (o modelo tem um só; contrato avulso pode ter o advogado também)."""
    equipe = set(d.EQUIPE) | {a["tel"] for a in d.ADVOGADOS}
    for s in doc.get("signers") or []:
        tel = _tel(s.get("phone_number"), s.get("phone_country"))
        if s.get("status") == "signed" and tel not in equipe and "esteves" not in (s.get("email") or "").lower():
            return s
    return None


def dados_do_contrato(doc, d):
    """O que o contrato diz do cliente: {'nome', 'tels', 'campos'} (campos já no formato da ficha do EasyJur)."""
    s = signatario_cliente(doc, d)
    if not s:
        return None
    r = _respostas(doc)
    nome = " ".join((r.get("NOME_COMPLETO") or s.get("name") or "").split())
    tels = list(dict.fromkeys(t for t in (_tel(s.get("phone_number"), s.get("phone_country")),
                                          _tel(r.get("TELEFONE_CLIENTE"))) if t))
    campos = {destino: r[origem] for origem, destino in CAMPOS.items() if r.get(origem)}
    cpf = _cpf(r.get("CPF") or s.get("cpf"))
    if cpf:
        campos["cpf"] = cpf
    cep = _so_digitos(campos.get("cep"))
    campos.pop("cep", None)
    if len(cep) == 8:
        campos["cep"] = f"{cep[:5]}-{cep[5:]}"
    for campo, maximo in LIMITES.items():
        if campos.get(campo) and len(campos[campo]) > maximo:
            campos.pop(campo)        # texto livre maior que o campo do EasyJur: melhor vazio que cortado
    endereco = r.get("ENDERECO_COMPLETO", "")
    cidade = r.get("CIDADE", "")
    if endereco and cidade and d.sem_acento(cidade).lower() not in d.sem_acento(endereco).lower():
        endereco = f"{endereco}, {cidade}"
    if endereco:
        campos["endereco"] = endereco[:200]
    if not campos.get("email") and s.get("email") and "@" in s["email"]:
        campos["email"] = s["email"]
    if campos.get("email") and not _email_do_cliente(campos["email"], nome, d):
        campos.pop("email")   # e-mail da equipe ou de parente no contrato (visto em 28/11: o mesmo em 4 contratos)
    return {"nome": nome, "tels": tels, "campos": campos}


def _email_do_cliente(email, nome, d):
    """Só vale e-mail que tem o nome ou um sobrenome do cliente antes do @."""
    usuario = re.sub(r"[^a-z]", "", d.sem_acento(email.split("@")[0]).lower())
    partes = [w for w in re.sub(r"[^a-z ]", " ", d.sem_acento(nome).lower()).split()
              if len(w) >= 3 and w not in ("das", "dos", "de", "da", "do")]
    return any(w in usuario for w in partes)


def _maiusculas(nome):
    """MARIA DAS DORES LIMA -> Maria das Dores Lima."""
    return " ".join(w.lower() if w.lower() in ("de", "da", "do", "das", "dos", "e") else w.capitalize()
                    for w in nome.split())


def _formato_tel(tel):
    n = tel[2:] if tel.startswith("55") and len(tel) > 11 else tel
    return f"({n[:2]}) {n[2:-4]}-{n[-4:]}" if len(n) >= 10 else tel


def achar_pessoa(dados, d):
    """Pessoa do EasyJur do contrato: pelo telefone (com o primeiro nome igual) ou pelo nome completo (uma só)."""
    import pasta_cliente as pc
    ej = pc._easyjur(d)
    limpo = pc.nome_limpo(dados["nome"], d)
    primeiro = (limpo.split() or [""])[0]
    for tel in dados["tels"]:
        achadas = [p for p in (ej.chamar("list_pessoas", telefone=tel, page_size=5) or {}).get("data") or []
                   if (pc.nome_limpo(p.get("nome"), d).split() or [""])[0] == primeiro]
        if len(achadas) == 1:
            return achadas[0], "telefone"
    if len(limpo.split()) >= 2:
        # a busca do EasyJur liga para acento ("José" x "JOSE"): tenta o nome inteiro e depois cada sobrenome longo
        buscas = [dados["nome"]] + sorted({w for w in limpo.split()[1:] if len(w) >= 5}, key=len, reverse=True)[:3]
        for busca in buscas:
            achadas = {str(p["id"]): p for p in (ej.chamar("list_pessoas", nome=busca, page_size=50) or {}).get("data") or []
                       if pc.nome_limpo(p.get("nome"), d) == limpo}
            if len(achadas) == 1:
                return next(iter(achadas.values())), "nome"
            if achadas:
                break
    return None, ""


def mudancas(pessoa, dados, d):
    """Só o que está vazio na ficha (e o nome curto que o contrato completa)."""
    import pasta_cliente as pc
    m = {}
    atual = pc.nome_limpo(pessoa.get("nome"), d).split()
    novo = pc.nome_limpo(dados["nome"], d).split()
    if dados["nome"] and len(novo) > len(atual) and set(atual) <= set(novo) and len(novo) >= 2:
        m["nome"] = _maiusculas(dados["nome"]) if dados["nome"].isupper() else dados["nome"]
    for campo, valor in dados["campos"].items():
        if not str(pessoa.get(campo) or "").strip():
            m[campo] = valor
    if dados["tels"] and not any(pessoa.get(c) for c in ("celular", "celular2", "telefone", "telefone2")):
        m["celular"] = _formato_tel(dados["tels"][0])
    tipos = list(pessoa.get("tipos") or [])
    if "cliente" not in tipos:
        m["tipos"] = tipos + ["cliente"]
    return m


def gravar(pessoa_id, m, d):
    """update_pessoa (parcial). Campo que o EasyJur recusa (formato, tamanho) sai e o resto é gravado."""
    import pasta_cliente as pc
    ej = pc._easyjur(d)
    m = dict(m)
    for _ in range(5):
        if not m:
            return m
        try:
            ej.chamar("update_pessoa", pessoa_id=int(pessoa_id), **m)
            return m
        except Exception as erro:
            recusados = [c for c in re.findall(r"'field': '(\w+)'", str(erro)) if c in m]
            if not recusados:
                raise
            for c in recusados:
                m.pop(c)
    raise RuntimeError("EasyJur recusou campos demais")


# ---------------------------------------------------------------- estado (só códigos dos documentos)
def _arquivo():
    pasta = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps" else "")
    return os.path.join(pasta, "ficha_cliente.json") if pasta else ""


def ler_estado():
    import banco
    if banco.disponivel():
        try:
            e = banco.ler_estado("ficha_cliente")
            if isinstance(e, dict):
                return dict({"feitos": [], "espera": {}, "ligados": [], "ligar_espera": {}}, **e)
        except RuntimeError:
            pass
    arq = _arquivo()
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return dict({"feitos": [], "espera": {}, "ligados": [], "ligar_espera": {}}, **json.load(f))
        except (OSError, ValueError):
            pass
    return dict({"feitos": [], "espera": {}, "ligados": [], "ligar_espera": {}}, **json.loads(json.dumps(_mem)))


def gravar_estado(e):
    import banco
    _mem.clear()
    _mem.update(json.loads(json.dumps(e)))
    if banco.disponivel():
        try:
            banco.gravar_estado("ficha_cliente", e)
        except RuntimeError:
            pass
    arq = _arquivo()
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f)
        os.replace(arq + ".tmp", arq)


def _recentes(zs, agora):
    primeira = zs._chamar("GET", "/docs/?page=1") or {}
    por_pagina = max(1, len(primeira.get("results") or []))
    total = -(-(primeira.get("count") or 0) // por_pagina)
    docs = []
    for pag in range(max(1, total - PAGINAS + 1), total + 1):
        docs += (primeira if pag == 1 else zs._chamar("GET", f"/docs/?page={pag}") or {}).get("results") or []
    limite = (agora - JANELA).isoformat()
    return [x for x in docs if x.get("status") == "signed" and (x.get("created_at") or "") >= limite[:19]
            and CONTRATO.search(x.get("name") or "")]


LIGAR_POR_RODADA = 10


def _criado(x):
    try:
        c = datetime.fromisoformat((x.get("created_at") or "")[:19])
        return c if c.tzinfo else c.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _ligar(docs, e, agora, d, zs):
    """Contrato assinado: liga o telefone de quem assinou à pasta do cliente (pasta_cliente.ligar_pelo_contrato).
    Sem pasta ainda (a rotina Pós-reunião cria logo após a assinatura): tenta a cada 2 h por 7 dias."""
    import pasta_cliente as pc
    feitos = 0
    for x in docs:
        tok = x["token"]
        espera = e["ligar_espera"].get(tok)
        if tok in e["ligados"] or (espera and agora.isoformat() < espera) or feitos >= LIGAR_POR_RODADA:
            continue
        feitos += 1
        try:
            dados = dados_do_contrato(zs._chamar("GET", f"/docs/{tok}/") or {}, d)
            r = pc.ligar_pelo_contrato(dados["nome"], dados["tels"], agora, d) if dados and dados["nome"] else "sem_dados"
        except Exception as erro:
            d.log(f"pasta do cliente: contrato não ligado à pasta ({type(erro).__name__}); tenta de novo")
            continue
        criado = _criado(x)
        if r == "sem_pasta" and criado and agora - criado < TENTAR_POR:
            e["ligar_espera"][tok] = (agora + timedelta(hours=2)).isoformat()
            continue
        e["ligar_espera"].pop(tok, None)
        e["ligados"].append(tok)
        if r == "ligado":
            d.log("pasta do cliente: telefone do contrato assinado ligado à pasta do cliente")
    e["ligados"] = e["ligados"][-400:]


def rodada(agora, contagem, d):
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    _estado["ultima"] = agora
    import zapsign as zs
    if not zs.ativo() or zs.ambiente() != "producao" or not os.environ.get("EASYJUR_TOKEN"):
        return
    e = ler_estado()
    antes = json.dumps(e, sort_keys=True)
    try:
        docs = _recentes(zs, agora)
    except Exception as erro:
        d.log(f"ficha do cliente: ZapSign não lido ({type(erro).__name__})")
        return
    _estado["docs"], _estado["docs_em"] = docs, agora.isoformat()   # analise_documentacao usa a mesma leitura
    for x in docs:
        tok = x["token"]
        if tok in e["feitos"] or (e["espera"].get(tok) and agora.isoformat() < e["espera"][tok]["proxima"]):
            continue
        try:
            doc = zs._chamar("GET", f"/docs/{tok}/") or {}
            dados = dados_do_contrato(doc, d)
            pessoa, como = achar_pessoa(dados, d) if dados and dados["nome"] else (None, "")
        except Exception as erro:
            d.log(f"ficha do cliente: contrato não conferido ({type(erro).__name__})")
            continue
        if not dados:
            e["feitos"].append(tok)
            continue
        if not pessoa:
            esp = e["espera"].setdefault(tok, {"desde": agora.isoformat()})
            if not esp.get("avisado"):   # 04/12: sem cadastro 2 h depois, o advogado recebe o plano pronto (com o sim)
                try:
                    import contrato_cadastro
                    esp["avisado"] = contrato_cadastro.avisar_zapsign(tok, dados, doc, _criado(x), agora, d)
                except Exception as erro:
                    d.log(f"ficha do cliente: aviso de contrato sem cadastro falhou ({type(erro).__name__})")
            if agora - datetime.fromisoformat(esp["desde"]) > TENTAR_POR:
                e["espera"].pop(tok, None)
                e["feitos"].append(tok)
                d.log("ficha do cliente: contrato assinado sem cadastro achado no EasyJur em 7 dias")
            else:   # antes do aviso, confere de novo em 2 h; depois dele, uma vez por dia
                esp["proxima"] = (agora + (timedelta(days=1) if esp.get("avisado") else timedelta(hours=2))).isoformat()
            continue
        try:   # a lista do EasyJur não traz RG, profissão, endereço...: lê a ficha inteira antes de comparar
            import pasta_cliente as pc
            ficha = pc._easyjur(d).chamar("get_pessoa", pessoa_id=int(pessoa["id"])) or {}
            pessoa = dict(pessoa, **(ficha.get("data", ficha) if isinstance(ficha, dict) else {}))
        except Exception as erro:
            d.log(f"ficha do cliente: ficha do EasyJur não lida ({type(erro).__name__})")
            continue
        m = mudancas(pessoa, dados, d)
        if m and not d.DRY_RUN:
            try:
                feito = gravar(pessoa["id"], m, d)
            except Exception as erro:
                d.log(f"ficha do cliente: EasyJur recusou ({type(erro).__name__}); tenta de novo")
                continue
            d.log(f"ficha do cliente: {len(feito)} campo(s) preenchido(s) pelo contrato (pessoa achada pelo {como})")
            contagem["fichas_completadas"] = contagem.get("fichas_completadas", 0) + 1
        e["espera"].pop(tok, None)
        e["feitos"].append(tok)
    e["feitos"] = e["feitos"][-400:]
    if not d.DRY_RUN:
        _ligar(docs, e, agora, d, zs)
    if json.dumps(e, sort_keys=True) != antes:
        gravar_estado(e)
