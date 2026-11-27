# Kick Chat Timer
# Copyright (C) 2026 Yuri Freire
# SPDX-License-Identifier: GPL-3.0-or-later
# Este programa é software livre: veja o arquivo LICENSE.

"""
Kick Chat Timer — app de desktop (Python + tkinter) para enviar mensagens
pré-prontas no chat de uma live da Kick.

- Timer automático: envia uma mensagem (aleatória ou em sequência) a cada X minutos
- Botões: enviam a mensagem na hora, sem alterar o timer
Usa a API oficial da Kick (https://docs.kick.com). Só usa a biblioteca padrão do Python.
"""

import base64
import hashlib
import json
import os
import queue
import random
import secrets
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
import tkinter as tk
from tkinter import messagebox

if getattr(sys, "frozen", False):  # executável gerado pelo PyInstaller
    DIR = os.path.dirname(sys.executable)
else:
    DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(DIR, "config.json")
TOKENS_FILE = os.path.join(DIR, "tokens.json")
ENV_FILE = os.path.join(DIR, ".env")

AUTH_URL = "https://id.kick.com/oauth/authorize"
TOKEN_URL = "https://id.kick.com/oauth/token"
API = "https://api.kick.com/public/v1"
SCOPES = "user:read channel:read chat:write"
USER_AGENT = "KickChatTimer/1.0"

# cores
BG = "#0b0e0f"
CARD = "#15191b"
CARD2 = "#1d2225"
BORDA = "#2a3034"
TEXTO = "#e8ecee"
SUAVE = "#8b969c"
VERDE = "#53fc18"
VERDE_ESCURO = "#0b1a05"
VERMELHO = "#ff4d4f"


# ---------------------------------------------------------------- config

def load_env():
    if not os.path.exists(ENV_FILE):
        raise ValueError('Arquivo ".env" não encontrado.\nCopie ".env.example" para ".env" e preencha.')
    env = {}
    with open(ENV_FILE, encoding="utf-8-sig") as f:
        for linha in f:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    for k in ("KICK_CLIENT_ID", "KICK_CLIENT_SECRET", "KICK_REDIRECT_URI"):
        if not env.get(k):
            raise ValueError(f"Variável {k} vazia no .env")
    return env


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if unicodedata.category(c) != "Mn").lower()


def load_config():
    with open(CONFIG_FILE, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    if not cfg.get("canal") or cfg["canal"] == "nome-do-canal":
        raise ValueError('Defina "canal" no config.json')
    msgs = cfg.get("mensagens")
    if not isinstance(msgs, list) or not msgs:
        raise ValueError('Adicione pelo menos uma mensagem em "mensagens" no config.json')
    for m in msgs:
        if len(m) > 500:
            raise ValueError(f'Mensagem com mais de 500 caracteres: "{m[:40]}..."')
    try:
        cfg["intervaloMinutos"] = float(cfg.get("intervaloMinutos", 20))
    except (TypeError, ValueError):
        cfg["intervaloMinutos"] = 20
    if cfg["intervaloMinutos"] < 1:
        raise ValueError("intervaloMinutos deve ser no mínimo 1")
    cfg["aleatoria"] = sem_acento(cfg.get("ordem", "")) == "aleatoria"
    cfg["somenteQuandoAoVivo"] = bool(cfg.get("somenteQuandoAoVivo", True))
    cfg["enviarAoIniciar"] = bool(cfg.get("enviarAoIniciar", False))
    cfg["mensagemInicial"] = str(cfg.get("mensagemInicial") or "").strip()
    if len(cfg["mensagemInicial"]) > 500:
        raise ValueError("A mensagemInicial passa de 500 caracteres")
    return cfg


def salvar_mensagens(frases, inicial):
    """Grava as frases e a mensagem inicial no config.json, mantendo as outras opções."""
    with open(CONFIG_FILE, encoding="utf-8-sig") as f:
        dados = json.load(f)
    dados["mensagemInicial"] = inicial
    dados["mensagens"] = frases
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, CONFIG_FILE)


# ---------------------------------------------------------------- HTTP / Kick

class ErroHTTP(Exception):
    def __init__(self, status, texto):
        super().__init__(f"{status}: {texto[:300]}")
        self.status = status


