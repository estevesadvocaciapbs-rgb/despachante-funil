"""Cópia diária, só de leitura, da Za.Ia para o Supabase privado (fase 1 da Za.Ia própria, 28/11/2026).

O que copia: equipe, etiquetas, contatos (pessoas no centro), funis do CRM com etapas, cards e histórico,
tarefas, roteiros e conhecimento (FAQ e exemplos), conversas e mensagens. Tabelas em vps/supabase/copia_zaia.sql.

Como lê: pelo conector MCP da Za.Ia (o mesmo do despachante, token ZAIA_TOKEN). A API REST /api/v1 responde
"API não habilitada para este tenant" (403) com o nosso token, então ela fica de fora até a Za.Ia liberar.
- Só leitura: o Leitor recusa qualquer ferramenta fora de LEITURAS. Nada é escrito na Za.Ia.
- Ritmo baixo: 8 leituras por minuto (a Za.Ia aceita 60 no total e o plantão precisa da folga; --por-minuto
  muda, até 20). No 429 espera 1, 2 e 4 min; se continuar, para e a próxima rodada segue de onde parou.
- Incremental: mensagens só das conversas cujo updatedAt mudou; histórico só dos cards alterados (alteradosDesde).
  Contatos, tarefas, etiquetas, cards e roteiros não têm data de alteração na Za.Ia; a lista inteira custa poucas
  leituras (100 por página) e é regravada (upsert pelo id da Za.Ia), o que também mostra o que sumiu de lá.
- Idempotente: tudo é gravado pelo id da Za.Ia; rodar duas vezes não duplica.
- Privacidade: o repositório é público. O log e a tabela copia_execucoes levam só contagens e tipos de erro.
  CPF nunca é gravado: no texto vira [CPF] e na pessoa vira HMAC-SHA256 com CPF_HMAC_CHAVE (segredo do VPS).
  Sem a chave, o CPF é só mascarado e a conversa fica com cpf_pendente; quando a chave chegar, ela é relida.

Uso no VPS: python vps/com_segredos.py copia_zaia.py [--minutos 25] [--por-minuto 8] [--relatorio]
"""
import hashlib
import hmac
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone

import telefones

LEITURAS = frozenset({
    "listar_membros", "listar_etiquetas", "listar_contatos", "listar_databases_crm", "listar_contatos_crm",
    "ler_historico_card", "listar_colunas_kanban", "listar_tarefas", "listar_roteiros", "ler_roteiro",
    "listar_conhecimento", "listar_conversas", "ler_conversa", "listar_conversas_por_contato",
    "exportar_conversa",
})
POR_CONTATO_POR_RODADA = 25   # contatos sem conversa conferidos um a um por rodada (a lista geral deixa escapar)
POR_MINUTO = 8                 # a Za.Ia aceita 60/min no total e o plantão precisa da folga (pedido de 28/11)
INTERVALO_S = 60 / POR_MINUTO
PAUSAS_LIMITE_S = (60, 120, 240)
PAGINA = 100
LOTE_BANCO = 500
MINUTOS_PADRAO = 25            # o rotina.sh corta em 30 min
AUDIO = {"AUDIO", "PTT", "VOICE"}
DE = {"CONTACT": "pessoa", "AGENT": "agente", "AI": "agente", "BOT": "agente", "USER": "equipe"}


class LimiteZaia(Exception):
    """A Za.Ia seguiu recusando por limite de leituras; a rodada para e a próxima continua."""


class TempoEsgotado(Exception):
    """Acabou o tempo da rodada; o que foi gravado fica, o resto vai na próxima."""


