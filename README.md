# Kick Chat Timer

App de desktop que envia mensagens pré-prontas no chat de uma live da Kick:

- **Timer automático**: uma mensagem (aleatória ou em sequência) a cada X minutos (padrão: 20), com botão de pausar/retomar.
- **Botões**: um para cada mensagem. Clicar envia na hora, **sem alterar o timer**.
- **Histórico** de tudo que foi enviado.

Usa a **API oficial da Kick**. Feito em Python + tkinter, sem instalar nada extra.

## 1. Baixe o app

**Jeito mais fácil (Windows, sem instalar nada):** vá em [Releases](https://github.com/yuriifreire/kick-chat-timer/releases/latest), baixe o **`KickChatTimer-windows.zip`** e extraia numa pasta. O app é o `KickChatTimer.exe`.

> Como o .exe não é assinado digitalmente, o Windows pode mostrar "O Windows protegeu o computador". Clique em **Mais informações → Executar assim mesmo**.

**Pelo código-fonte (qualquer sistema):** instale o Python em https://www.python.org/downloads/ (no Windows, marque **"Add python.exe to PATH"**) e baixe o repositório em **Code → Download ZIP**.

## 2. Crie um app na Kick (uma vez só)

1. Acesse https://kick.com/settings/developer e crie um app.
2. Em **Redirect URL**, digite: `http://localhost:3000/callback` (não precisa abrir esse endereço, só digitar).
3. Em **Escopos solicitados**, marque só:
   - Ler informações do usuário
   - Ler informações do canal
   - Escrever no feed do Chat
4. Salve e copie o **Client ID** e o **Client Secret**.

## 3. Configure

1. Renomeie `.env.example` para `.env` e cole o Client ID e o Client Secret.
2. Edite `config.json`:

| Campo | O que faz |
|---|---|
| `canal` | Nome do canal (como aparece na URL: `kick.com/<canal>`) |
| `intervaloMinutos` | Intervalo entre mensagens do timer (20) |
| `ordem` | `"sequencial"` ou `"aleatória"` |
| `somenteQuandoAoVivo` | `true` = o timer só envia se o canal estiver ao vivo |
| `mensagemInicial` | Mensagem enviada **uma única vez** ao abrir o programa (ex.: `"Salve"`). O contador só começa depois dela. Se `somenteQuandoAoVivo` for `true` e o canal estiver offline, ela espera a live começar. Deixe `""` para desativar. |
| `enviarAoIniciar` | Só vale quando não há `mensagemInicial`: `true` = o timer já manda uma das frases ao conectar |
| `mensagens` | Lista de mensagens (máx. 500 caracteres cada). Cada uma vira um botão. |

As frases também podem ser editadas direto no app: clique em **✎ Editar frases** para alterar, adicionar ou remover frases e depois em **Salvar**. As mudanças ficam gravadas no `config.json` e continuam lá quando você fechar e abrir o app de novo.

## 4. Abra

- **Versão .exe:** dois cliques em **`KickChatTimer.exe`**.
- **Pelo código-fonte:** dois cliques em **`Abrir Kick Chat Timer.bat`** (ou rode `python kick_timer.py`).

O `.env` e o `config.json` precisam ficar na mesma pasta do app.

Na primeira vez, clique em **Entrar com a Kick**: o navegador abre só para você autorizar a conta que vai enviar as mensagens. Depois disso o login fica salvo em `tokens.json` e o app conecta sozinho.

**Nunca compartilhe** o `.env` nem o `tokens.json`.

## Observações

- A conta precisa poder falar no chat (alguns canais exigem follow, e-mail verificado ou têm modo só seguidores).
- Use com moderação, de preferência no seu próprio canal ou com autorização do streamer — mensagens repetidas em canais alheios podem ser vistas como spam e levar a ban.

## Privacidade

O Kick Chat Timer não coleta nem envia dados para o autor ou para terceiros. Ele só se comunica com a **Kick** (`id.kick.com` e `api.kick.com`), e apenas para fazer o que você pede: entrar na sua conta, consultar o canal e enviar as mensagens. O login e as configurações ficam somente no seu computador (`.env`, `tokens.json` e `config.json`). O uso da Kick segue a [política de privacidade da Kick](https://kick.com/privacy-policy).

> This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

## Code signing policy (Política de assinatura de código)

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)

- Committers and reviewers: [yuriifreire](https://github.com/yuriifreire)
- Approvers: [yuriifreire](https://github.com/yuriifreire)

Os executáveis são gerados automaticamente pelo GitHub Actions a partir do código deste repositório ([workflow](.github/workflows/build.yml)) e cada release assinada é aprovada manualmente.

## Licença

Copyright (C) 2026 Yuri Freire

Este programa é software livre, distribuído sob a **GNU General Public License v3.0** (GPL-3.0). Você pode usar, estudar, modificar e redistribuir, desde que versões modificadas distribuídas também sejam publicadas sob a GPL-3.0 com o código-fonte. Veja o arquivo [LICENSE](LICENSE) para o texto completo.

O programa é fornecido "como está", sem nenhuma garantia.