def http_request(method, url, *, json_body=None, form=None, token=None):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            texto = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise ErroHTTP(e.code, e.read().decode("utf-8", "replace")) from None
    return json.loads(texto) if texto else {}


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Kick:
    def __init__(self, env):
        self.env = env
        self.lock = threading.Lock()
        self.tokens = None
        if os.path.exists(TOKENS_FILE):
            try:
                with open(TOKENS_FILE, encoding="utf-8") as f:
                    self.tokens = json.load(f)
                if self.tokens.get("expires_at", 0) > 1e11:  # login salvo pela versão antiga (em ms)
                    self.tokens["expires_at"] /= 1000
            except (OSError, ValueError, AttributeError):
                self.tokens = None

    def _salvar(self, data):
        self.tokens = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token"),
            "expires_at": time.time() + float(data.get("expires_in") or 3600),
        }
        with open(TOKENS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.tokens, f, indent=2)

    def esquecer_login(self):
        self.tokens = None
        try:
            os.remove(TOKENS_FILE)
        except OSError:
            pass

    def url_de_login(self):
        verifier = b64url(secrets.token_bytes(32))
        state = b64url(secrets.token_bytes(16))
        challenge = b64url(hashlib.sha256(verifier.encode()).digest())
        params = {
            "client_id": self.env["KICK_CLIENT_ID"],
            "response_type": "code",
            "redirect_uri": self.env["KICK_REDIRECT_URI"],
            "scope": SCOPES,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
        return f"{AUTH_URL}?{urllib.parse.urlencode(params)}", state, verifier

    def trocar_codigo(self, code, verifier):
        self._salvar(http_request("POST", TOKEN_URL, form={
            "grant_type": "authorization_code",
            "client_id": self.env["KICK_CLIENT_ID"],
            "client_secret": self.env["KICK_CLIENT_SECRET"],
            "redirect_uri": self.env["KICK_REDIRECT_URI"],
            "code_verifier": verifier,
            "code": code,
        }))

    def _token(self):
        with self.lock:
            if not self.tokens:
                raise RuntimeError("Não está logado")
            if time.time() > self.tokens["expires_at"] - 120:
                self._salvar(http_request("POST", TOKEN_URL, form={
                    "grant_type": "refresh_token",
                    "refresh_token": self.tokens["refresh_token"],
                    "client_id": self.env["KICK_CLIENT_ID"],
                    "client_secret": self.env["KICK_CLIENT_SECRET"],
                }))
            return self.tokens["access_token"]

    def api(self, method, path, body=None):
        return http_request(method, API + path, json_body=body, token=self._token())

    def usuario(self):
        return (self.api("GET", "/users").get("data") or [{}])[0]

    def canal(self, slug):
        data = self.api("GET", "/channels?slug=" + urllib.parse.quote(slug)).get("data") or []
        if not data:
            raise RuntimeError(f'Canal "{slug}" não encontrado')
        return data[0]

    def enviar(self, broadcaster_id, texto):
        data = self.api("POST", "/chat", {
            "type": "user",
            "broadcaster_user_id": broadcaster_id,
            "content": texto,
        }).get("data") or {}
        return bool(data.get("is_sent"))


# ---------------------------------------------------------------- servidor de login

def servidor_de_callback(redirect_uri, state_esperado, ao_receber_codigo):
    """Sobe um servidor local que só espera a Kick devolver o código de login."""
    alvo = urllib.parse.urlparse(redirect_uri)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            if url.path != alvo.path:
                self.send_response(404)
                self.end_headers()
                return
            q = urllib.parse.parse_qs(url.query)
            code = (q.get("code") or [None])[0]
            ok = bool(code) and (q.get("state") or [None])[0] == state_esperado
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = ("Login concluído! Pode fechar esta aba e voltar ao app."
                   if ok else "Login inválido. Volte ao app e tente de novo.")
            self.wfile.write(
                f"<html><body style='font-family:sans-serif;background:#0b0e0f;color:#e8ecee;"
                f"text-align:center;padding-top:80px'><h2>{msg}</h2></body></html>".encode()
            )
            if ok:
                ao_receber_codigo(code)
                threading.Thread(target=self.server.shutdown, daemon=True).start()

    server = HTTPServer((alvo.hostname or "localhost", alvo.port or 80), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------- interface

class App:
    def __init__(self, root, env, cfg, kick):
        self.root = root
        self.env = env
        self.cfg = cfg
        self.kick = kick
        self.fila = queue.Queue()  # atualizações de interface vindas de outras threads

        self.logado = False
        self.broadcaster_id = None
        self.timer_ativo = True
        self.proximo_envio = None
        self.indice_seq = 0
        self.ultima_aleatoria = -1
        self.ja_iniciou = False
        self.aguardando_inicial = False
        self.tentando_inicial = False
        self.proxima_tentativa_inicial = 0
        self.avisou_offline = False
        self.servidor_login = None
        self.editor = None

        root.title("Kick Chat Timer")
        root.configure(bg=BG)
        escala = root.winfo_fpixels("1i") / 96  # ajusta o tamanho em telas com zoom (125%, 150%…)
        root.geometry(f"{int(560 * escala)}x{int(680 * escala)}")
        root.minsize(int(440 * escala), int(520 * escala))

        self._montar_interface()
        self._processar_fila()
        self._tick()

        if self.kick.tokens:
            self._em_thread(self._iniciar)
        else:
            self.log('Clique em "Entrar com a Kick" para autorizar a conta.')
            self._mostrar_login(True)

    # ---------- montagem

    def _card(self, pai, titulo):
        frame = tk.Frame(pai, bg=CARD, highlightbackground=BORDA, highlightthickness=1, padx=16, pady=14)
        frame.pack(fill="x", pady=(0, 12))
        tk.Label(frame, text=titulo.upper(), bg=CARD, fg=SUAVE,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 8))
        return frame

    def _montar_interface(self):
        corpo = tk.Frame(self.root, bg=BG, padx=16, pady=16)
        corpo.pack(fill="both", expand=True)

        topo = tk.Frame(corpo, bg=BG)
        topo.pack(fill="x", pady=(0, 14))
        esq = tk.Frame(topo, bg=BG)
        esq.pack(side="left")
        tk.Label(esq, text="●  Kick Chat Timer", bg=BG, fg=TEXTO,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w")
        self.lbl_quem = tk.Label(esq, text="Conectando…", bg=BG, fg=SUAVE, font=("Segoe UI", 9))
        self.lbl_quem.pack(anchor="w")
        self.lbl_status = tk.Label(topo, text=" — ", bg=CARD2, fg=SUAVE,
                                   font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.lbl_status.pack(side="right")

        # login
        self.frame_login = self._card(corpo, "Login")
        tk.Label(self.frame_login, text="Autorize a conta da Kick que vai enviar as mensagens.\n"
                                        "O navegador vai abrir só para esse login.",
                 bg=CARD, fg=SUAVE, justify="left").pack(anchor="w", pady=(0, 10))
        self.btn_login = self._botao(self.frame_login, "Entrar com a Kick", self._login, primario=True)
        self.btn_login.pack(anchor="w")

        # painel (timer + botões)
        self.frame_painel = tk.Frame(corpo, bg=BG)

        card_timer = self._card(self.frame_painel, "Timer automático")
        linha = tk.Frame(card_timer, bg=CARD)
        linha.pack(fill="x")
        self.lbl_relogio = tk.Label(linha, text="--:--", bg=CARD, fg=TEXTO, font=("Segoe UI", 34, "bold"))
        self.lbl_relogio.pack(side="left")
        self.btn_timer = self._botao(linha, "Pausar timer", self._alternar_timer)
        self.btn_timer.pack(side="right")
        self.lbl_timer_info = tk.Label(card_timer, text="", bg=CARD, fg=SUAVE, font=("Segoe UI", 9),
                                       justify="left", anchor="w")
        self.lbl_timer_info.pack(fill="x")
        # quebra o texto de acordo com a largura do card
        self.lbl_timer_info.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(e.width - 4, 100)))

        card_msgs = self._card(self.frame_painel, "Enviar agora")
        self.grade = tk.Frame(card_msgs, bg=CARD)
        self.grade.pack(fill="x")
        self.grade.columnconfigure(0, weight=1, uniform="c")
        self.grade.columnconfigure(1, weight=1, uniform="c")
        self.botoes_msg = []
        self._montar_botoes()
        self._botao(card_msgs, "✎  Editar frases", self._abrir_editor).pack(anchor="w", padx=4, pady=(10, 0))

        # histórico
        self.card_log = self._card(corpo, "Histórico")
        self.txt_log = tk.Text(self.card_log, bg=CARD, fg=TEXTO, relief="flat", bd=0, height=8,
                               font=("Segoe UI", 9), wrap="word", highlightthickness=0, cursor="arrow")
        self.txt_log.pack(fill="both", expand=True)
        self.txt_log.tag_configure("hora", foreground=SUAVE)
        self.txt_log.tag_configure("ok", foreground=VERDE)
        self.txt_log.tag_configure("erro", foreground=VERMELHO)
        self.txt_log.configure(state="disabled")
        self.card_log.pack_configure(fill="both", expand=True)

    def _montar_botoes(self):
        for b in self.botoes_msg:
            b.destroy()
        self.botoes_msg = []
        for i, texto in enumerate(self.cfg["mensagens"]):
            b = tk.Button(self.grade, text=texto, command=lambda i=i: self._enviar_botao(i),
                          bg=CARD2, fg=TEXTO, activebackground=BORDA, activeforeground=TEXTO,
                          relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 10),
                          wraplength=220, justify="left", anchor="w", padx=12, pady=12,
                          highlightthickness=1, highlightbackground=BORDA)
            b.grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
            self.botoes_msg.append(b)

    def _abrir_editor(self):
        if self.editor is not None and self.editor.winfo_exists():
            self.editor.lift()
            self.editor.focus_force()
            return
        win = tk.Toplevel(self.root)
        self.editor = win
        win.title("Editar frases")
        win.configure(bg=BG, padx=16, pady=16)
        win.transient(self.root)
        escala = win.winfo_fpixels("1i") / 96
        win.geometry(f"{int(520 * escala)}x{int(480 * escala)}")
        win.minsize(int(380 * escala), int(300 * escala))

        linhas = []  # [(frame, entry)]

        # rodapé (empacotado antes para ficar sempre visível)
        rodape = tk.Frame(win, bg=BG)
        rodape.pack(side="bottom", fill="x", pady=(12, 0))

        estilo_entry = dict(bg=CARD2, fg=TEXTO, insertbackground=TEXTO, relief="flat",
                            font=("Segoe UI", 10), highlightthickness=1,
                            highlightbackground=BORDA, highlightcolor=VERDE)

        tk.Label(win, text="MENSAGEM INICIAL", bg=BG, fg=SUAVE,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(win, text="Enviada uma única vez ao abrir o programa; o contador começa depois dela.\n"
                           "Deixe em branco para não enviar.",
                 bg=BG, fg=SUAVE, justify="left", font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 4))
        entry_inicial = tk.Entry(win, **estilo_entry)
        entry_inicial.insert(0, self.cfg["mensagemInicial"])
        entry_inicial.pack(fill="x", ipady=6, ipadx=6, pady=(0, 14), padx=(0, 6))

        tk.Label(win, text="FRASES DO TIMER E DOS BOTÕES", bg=BG, fg=SUAVE,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(win, text="Edite, adicione ou remova frases. Clique em Salvar para guardar.\n"
                           "Cada frase pode ter até 500 caracteres.",
                 bg=BG, fg=SUAVE, justify="left", font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))

        # lista com rolagem
        area = tk.Frame(win, bg=BG)
        area.pack(fill="both", expand=True)
        canvas = tk.Canvas(area, bg=BG, highlightthickness=0)
        barra = tk.Scrollbar(area, orient="vertical", command=canvas.yview)
        lista = tk.Frame(canvas, bg=BG)
        lista.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        item_janela = canvas.create_window((0, 0), window=lista, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item_janela, width=e.width))
        canvas.configure(yscrollcommand=barra.set)
        canvas.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))

        def remover(item):
            item[0].destroy()
            linhas.remove(item)

        def adicionar(texto=""):
            f = tk.Frame(lista, bg=BG)
            f.pack(fill="x", pady=3, padx=(0, 6))
            e = tk.Entry(f, **estilo_entry)
            e.insert(0, texto)
            item = (f, e)
            tk.Button(f, text="✕", command=lambda: remover(item), bg=CARD2, fg=SUAVE,
                      activebackground="#3a1416", activeforeground=VERMELHO, relief="flat", bd=0,
                      cursor="hand2", font=("Segoe UI", 10, "bold"), padx=10).pack(side="right", fill="y", padx=(6, 0))
            e.pack(side="left", fill="x", expand=True, ipady=6, ipadx=6)
            linhas.append(item)
            return e

        def nova_frase():
            e = adicionar()
            win.update_idletasks()
            canvas.yview_moveto(1)
            e.focus_set()

        def salvar():
            frases = [e.get().strip() for _, e in linhas]
            frases = [f for f in frases if f]
            if not frases:
                messagebox.showwarning("Editar frases", "Deixe pelo menos uma frase.", parent=win)
                return
            inicial = entry_inicial.get().strip()
            longas = [f for f in frases + [inicial] if len(f) > 500]
            if longas:
                messagebox.showwarning("Editar frases",
                                       f'Esta frase passa de 500 caracteres:\n"{longas[0][:60]}…"', parent=win)
                return
            try:
                salvar_mensagens(frases, inicial)
            except OSError as e:
                messagebox.showerror("Editar frases", f"Não foi possível salvar: {e}", parent=win)
                return
            self.cfg["mensagens"] = frases
            self.cfg["mensagemInicial"] = inicial
            self.indice_seq = 0
            self.ultima_aleatoria = -1
            self._montar_botoes()
            self._ajustar_altura()
            self.log(f"Frases salvas ({len(frases)}).", "ok")
            win.destroy()

        for m in self.cfg["mensagens"]:
            adicionar(m)

        self._botao(rodape, "+  Adicionar frase", nova_frase).pack(side="left")
        self._botao(rodape, "Salvar", salvar, primario=True).pack(side="right")
        self._botao(rodape, "Cancelar", win.destroy).pack(side="right", padx=8)
        win.bind("<Escape>", lambda e: win.destroy())

    def _ajustar_altura(self):
        """Aumenta a janela se o conteúdo (ex.: muitas frases) não couber."""
        self.root.update_idletasks()
        precisa = self.root.winfo_reqheight()
        if precisa > self.root.winfo_height():
            altura = min(precisa, self.root.winfo_screenheight() - 80)
            self.root.geometry(f"{self.root.winfo_width()}x{altura}")

    def _botao(self, pai, texto, comando, primario=False):
        return tk.Button(pai, text=texto, command=comando,
                         bg=VERDE if primario else CARD2, fg="#071200" if primario else TEXTO,
                         activebackground="#46d814" if primario else BORDA,
                         activeforeground="#071200" if primario else TEXTO,
                         relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 10, "bold"),
                         padx=14, pady=7)

    def _mostrar_login(self, mostrar):
        if mostrar:
            self.frame_painel.pack_forget()
            self.frame_login.pack(fill="x", pady=(0, 12), before=self.card_log)
        else:
            self.frame_login.pack_forget()
            self.frame_painel.pack(fill="x", before=self.card_log)

    # ---------- threads / fila

    def _em_thread(self, fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    def ui(self, fn, *args):
        """Agenda uma função para rodar na thread da interface."""
        self.fila.put((fn, args))

    def _processar_fila(self):
        try:
            while True:
                fn, args = self.fila.get_nowait()
                try:
                    fn(*args)
                except tk.TclError:
                    pass  # widget já foi removido (ex.: botão de uma frase editada)
        except queue.Empty:
            pass
        self.root.after(100, self._processar_fila)

    def log(self, texto, tipo=""):
        hora = time.strftime("%H:%M:%S")
        print(f"[{hora}] {texto}")

        def escrever():
            self.txt_log.configure(state="normal")
            self.txt_log.insert("1.0", f"{texto}\n", tipo)
            self.txt_log.insert("1.0", f"{hora}   ", "hora")
            self.txt_log.configure(state="disabled")

        if threading.current_thread() is threading.main_thread():
            escrever()
        else:
            self.ui(escrever)

    # ---------- login / início

    def _login(self):
        if self.servidor_login:
            try:
                self.servidor_login.shutdown()
                self.servidor_login.server_close()
            except Exception:
                pass
        url, state, verifier = self.kick.url_de_login()

        def ao_receber(code):
            self._em_thread(self._concluir_login, code, verifier)

        try:
            self.servidor_login = servidor_de_callback(self.env["KICK_REDIRECT_URI"], state, ao_receber)
        except OSError as e:
            messagebox.showerror("Kick Chat Timer",
                                 f"Não foi possível abrir a porta do login ({e}).\n"
                                 "Feche outros programas do bot que estejam abertos.")
            return
        self.log("Abrindo o navegador para o login na Kick…")
        webbrowser.open(url)

    def _concluir_login(self, code, verifier):
        try:
            self.kick.trocar_codigo(code, verifier)
            self._iniciar()
        except Exception as e:
            self.log(f"Erro no login: {e}", "erro")

    def _iniciar(self):
        try:
            nome = self.kick.usuario().get("name", "?")
            canal = self.kick.canal(self.cfg["canal"])
        except ErroHTTP as e:
            if e.status == 401:
                self.kick.esquecer_login()
                self.log("O login expirou. Entre com a Kick de novo.", "erro")
                self.ui(self._mostrar_login, True)
            else:
                self.log(f"Erro ao conectar: {e}", "erro")
            return
        except Exception as e:
            self.log(f"Erro ao conectar: {e}", "erro")
            return

        self.broadcaster_id = canal["broadcaster_user_id"]
        ao_vivo = bool((canal.get("stream") or {}).get("is_live"))

        def aplicar():
            self.logado = True
            self.lbl_quem.configure(text=f"Conta: {nome}  ·  Canal: kick.com/{canal['slug']}")
            self._atualizar_status(ao_vivo)
            self._mostrar_login(False)
            self._ajustar_altura()
            if not self.ja_iniciou:
                self.ja_iniciou = True
                if self.cfg["mensagemInicial"]:
                    # manda a mensagem inicial uma vez; o contador só começa depois dela
                    self.aguardando_inicial = True
                    self.proxima_tentativa_inicial = time.time()
                else:
                    if self.timer_ativo:
                        self._agendar()
                    if self.cfg["enviarAoIniciar"]:
                        self._em_thread(self._envio_do_timer)

        self.ui(aplicar)
        self.log(f"Logado como {nome} — canal {canal['slug']} ({'ao vivo' if ao_vivo else 'offline'}).")

    def _atualizar_status(self, ao_vivo):
        if ao_vivo:
            self.lbl_status.configure(text=" ● AO VIVO ", bg="#3a1416", fg=VERMELHO)
        else:
            self.lbl_status.configure(text=" Offline ", bg=CARD2, fg=SUAVE)

    # ---------- envio

    def _proxima_mensagem(self):
        msgs = self.cfg["mensagens"]
        if self.cfg["aleatoria"] and len(msgs) > 1:
            i = self.ultima_aleatoria
            while i == self.ultima_aleatoria:
                i = random.randrange(len(msgs))
            self.ultima_aleatoria = i
            return msgs[i]
        msg = msgs[self.indice_seq]
        self.indice_seq = (self.indice_seq + 1) % len(msgs)
        return msg

    def _enviar(self, texto, origem):
        try:
            if self.kick.enviar(self.broadcaster_id, texto):
                self.log(f'{origem}: "{texto}"', "ok")
                return True
            self.log(f'{origem}: a Kick não confirmou o envio de "{texto}"', "erro")
        except Exception as e:
            self.log(f"{origem}: erro — {e}", "erro")
        return False

    def _envio_do_timer(self):
        if self.cfg["somenteQuandoAoVivo"]:
            try:
                ao_vivo = bool((self.kick.canal(self.cfg["canal"]).get("stream") or {}).get("is_live"))
                self.ui(self._atualizar_status, ao_vivo)
            except Exception as e:
                self.log(f"Timer: erro ao checar a live — {e}", "erro")
                return
            if not ao_vivo:
                self.log("Timer: canal offline — mensagem não enviada.")
                return
        self._enviar(self._proxima_mensagem(), "Timer")

    def _envio_inicial(self):
        """Tenta enviar a mensagem inicial; se der certo, inicia o contador."""
        texto = self.cfg["mensagemInicial"]
        try:
            if self.cfg["somenteQuandoAoVivo"]:
                try:
                    ao_vivo = bool((self.kick.canal(self.cfg["canal"]).get("stream") or {}).get("is_live"))
                    self.ui(self._atualizar_status, ao_vivo)
                except Exception as e:
                    self.log(f"Inicial: erro ao checar a live — {e}", "erro")
                    return
                if not ao_vivo:
                    if not self.avisou_offline:
                        self.avisou_offline = True
                        self.log(f'Canal offline — "{texto}" será enviada quando a live começar.')
                    return
            if self._enviar(texto, "Inicial"):
                self.ui(self._iniciar_contador)
        finally:
            self.tentando_inicial = False

    def _iniciar_contador(self):
        self.aguardando_inicial = False
        if self.timer_ativo:
            self._agendar()
            self.log(f"Contador iniciado — próxima mensagem em {self.cfg['intervaloMinutos']:g} min.")

    def _enviar_botao(self, i):
        if not self.logado:
            return
        botao = self.botoes_msg[i]
        texto = self.cfg["mensagens"][i]
        botao.configure(state="disabled")

        def trabalho():
            ok = self._enviar(texto, "Botão")
            self.ui(lambda: botao.configure(bg=VERDE_ESCURO if ok else "#3a1416"))
            time.sleep(1.2)
            self.ui(lambda: botao.configure(state="normal", bg=CARD2))

        self._em_thread(trabalho)

    # ---------- timer

    def _agendar(self):
        self.proximo_envio = time.time() + self.cfg["intervaloMinutos"] * 60

    def _alternar_timer(self):
        self.timer_ativo = not self.timer_ativo
        if self.aguardando_inicial:
            # o contador começa sozinho depois que a mensagem inicial for enviada
            self.log("Timer retomado." if self.timer_ativo else "Timer pausado.")
            return
        if self.timer_ativo:
            self._agendar()
            self.log(f"Timer retomado — próxima mensagem em {self.cfg['intervaloMinutos']:g} min.")
        else:
            self.proximo_envio = None
            self.log("Timer pausado.")

    def _tick(self):
        agora = time.time()
        if (self.logado and self.aguardando_inicial and not self.tentando_inicial
                and agora >= self.proxima_tentativa_inicial):
            self.tentando_inicial = True
            self.proxima_tentativa_inicial = agora + 60  # se não der, tenta de novo em 1 min
            self._em_thread(self._envio_inicial)

        if self.logado and self.timer_ativo and self.proximo_envio and agora >= self.proximo_envio:
            self._agendar()  # já agenda o próximo; o envio acontece em paralelo
            self._em_thread(self._envio_do_timer)

        if self.aguardando_inicial:
            self.lbl_relogio.configure(text="Aguardando", fg=SUAVE)
            self.btn_timer.configure(text="Pausar timer" if self.timer_ativo else "Retomar timer")
            inicial = self.cfg["mensagemInicial"]
            if self.avisou_offline:
                info = f'Esperando a live começar para enviar "{inicial}". O contador começa depois dela.'
            else:
                info = f'Enviando "{inicial}". O contador começa depois dela.'
            self.lbl_timer_info.configure(text=info)
        elif self.timer_ativo and self.proximo_envio:
            resta = max(0, int(self.proximo_envio - agora + 0.999))
            self.lbl_relogio.configure(text=f"{resta // 60:02d}:{resta % 60:02d}", fg=TEXTO)
            self.btn_timer.configure(text="Pausar timer")
            ordem = "aleatória" if self.cfg["aleatoria"] else "em sequência"
            info = f"Próxima mensagem {ordem} · a cada {self.cfg['intervaloMinutos']:g} min"
            if self.cfg["somenteQuandoAoVivo"]:
                info += " · só quando ao vivo"
            self.lbl_timer_info.configure(text=info)
        elif not self.timer_ativo:
            self.lbl_relogio.configure(text="Pausado", fg=SUAVE)
            self.btn_timer.configure(text="Retomar timer")
            self.lbl_timer_info.configure(text="O timer não vai enviar mensagens até ser retomado.")
        self.root.after(250, self._tick)


def main():
    if sys.platform == "win32":  # texto nítido no Windows com zoom de tela
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    try:
        env = load_env()
        cfg = load_config()
    except (ValueError, OSError, json.JSONDecodeError) as e:
        root.withdraw()
        messagebox.showerror("Kick Chat Timer", str(e))
        return
    App(root, env, cfg, Kick(env))
    root.mainloop()


if __name__ == "__main__":
    main()