def agora_iso(dt=None):
    return (dt or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _tipo_erro(erro):
    m = re.search(r"HTTP (\d{3})", str(erro))
    return f"{type(erro).__name__}{' HTTP ' + m.group(1) if m else ''}"


def _e_limite(erro):
    t = str(erro).lower()
    return "429" in t or "fila_cheia" in t or "limite de requisi" in t or "rate limit" in t or "too many" in t


# ---------------------------------------------------------------- leitura da Za.Ia (só leitura, ritmo baixo)
class Leitor:
    def __init__(self, conectar, dormir=time.sleep, relogio=time.monotonic, prazo=None, intervalo=INTERVALO_S):
        self.conectar, self.dormir, self.relogio, self.prazo = conectar, dormir, relogio, prazo
        self.intervalo = intervalo
        self.cli, self.leituras, self._ultimo = None, 0, None

    def _esperar_vez(self):
        if self._ultimo is not None:
            falta = self._ultimo + self.intervalo - self.relogio()
            if falta > 0:
                self.dormir(falta)
        self._ultimo = self.relogio()

    def ler(self, ferramenta, **args):
        if ferramenta not in LEITURAS:
            raise PermissionError(f"copia_zaia só lê: {ferramenta} não é leitura")
        if self.prazo is not None and self.relogio() >= self.prazo:
            raise TempoEsgotado()
        limites, falhas = 0, 0
        while True:
            self._esperar_vez()
            try:
                if self.cli is None:
                    self.cli = self.conectar()
                self.leituras += 1
                return self.cli.chamar_cru(ferramenta, **args)
            except RuntimeError as erro:
                if _e_limite(erro):
                    if limites >= len(PAUSAS_LIMITE_S):
                        raise LimiteZaia() from None
                    self.dormir(PAUSAS_LIMITE_S[limites])
                    limites += 1
                    continue
                falhas += 1
                self.cli = None          # sessão do MCP pode ter vencido: reconecta uma vez
                if falhas > 1:
                    raise

    def paginar(self, ferramenta, chave, limite=PAGINA, repassar=0, **args):
        """Lê todas as páginas (limit/offset). Devolve (itens sem repetir id, total que a Za.Ia informou).
        repassar: quantas voltas extras dar quando vierem menos itens que o total (a lista de conversas é
        ordenada pela última atualização, então quem muda durante a leitura pula de página e escapa)."""
        itens, vistos, total = [], set(), None
        for volta in range(repassar + 1):
            offset = 0
            while True:
                r = self.ler(ferramenta, limit=limite, offset=offset, **args) or {}
                pagina = r.get(chave) or []
                total = r.get("total", total)
                novos = [x for x in pagina if x.get("id") not in vistos]
                vistos.update(x.get("id") for x in novos)
                itens += novos
                if len(pagina) < limite or (not novos and not volta) or offset > 50000:
                    break
                if volta and total is not None and len(itens) >= total:
                    break
                offset += limite
            if total is None or len(itens) >= total:
                break
        return itens, total


# ---------------------------------------------------------------- Supabase (PostgREST)
class Banco:
    def __init__(self, url, chave, abrir=urllib.request.urlopen, dormir=time.sleep):
        self.base = url.rstrip("/") + "/rest/v1/"
        self.cab = {"apikey": chave, "Content-Type": "application/json"}
        if chave.startswith("eyJ"):
            self.cab["Authorization"] = f"Bearer {chave}"
        self.abrir, self.dormir = abrir, dormir

    @staticmethod
    def filtro(filtros):
        partes = []
        for col, (op, val) in (filtros or {}).items():
            if op == "in":
                val = "(" + ",".join('"' + str(v).replace('"', '') + '"' for v in val) + ")"
            partes.append(f"{col}={op}.{urllib.parse.quote(str(val), safe='(),\"')}")
        return "&".join(partes)

    def _req(self, metodo, caminho, corpo=None, extra=None):
        dados = json.dumps(corpo, ensure_ascii=False).encode() if corpo is not None else None
        for tentativa in range(3):
            req = urllib.request.Request(self.base + caminho, data=dados, method=metodo,
                                         headers=dict(self.cab, **(extra or {})))
            try:
                with self.abrir(req, timeout=60) as r:
                    bruto = r.read().decode() or "null"
                    return json.loads(bruto), dict(r.headers)
            except urllib.error.HTTPError as e:
                if e.code < 500 or tentativa == 2:
                    raise RuntimeError(f"Supabase: HTTP {e.code} em {caminho.split('?')[0]}") from None
            except (urllib.error.URLError, OSError, ValueError) as e:
                if tentativa == 2:
                    raise RuntimeError(f"Supabase: sem conexão ({type(e).__name__})") from None
            self.dormir(5 * (tentativa + 1))

    def gravar(self, tabela, linhas, conflito, ignorar_existentes=False):
        """Upsert em lotes; todas as linhas com as mesmas chaves (o PostgREST exige)."""
        if not linhas:
            return 0
        chaves = sorted({k for l in linhas for k in l})
        linhas = [{k: l.get(k) for k in chaves} for l in linhas]
        modo = "ignore-duplicates" if ignorar_existentes else "merge-duplicates"
        for i in range(0, len(linhas), LOTE_BANCO):
            self._req("POST", f"{tabela}?on_conflict={conflito}", linhas[i:i + LOTE_BANCO],
                      {"Prefer": f"resolution={modo},return=minimal"})
        return len(linhas)

    def atualizar(self, tabela, filtros, valores):
        self._req("PATCH", f"{tabela}?{self.filtro(filtros)}", valores, {"Prefer": "return=minimal"})

    def ler(self, tabela, colunas, filtros=None):
        linhas, inicio = [], 0
        f = self.filtro(filtros)
        while True:
            pagina, _ = self._req("GET", f"{tabela}?select={colunas}{'&' + f if f else ''}"
                                         f"&order={colunas.split(',')[0]}&limit=1000&offset={inicio}")
            linhas += pagina or []
            if not pagina or len(pagina) < 1000:
                return linhas
            inicio += 1000

    def contar(self, tabela, filtros=None):
        f = self.filtro(filtros)
        _, cab = self._req("GET", f"{tabela}?select=*{'&' + f if f else ''}&limit=1",
                           extra={"Prefer": "count=exact", "Range-Unit": "items", "Range": "0-0"})
        intervalo = {k.lower(): v for k, v in cab.items()}.get("content-range", "*/0")
        return int(intervalo.split("/")[-1]) if intervalo.split("/")[-1].isdigit() else 0

    def ler_estado(self, chave, padrao=None):
        r = self.ler("estado", "chave,valor", {"chave": ("eq", chave)})
        return r[0]["valor"] if r else padrao

    def gravar_estado(self, chave, valor):
        self.gravar("estado", [{"chave": chave, "valor": valor, "atualizado": agora_iso()}], "chave")


# ---------------------------------------------------------------- CPF e telefone
RE_CPF = re.compile(r"(?<!\d)(\d{3})([.\s]?)(\d{3})([.\s]?)(\d{3})([-.\s]?)(\d{2})(?!\d)")


def cpf_valido(dig):
    if len(dig) != 11 or dig == dig[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(dig[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(dig[n]):
            return False
    return True


def mascarar_cpf(texto):
    """Troca o CPF por [CPF]. Devolve (texto, CPFs válidos achados). Formatado sempre sai; 11 dígitos soltos só
    se o dígito verificador bate (para não apagar telefone)."""
    if not isinstance(texto, str) or not texto:
        return texto, []
    achados = []

    def troca(m):
        dig = "".join(m.group(1, 3, 5, 7))
        formatado = bool(m.group(2) or m.group(4) or m.group(6))
        valido = cpf_valido(dig)
        if valido:
            achados.append(dig)
        return "[CPF]" if (valido or (formatado and m.group(6))) else m.group(0)

    return RE_CPF.sub(troca, texto), achados


def mascarar_json(valor):
    """Mascara CPF em todos os textos de uma estrutura JSON."""
    if isinstance(valor, str):
        return mascarar_cpf(valor)
    if isinstance(valor, list):
        saida, achados = [], []
        for v in valor:
            s, a = mascarar_json(v)
            saida.append(s)
            achados += a
        return saida, achados
    if isinstance(valor, dict):
        saida, achados = {}, []
        for k, v in valor.items():
            s, a = mascarar_json(v)
            saida[k] = s
            achados += a
        return saida, achados
    return valor, []


def hash_cpf(dig, chave):
    return hmac.new(chave.encode(), dig.encode(), hashlib.sha256).hexdigest()


def tel(valor):
    """Telefone como chave de pessoa: 55 + DDD + número (celular com o 9). Grupo e lixo ficam sem pessoa."""
    certo = telefones.whatsapp(valor)
    if certo:
        return certo
    dig = re.sub(r"\D", "", str(valor or ""))
    return dig if 8 <= len(dig) <= 15 and "@" not in str(valor or "") else None


def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------- a cópia
class Copia:
    def __init__(self, leitor, banco, chave_cpf=None, log=print, agora=lambda: datetime.now(timezone.utc)):
        self.l, self.b, self.chave_cpf, self.log, self.agora = leitor, banco, chave_cpf or None, log, agora
        self.inicio = agora_iso(agora())
        self.zaia, self.banco_n, self.partes_ok, self.erros = {}, {}, [], []
        self.contato_tel = None
        self.cpfs = {}            # telefone -> hash (primeiro CPF achado da pessoa)
        self.etapas_por_funil = {}

    # ---- utilidades
    def _marcar_sumidos(self, tabela, vistos, total, filtros_extra=None):
        """Marca o que não veio nesta passada, só se a lista veio inteira (vistos >= total da Za.Ia)."""
        if total is not None and vistos < total:
            return
        f = {"copiado_em": ("lt", self.inicio), "sumiu_em": ("is", "null")}
        f.update(filtros_extra or {})
        self.b.atualizar(tabela, f, {"sumiu_em": self.inicio})

    def _pessoas(self, por_tel, merge=True):
        """Garante as pessoas (telefone -> dados). merge=False só cria as que faltam."""
        linhas = [dict(v, telefone=t, atualizado_em=self.inicio) for t, v in por_tel.items() if t]
        self.b.gravar("pessoas", linhas, "telefone", ignorar_existentes=not merge)

    def _guardar_cpf(self, telefone, achados):
        if telefone and achados and self.chave_cpf and telefone not in self.cpfs:
            self.cpfs[telefone] = hash_cpf(achados[0], self.chave_cpf)

    def _gravar_cpfs(self):
        for t, h in self.cpfs.items():
            self.b.atualizar("pessoas", {"telefone": ("eq", t), "cpf_hash": ("is", "null")}, {"cpf_hash": h})
        self.cpfs = {}

    def _mapa_contatos(self):
        if self.contato_tel is None:
            self.contato_tel = {r["zaia_id"]: r["pessoa_tel"]
                                for r in self.b.ler("zaia_contatos", "zaia_id,pessoa_tel")}
        return self.contato_tel

    # ---- partes
    def membros(self):
        itens = (self.l.ler("listar_membros") or {}).get("membros") or []
        self.b.gravar("zaia_membros", [{"zaia_id": m["id"], "nome": m.get("nome"), "papel": m.get("papel"),
                                         "sumiu_em": None, "copiado_em": self.inicio} for m in itens], "zaia_id")
        self._marcar_sumidos("zaia_membros", len(itens), len(itens))
        self.zaia["membros"] = len(itens)
        self.banco_n["membros"] = self.b.contar("zaia_membros", {"sumiu_em": ("is", "null")})

    def etiquetas(self):
        itens = (self.l.ler("listar_etiquetas") or {}).get("etiquetas") or []
        self.b.gravar("zaia_etiquetas", [{
            "zaia_id": e["id"], "nome": e.get("nome"), "descricao": e.get("descricao"), "cor": e.get("cor"),
            "padrao": e.get("padrao"), "sistema": e.get("sistema"), "bloqueia_ia": e.get("bloqueiaIa"),
            "agente_responde": e.get("agenteResponde"), "modo_audio": e.get("modoAudio"),
            "agente_id": e.get("agentId"), "total_contatos": e.get("totalContatos"),
            "sumiu_em": None, "copiado_em": self.inicio} for e in itens], "zaia_id")
        self._marcar_sumidos("zaia_etiquetas", len(itens), len(itens))
        self.zaia["etiquetas"] = len(itens)
        self.banco_n["etiquetas"] = self.b.contar("zaia_etiquetas", {"sumiu_em": ("is", "null")})

    def contatos(self):
        itens, total = self.l.paginar("listar_contatos", "contatos")
        pessoas, linhas = {}, []
        for c in itens:
            t = tel(c.get("phone"))
            nomes = [sem_acento(e.get("name")) for e in c.get("labels") or []]
            if t:
                p = pessoas.setdefault(t, {"nome": None, "tipo": "lead", "optout": False})
                p["nome"] = p["nome"] or c.get("name")
                if "CLIENT" in str(c.get("status") or "").upper():
                    p["tipo"] = "cliente"
                p["optout"] = p["optout"] or any("nao contatar" in n for n in nomes)
            linhas.append({"zaia_id": c["id"], "pessoa_tel": t, "nome": c.get("name"), "telefone": c.get("phone"),
                           "email": c.get("email"), "status": c.get("status"), "origem": c.get("source"),
                           "etiquetas": [e.get("id") for e in c.get("labels") or [] if e.get("id")],
                           "criado_zaia": c.get("createdAt"), "sumiu_em": None, "copiado_em": self.inicio})
        self._pessoas(pessoas)
        self.b.atualizar("pessoas", {"optout": ("eq", "true"), "optout_em": ("is", "null")},
                         {"optout_em": self.inicio})
        self.b.gravar("zaia_contatos", linhas, "zaia_id")
        self._marcar_sumidos("zaia_contatos", len(itens), total)
        self.contato_tel = None
        self.zaia["contatos"] = total if total is not None else len(itens)
        self.banco_n["contatos"] = self.b.contar("zaia_contatos", {"sumiu_em": ("is", "null")})

    def crm(self):
        funis = (self.l.ler("listar_databases_crm") or {}).get("databases") or []
        self.b.gravar("zaia_funis", [{"zaia_id": f["id"], "nome": f.get("name"), "descricao": f.get("description"),
                                      "campos": f.get("properties") or [], "criado_zaia": f.get("createdAt"),
                                      "sumiu_em": None, "copiado_em": self.inicio} for f in funis], "zaia_id")
        self._marcar_sumidos("zaia_funis", len(funis), len(funis))
        n_cards, n_hist = 0, 0
        for f in funis:
            c, h = self._funil(f)
            n_cards += c
            n_hist += h
        self._gravar_cpfs()
        self.zaia["funis"] = len(funis)
        self.zaia["cards"] = n_cards
        self.zaia["historicos_lidos"] = n_hist
        self.banco_n["funis"] = self.b.contar("zaia_funis", {"sumiu_em": ("is", "null")})
        self.banco_n["cards"] = self.b.contar("zaia_cards", {"sumiu_em": ("is", "null")})
        self.banco_n["eventos_de_card"] = self.b.contar("zaia_card_historico")

    def _funil(self, f):
        fid = f["id"]
        status = next((p for p in f.get("properties") or [] if p.get("slug") == "status"), None)
        rotulos = (status or {}).get("opcoes") or []
        chave_estado = f"copia_zaia/crm/{fid}"
        estado = self.b.ler_estado(chave_estado, {}) or {}
        cursor = estado.get("cursor")
        # 1ª carga interrompida: o passe começa quando ela começou, para a rodada seguinte pegar o que mudou durante
        passe = estado.get("inicio_passe") if not cursor and estado.get("inicio_passe") else self.inicio
        if not cursor and estado.get("inicio_passe") != passe:
            self.b.gravar_estado(chave_estado, {"cursor": None, "inicio_passe": passe})

        cards, _ = self.l.paginar("listar_contatos_crm", "contatos", databaseId=fid)
        guardados = {r["zaia_id"]: r for r in self.b.ler("zaia_cards", "zaia_id,etapa,historico_em",
                                                         {"funil_id": ("eq", fid)})}
        por_opcao = {r["opcao_id"]: r["rotulo"] for r in self.b.ler("zaia_etapas", "rotulo,opcao_id",
                                                                    {"funil_id": ("eq", fid)}) if r.get("opcao_id")}
        sem_historico = {c["id"] for c in cards if not (guardados.get(c["id"]) or {}).get("historico_em")}
        if cursor:
            alterados, _ = self.l.paginar("listar_contatos_crm", "contatos", databaseId=fid,
                                          alteradosDesde=cursor)
            ler_hist = {c["id"] for c in alterados} | sem_historico
        else:
            ler_hist = sem_historico

        def opcao_status(card):
            for v in card.get("propertyValues") or []:
                if status and v.get("propertyId") == status.get("id") and v.get("optionIds"):
                    return v["optionIds"][0]
            return None

        def linhas_cards(etapa_de):
            linhas = []
            for c in cards:
                t = tel(c.get("phone"))
                valores, achados = mascarar_json(c.get("propertyValues") or [])
                self._guardar_cpf(t, achados)
                g = guardados.get(c["id"]) or {}
                linhas.append({
                    "zaia_id": c["id"], "funil_id": fid, "pessoa_tel": t, "nome": c.get("name"),
                    "telefone": c.get("phone"), "email": c.get("email"), "etapa": etapa_de(c, g),
                    "valores": valores, "anuncio": {k: c[k] for k in ("anuncioMeta", "cliquesAnuncio") if k in c} or None,
                    "criado_zaia": c.get("createdAt"), "cpf_pendente": bool(achados) and not self.chave_cpf,
                    "historico_em": g.get("historico_em"), "sumiu_em": None, "copiado_em": self.inicio})
            return linhas

        # 1) pessoas e cards (o histórico depende do card existir)
        self._pessoas({tel(c.get("phone")): {"nome": c.get("name")} for c in cards if tel(c.get("phone"))},
                      merge=False)
        self.b.gravar("zaia_cards", linhas_cards(lambda c, g: por_opcao.get(opcao_status(c)) or g.get("etapa")),
                      "zaia_id")
        # 2) histórico dos cards novos ou alterados; cada card fica marcado na hora (a carga pode parar e seguir)
        etapa_hist, ligacoes, n_hist = {}, Counter(), 0
        for c in cards:
            if c["id"] not in ler_hist:
                continue
            eventos = self._historico(c["id"])
            n_hist += 1
            ultimo = next((e for e in eventos if e.get("evento") == "CARD_MOVED"), None)
            para = ((ultimo or {}).get("dados") or {}).get("to")
            atual = {"historico_em": self.inicio}
            if para:
                etapa_hist[c["id"]] = atual["etapa"] = para
                if opcao_status(c):
                    ligacoes[(opcao_status(c), para)] += 1
            self.b.atualizar("zaia_cards", {"zaia_id": ("eq", c["id"])}, atual)
            guardados.setdefault(c["id"], {}).update(atual)
        # 3) etapa de quem não teve histórico lido: o id da opção do Status, aprendido pelos históricos
        for (op, rotulo), _ in sorted(ligacoes.items(), key=lambda x: x[1]):
            por_opcao[op] = rotulo          # o mais frequente fica por último e vence
        self.b.gravar("zaia_cards", linhas_cards(lambda c, g: etapa_hist.get(c["id"]) or
                                                 por_opcao.get(opcao_status(c)) or g.get("etapa")), "zaia_id")
        self._marcar_sumidos("zaia_cards", len(cards), len(cards), {"funil_id": ("eq", fid)})
        rotulo_op = {r: op for op, r in por_opcao.items()}
        self.b.gravar("zaia_etapas", [{"funil_id": fid, "ordem": i, "rotulo": r, "opcao_id": rotulo_op.get(r),
                                       "sumiu_em": None, "copiado_em": self.inicio}
                                      for i, r in enumerate(rotulos)], "funil_id,rotulo")
        self._marcar_sumidos("zaia_etapas", len(rotulos), len(rotulos), {"funil_id": ("eq", fid)})
        self.b.gravar_estado(chave_estado, {"cursor": passe, "inicio_passe": None})
        return len(cards), n_hist

    def _historico(self, card_id):
        eventos, _ = self.l.paginar("ler_historico_card", "data", id=card_id)
        linhas = []
        for e in eventos:
            dados, _ = mascarar_json(e.get("dados"))
            movido = e.get("evento") == "CARD_MOVED" and isinstance(dados, dict)
            linhas.append({"zaia_id": e["id"], "card_id": card_id, "evento": e.get("evento") or "?",
                           "de_etapa": dados.get("from") if movido else None,
                           "para_etapa": dados.get("to") if movido else None,
                           "dados": dados, "autor": e.get("autor"), "via": e.get("via"),
                           "data_hora": e.get("dataHora"), "copiado_em": self.inicio})
        self.b.gravar("zaia_card_historico", linhas, "zaia_id")
        return eventos

    def tarefas(self):
        colunas = (self.l.ler("listar_colunas_kanban") or {}).get("colunas") or []
        self.b.gravar("zaia_colunas_tarefa", [{"zaia_id": c["id"], "nome": c.get("nome"), "slug": c.get("slug"),
                                               "ordem": c.get("ordem"), "total_tarefas": c.get("totalTarefas"),
                                               "sumiu_em": None, "copiado_em": self.inicio} for c in colunas],
                      "zaia_id")
        self._marcar_sumidos("zaia_colunas_tarefa", len(colunas), len(colunas))
        total = sum(int(c.get("totalTarefas") or 0) for c in colunas)
        itens = self._listar_tarefas(colunas)
        mapa = self._mapa_contatos()
        linhas = []
        for t in itens:
            titulo, a1 = mascarar_cpf(t.get("title"))
            descricao, a2 = mascarar_cpf(t.get("description"))
            pessoa = mapa.get(t.get("contatoId"))
            self._guardar_cpf(pessoa, a1 + a2)
            col = t.get("column") or {}
            linhas.append({"zaia_id": t["id"], "titulo": titulo, "descricao": descricao,
                           "prioridade": t.get("priority"), "prazo": t.get("dueDate"),
                           "concluida_em": t.get("completedAt"), "criado_zaia": t.get("createdAt"),
                           "coluna_id": col.get("id"), "coluna_slug": col.get("slug"),
                           "responsavel_id": t.get("assigneeId"),
                           "responsavel_nome": (t.get("assignee") or {}).get("name"),
                           "contato_id": t.get("contatoId"), "card_id": t.get("contatoCrmId"), "pessoa_tel": pessoa,
                           "sumiu_em": None, "copiado_em": self.inicio})
        self.b.gravar("zaia_tarefas", linhas, "zaia_id")
        self._gravar_cpfs()
        self._marcar_sumidos("zaia_tarefas", len(itens), total)
        self.zaia["tarefas"] = total
        self.zaia["tarefas_listadas"] = len(itens)
        self.banco_n["tarefas"] = self.b.contar("zaia_tarefas", {"sumiu_em": ("is", "null")})

    def _listar_tarefas(self, colunas):
        """listar_tarefas ignora offset (devolve sempre as mesmas 100) e só filtra por coluna e responsável:
        lê coluna por coluna e, na coluna que encher a página, responsável por responsável."""
        vistos = {}
        def juntar(r):
            for t in (r or {}).get("tarefas") or []:
                vistos.setdefault(t["id"], t)
            return len((r or {}).get("tarefas") or [])
        membros = None
        for c in colunas:
            if juntar(self.l.ler("listar_tarefas", limit=PAGINA, slugColuna=c.get("slug"))) < PAGINA:
                continue
            if membros is None:
                membros = (self.l.ler("listar_membros") or {}).get("membros") or []
            for m in membros:
                juntar(self.l.ler("listar_tarefas", limit=PAGINA, slugColuna=c.get("slug"), responsavelId=m["id"]))
        return list(vistos.values())

    def roteiros(self):
        """O roteiro completo só é relido se for novo, se o resumo mudou ou aos domingos (poupa ~33 leituras/dia)."""
        resumo = (self.l.ler("listar_roteiros", incluirInativos=True) or {}).get("roteiros") or []
        guardados = {r["slug"]: r["dados"] for r in self.b.ler("zaia_roteiros", "slug,dados")}
        domingo = self.agora().weekday() == 6
        linhas, relidos = [], 0
        for r in resumo:
            antigo = guardados.get(r["slug"])
            if antigo and not domingo and all(antigo.get(k) == v for k, v in r.items()):
                dados = antigo
            else:
                detalhe = self.l.ler("ler_roteiro", slug=r["slug"]) or {}
                dados = dict(r, **detalhe) if isinstance(detalhe, dict) else dict(r)
                dados.update(r)
                relidos += 1
            linhas.append({"slug": r["slug"], "nome": r.get("nome"), "tipo": r.get("tipo"), "ativo": r.get("ativo"),
                           "built_in": r.get("builtIn"), "ordem": r.get("ordem"),
                           "total_passos": r.get("totalPassos"), "dados": dados,
                           "sumiu_em": None, "copiado_em": self.inicio})
        self.b.gravar("zaia_roteiros", linhas, "slug")
        self._marcar_sumidos("zaia_roteiros", len(resumo), len(resumo))
        self.zaia["roteiros"] = len(resumo)
        self.zaia["roteiros_ativos"] = sum(1 for r in resumo if r.get("ativo"))
        self.zaia["roteiros_relidos"] = relidos
        self.banco_n["roteiros"] = self.b.contar("zaia_roteiros", {"sumiu_em": ("is", "null")})

    def conhecimento(self):
        itens, total = self.l.paginar("listar_conhecimento", "itens", fonte="todas")
        linhas = []
        for k in itens:
            dados, _ = mascarar_json(k)
            linhas.append({"zaia_id": k.get("id") or _id_conhecimento(k), "tipo": k.get("tipo") or "?", "pergunta": dados.get("pergunta"),
                           "resposta": dados.get("resposta"), "categoria": k.get("categoria"),
                           "tags": k.get("tags"), "regra": k.get("ruleType"), "dados": dados,
                           "sumiu_em": None, "copiado_em": self.inicio})
        self.b.gravar("zaia_conhecimento", linhas, "zaia_id")
        self._marcar_sumidos("zaia_conhecimento", len(itens), total)
        tipos = Counter(k.get("tipo") for k in itens)
        self.zaia["conhecimento"] = total if total is not None else len(itens)
        self.zaia["faq"] = tipos.get("faq", 0)
        self.banco_n["conhecimento"] = self.b.contar("zaia_conhecimento", {"sumiu_em": ("is", "null")})
        self.banco_n["faq"] = self.b.contar("zaia_conhecimento", {"sumiu_em": ("is", "null"), "tipo": ("eq", "faq")})

    def conversas(self):
        itens, total = self.l.paginar("listar_conversas", "conversas", repassar=2)
        mapa = self._mapa_contatos()
        pessoas, linhas = {}, []
        for c in itens:
            contato = c.get("contact") or {}
            t = mapa.get(contato.get("id")) or tel(contato.get("phone"))
            if t:
                pessoas[t] = {"nome": contato.get("name")}
            linhas.append({"zaia_id": c["id"], "contato_id": contato.get("id"), "pessoa_tel": t,
                           "status": c.get("status"), "canal": c.get("channel"), "criado_zaia": c.get("createdAt"),
                           "ultima_msg_em": c.get("lastMessageAt"), "atualizado_zaia": c.get("updatedAt"),
                           "sumiu_em": None, "copiado_em": self.inicio})
        self._pessoas(pessoas, merge=False)
        self.b.gravar("zaia_conversas", linhas, "zaia_id")
        self._marcar_sumidos("zaia_conversas", len(itens), total)
        self.zaia["conversas"] = total if total is not None else len(itens)
        self.banco_n["conversas"] = self.b.contar("zaia_conversas", {"sumiu_em": ("is", "null")})

        guardadas = {r["zaia_id"]: r for r in self.b.ler(
            "zaia_conversas", "zaia_id,msgs_ate,cpf_pendente,pessoa_tel,ultima_msg_em,atualizado_zaia,sumiu_em")}
        listadas = {linha["zaia_id"] for linha in linhas}
        # as que a lista geral não trouxe (achadas pelo contato) e ainda não têm mensagens copiadas
        pendentes = [g for z, g in guardadas.items()
                     if z not in listadas and not g.get("msgs_ate") and not g.get("sumiu_em")]
        for linha in linhas:
            g = guardadas.get(linha["zaia_id"]) or {}
            # pela última mensagem, não pelo updatedAt: ler a conversa pelo MCP muda o updatedAt na Za.Ia,
            # e aí toda conversa parecia mudada no dia seguinte
            ultima = _instante(linha["ultima_msg_em"])
            mudou = not g.get("msgs_ate") or (ultima is not None and ultima > _instante(g.get("msgs_ate")))
            if mudou or (g.get("cpf_pendente") and self.chave_cpf):
                pendentes.append(linha)
        pendentes.sort(key=lambda x: x["ultima_msg_em"] or "", reverse=True)   # as mais recentes primeiro
        self.zaia["conversas_para_ler"] = len(pendentes)
        lidas, n_msgs, tipos, com_erro, seguidas = 0, 0, Counter(), 0, 0
        try:
            for linha in pendentes:
                try:
                    n, tp = self._mensagens(linha)
                except RuntimeError:
                    # a Za.Ia às vezes devolve "resposta vazia" para uma conversa: pula e tenta de novo amanhã;
                    # 5 seguidas é a Za.Ia ou o banco fora do ar, aí para
                    com_erro += 1
                    seguidas += 1
                    if seguidas >= 5:
                        raise
                    continue
                seguidas = 0
                lidas += 1
                n_msgs += n
                tipos.update(tp)
        finally:
            self.zaia["conversas_com_erro"] = com_erro
            self._gravar_cpfs()
            self.zaia["conversas_lidas"] = lidas
            self.zaia["mensagens_lidas"] = n_msgs
            self.zaia["tipos_de_mensagem"] = dict(tipos)
            self.zaia["conversas_faltando"] = len(pendentes) - lidas - com_erro
            self.banco_n["mensagens"] = self.b.contar("zaia_mensagens")
            self.banco_n["conversas_em_dia"] = self.b.contar("zaia_conversas", {"msgs_ate": ("not.is", "null")})

    def _mensagens(self, conversa):
        try:
            r = self.l.ler("ler_conversa", conversaId=conversa["zaia_id"]) or {}
        except RuntimeError as erro:
            # conversa muito longa (1.000+ mensagens): ler_conversa devolve "resposta vazia", a exportação em JSON
            # traz o histórico inteiro com os mesmos campos (sem mediaUrl)
            if "vazia" not in str(erro).lower():
                raise
            r = self.l.ler("exportar_conversa", conversaId=conversa["zaia_id"], formato="json") or {}
        msgs = r.get("messages") or []
        linhas, pendente, tipos = [], False, Counter()
        for m in msgs:
            remetente = str(m.get("sender") or "").upper()
            tipo = m.get("contentType")
            texto, achados = mascarar_cpf(m.get("content"))
            if achados and remetente == "CONTACT":
                if self.chave_cpf:
                    self._guardar_cpf(conversa["pessoa_tel"], achados)
                else:
                    pendente = True
            extra = {k: v for k, v in m.items()
                     if k not in ("id", "sender", "content", "contentType", "createdAt", "mediaUrl")}
            extra, _ = mascarar_json(extra)
            tipos[str(tipo)] += 1
            linhas.append({"conversa_id": conversa["zaia_id"], "zaia_id": m["id"],
                           "de": DE.get(remetente, "sistema"), "remetente": m.get("sender"), "tipo": tipo,
                           "texto": texto, "audio_transcrito": str(tipo or "").upper() in AUDIO and bool(texto),
                           "midia_url": m.get("mediaUrl"), "extra": extra or None, "enviada_em": m.get("createdAt"),
                           "copiado_em": self.inicio})
        # mesmo id repetido na mesma resposta derrubaria o lote inteiro
        linhas = list({l["zaia_id"]: l for l in linhas}.values())
        self.b.gravar("zaia_mensagens", linhas, "conversa_id,zaia_id")
        self.b.atualizar("zaia_conversas", {"zaia_id": ("eq", conversa["zaia_id"])},
                         {"msgs_ate": conversa["ultima_msg_em"] or conversa["atualizado_zaia"] or self.inicio, "total_mensagens": len(linhas),
                          "cpf_pendente": pendente})
        return len(linhas), tipos

    def conversas_por_contato(self):
        """A lista geral de conversas deixa algumas de fora sempre (não só por mudança durante a leitura).
        Confere, contato por contato, quem não tem nenhuma conversa no banco: até POR_CONTATO_POR_RODADA por
        rodada, e quem não tinha conversa só é conferido de novo depois de 7 dias.
        As mensagens das conversas achadas vêm na rodada seguinte (msgs_ate vazio)."""
        com = {r["contato_id"] for r in self.b.ler("zaia_conversas", "contato_id")}
        contatos = [r["zaia_id"] for r in self.b.ler("zaia_contatos", "zaia_id", {"sumiu_em": ("is", "null")})]
        chave = "copia_zaia/sem_conversa"
        vistos = self.b.ler_estado(chave, {}) or {}
        hoje = self.agora()
        recente = lambda c: c in vistos and (hoje - _instante(vistos[c])).days < 7
        fila = [c for c in contatos if c not in com and not recente(c)][:POR_CONTATO_POR_RODADA]
        mapa = self._mapa_contatos()
        achadas, conferidos = [], 0
        try:
            for c in fila:
                r = self.l.ler("listar_conversas_por_contato", contatoId=c) or {}
                conferidos += 1
                vistos[c] = self.inicio
                for x in (r.get("conversas") if isinstance(r, dict) else r) or []:
                    achadas.append({"zaia_id": x["id"], "contato_id": c, "pessoa_tel": mapa.get(c),
                                    "status": x.get("status"), "canal": x.get("channel"),
                                    "criado_zaia": x.get("createdAt"), "ultima_msg_em": x.get("lastMessageAt"),
                                    "atualizado_zaia": x.get("updatedAt"), "sumiu_em": None,
                                    "copiado_em": self.inicio})
        finally:
            if achadas:
                self.b.gravar("zaia_conversas", list({a["zaia_id"]: a for a in achadas}.values()), "zaia_id")
            vivos = set(contatos)
            self.b.gravar_estado(chave, {c: d for c, d in vistos.items() if c in vivos})
            self.zaia["contatos_conferidos"] = conferidos
            self.zaia["conversas_achadas_por_contato"] = len(achadas)
            self.banco_n["conversas"] = self.b.contar("zaia_conversas", {"sumiu_em": ("is", "null")})

    # ---- rodada
    PARTES = ("membros", "etiquetas", "contatos", "crm", "tarefas", "roteiros", "conhecimento", "conversas",
              "conversas_por_contato")

    def rodar(self, partes=None):
        parar = None
        for nome in partes or self.PARTES:
            if parar:
                break
            try:
                getattr(self, nome)()
                self.partes_ok.append(nome)
            except (LimiteZaia, TempoEsgotado) as e:
                parar = e
                self.erros.append(f"{nome}: {type(e).__name__}")
            except Exception as e:  # noqa: BLE001 — uma parte com problema não impede as outras
                self.erros.append(f"{nome}: {_tipo_erro(e)}")
        try:
            self.banco_n["pessoas"] = self.b.contar("pessoas")
        except RuntimeError:
            pass
        completa = not self.erros
        registro = {"iniciado_em": self.inicio, "terminado_em": agora_iso(self.agora()),
                    "leituras": self.l.leituras, "completa": completa, "zaia": self.zaia, "banco": self.banco_n,
                    "erro": "; ".join(self.erros) or None}
        try:
            self.b._req("POST", "copia_execucoes", registro, {"Prefer": "return=minimal"})
        except RuntimeError as e:
            self.log(f"copia_zaia: registro da rodada não gravado ({_tipo_erro(e)})")
        self.log(f"copia_zaia: {'completa' if completa else 'parcial'} · {self.l.leituras} leituras · "
                 f"Za.Ia {json.dumps(self.zaia, ensure_ascii=False)} · banco {json.dumps(self.banco_n)}"
                 + (f" · pendências: {registro['erro']}" if self.erros else ""))
        return registro


def _id_conhecimento(k):
    """Exemplos (amei/erro) vêm sem id: id estável pelo tipo, data e mensagem."""
    base = json.dumps([k.get("tipo"), k.get("criadoEm"), k.get("mensagemUsuario"), k.get("pergunta")],
                      ensure_ascii=False, sort_keys=True)
    return f"sem-id-{hashlib.sha1(base.encode('utf-8')).hexdigest()[:16]}"


def _instante(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).replace(microsecond=0)
    except ValueError:
        return str(v)


# ---------------------------------------------------------------- relatório (só números)
PARES = [("contatos", "Contatos"), ("conversas", "Conversas"), ("cards", "Cards do CRM"), ("funis", "Funis"),
         ("tarefas", "Tarefas"), ("roteiros", "Roteiros"), ("faq", "FAQ"), ("conhecimento", "Conhecimento (FAQ e exemplos)"),
         ("etiquetas", "Etiquetas"), ("membros", "Equipe")]


def relatorio(registro):
    z, b = registro.get("zaia") or {}, registro.get("banco") or {}
    linhas = ["Cópia da Za.Ia no nosso banco (só números)", ""]
    for chave, nome in PARES:
        if chave in z or chave in b:
            ok = "confere" if z.get(chave) == b.get(chave) else "não confere"
            linhas.append(f"{nome}: Za.Ia {z.get(chave, '?')}, banco {b.get(chave, '?')} ({ok})")
    if "mensagens" in b:
        linhas.append(f"Mensagens no banco: {b['mensagens']} (de {b.get('conversas_em_dia', '?')} conversas copiadas)")
    if "tarefas" in z and z.get("tarefas") != b.get("tarefas"):
        linhas.append("Tarefas: a Za.Ia só deixa ler 100 por pessoa em cada coluna; as que passam disso não vêm "
                      "(as novas entram a cada dia)")
    if z.get("conversas_com_erro"):
        linhas.append(f"Conversas que a Za.Ia não entregou: {z['conversas_com_erro']} (a cópia tenta de novo amanhã)")
    if "pessoas" in b:
        linhas.append(f"Pessoas (um cadastro por telefone): {b['pessoas']}")
    if "eventos_de_card" in b:
        linhas.append(f"Movimentos dos cards guardados: {b['eventos_de_card']}")
    linhas.append("")
    linhas.append("Rodada completa." if registro.get("completa") else
                  "Rodada parcial. A próxima continua de onde parou.")
    linhas.append(f"Leituras feitas na Za.Ia: {registro.get('leituras')}. Nada foi alterado na Za.Ia.")
    return "\n".join(linhas)


def main(argv):
    minutos, por_minuto = MINUTOS_PADRAO, POR_MINUTO
    if "--minutos" in argv:
        minutos = float(argv[argv.index("--minutos") + 1])
    if "--por-minuto" in argv:
        por_minuto = min(20.0, float(argv[argv.index("--por-minuto") + 1]))
    banco = Banco(os.environ["SUPABASE_URL"], os.environ["SUPABASE_CHAVE_SERVICO"])
    if "--relatorio" in argv:
        ult = banco._req("GET", "copia_execucoes?select=*&order=id.desc&limit=1")[0]
        print(relatorio(ult[0]) if ult else "sem rodada registrada")
        return 0
    import despachante
    prazo = time.monotonic() + minutos * 60
    leitor = Leitor(lambda: despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia"),
                    prazo=prazo, intervalo=60 / por_minuto)
    copia = Copia(leitor, banco, os.environ.get("CPF_HMAC_CHAVE"))
    registro = copia.rodar()
    return 0 if registro["completa"] or set(copia.partes_ok) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
