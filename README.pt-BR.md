<p align="center">
  <img src="assets/banner.svg" alt="social-listen: o que as pessoas realmente dizem em mais de 20 redes, fóruns, sites de avaliação e na web, para qualquer agente de IA. Sem chaves de API." width="100%">
</p>

<p align="center">
  <a href="https://github.com/TiagoBotelhoSantos/social-listen/actions/workflows/ci.yml"><img src="https://github.com/TiagoBotelhoSantos/social-listen/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="Licença MIT"></a>
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-D97757.svg" alt="Plugin do Claude Code">
  <a href="README.md"><img src="https://img.shields.io/badge/README-English-blue.svg" alt="README in English"></a>
</p>

<p align="center">
  <b>Pergunte ao Claude o que as pessoas pensam. Receba posts reais, seus comentários e o que é dito nos vídeos, num arquivo que dá para conferir.</b>
</p>

---

A API do Reddit agora exige uma aprovação que apps novos raramente conseguem, o X cobra pela busca, Instagram e Facebook escondem quase tudo de quem não está logado e a API de pesquisa do TikTok só atende acadêmicos aprovados em poucas regiões. Por isso, quando você pergunta a uma IA *"o que as mulheres estão dizendo sobre a perimenopausa?"*, ela responde a partir de blogs e notas de imprensa, não das próprias pessoas.

O **social-listen** devolve a conversa ao seu agente de IA, de **22 fontes** num comando só. Vem como plugin do Claude Code, e a mesma linha de comando funciona com qualquer agente que rode comandos no terminal, como Codex, Cursor ou Gemini CLI ([como](#sem-o-claude-code)), ou sozinha:

| Redes e vídeo | Comunidades e perguntas | Avaliações e reclamações | Web |
|---|---|---|---|
| Reddit · TikTok · YouTube · X · Instagram · Threads · Páginas do Facebook · Bluesky · Mastodon · Telegram · Kwai | Lemmy · Hacker News · Stack Exchange · qualquer fórum (Discourse, phpBB, XenForo, vBulletin, Invision, Flarum, Mumsnet) | Google Play · App Store · Trustpilot · Reclame Aqui | Busca na web com o texto dos artigos e os comentários dos blogs · Notícias (Google Notícias e Bing Notícias) · RSS, blogs e podcasts |

Roda no seu computador, **não precisa de conta nem de chave de API** em nenhuma delas, não custa nada, transcreve vídeos e podcasts na sua máquina e guarda tudo num arquivo JSONL com os mesmos campos em toda fonte, para que cada conclusão possa ser rastreada até o que alguém de fato escreveu.

<p align="center">
  <img src="assets/demo.png" alt="Claude Code respondendo sobre névoa mental na perimenopausa com contagens coletadas pelo social-listen" width="92%">
</p>

## Instalação

**É preciso ter** o [Claude Code](https://claude.com/claude-code), o [uv](https://docs.astral.sh/uv/) (ele também instala o Python) e cerca de 1 GB livre. Testado no macOS; no Linux deve funcionar.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Depois, no Claude Code:

```
/plugin marketplace add TiagoBotelhoSantos/social-listen
/plugin install social-listen@social-listen
```

Reinicie o Claude Code e pergunte em linguagem natural:

> O que as mulheres brasileiras estão dizendo sobre menopausa? Procure em tudo.

Na primeira vez o Claude instala o resto (pacotes Python e o navegador Camoufox, cerca de 700 MB, alguns minutos) e avisa quando terminar. Os dados ficam em `social-listen-data/`, na pasta onde o Claude Code foi aberto.

**Opcional: transcrição de vídeos sem legenda e de podcasts** (Reels, Kwai, alguns TikToks e vídeos do YouTube), feita na sua máquina com whisper.cpp. O modelo tem 1,6 GB.

```bash
brew install ffmpeg whisper-cpp            # Linux: apt install ffmpeg e compile o whisper.cpp pelo README dele
mkdir -p ~/.social-listen/models
curl -L -o ~/.social-listen/models/ggml-large-v3-turbo.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
```

### Sem o Claude Code

A linha de comando funciona sozinha, e qualquer agente que rode comandos no terminal (Codex, Cursor, Gemini CLI) pode usá-la:

```bash
git clone https://github.com/TiagoBotelhoSantos/social-listen
social-listen/scripts/social-listen doctor     # a primeira vez instala, depois lista o que está pronto
```

Aponte o agente para [`skills/social-listen/SKILL.md`](skills/social-listen/SKILL.md) (como skill, onde o agente aceita, ou pelo `AGENTS.md` / `GEMINI.md`): ali está qual comando rodar para cada pergunta e como analisar o arquivo. A coleta não usa IA nenhuma; a análise é feita pelo modelo que ler o arquivo.

## O que dá para obter

Medido em 7 de dezembro de 2026, numa conexão residencial, sem login. As contagens vêm de uma rodada ao vivo cada, para mostrar a profundidade, não o limite.

| Fonte | Como acha | O que vem | Medido |
|---|---|---|---|
| **Reddit** | Busca do próprio Reddit, ou histórico de um subreddit por data | Post e todos os comentários ainda no ar, com nota, data e árvore de respostas | 53 de 53 comentários de uma discussão |
| **TikTok** | Busca ou hashtag | Legenda, números, transcrição, comentários com curtidas | 321 comentários de um vídeo |
| **YouTube** | Busca, canal, Shorts | Título, descrição, números, transcrição completa, comentários com respostas | 3 vídeos: 300 comentários |
| **X** | Busca na web, perfil, link do post | Post, números, o fio do autor, respostas visíveis | 252 posts achados para um termo; cerca de 3 respostas por post sem login |
| **Instagram** | Busca na web, últimos posts de um perfil | Legenda, curtidas, transcrição de Reels, comentários de primeiro nível | 187 de 311 comentários de um post (respostas pedem login) |
| **Threads** | Busca na web, perfil | Post com as respostas que a página traz | 8 de 8 em fios pequenos, 20 a 49 nos grandes |
| **Facebook** | Páginas públicas | Últimos posts com os primeiros comentários | 11 posts e 105 comentários de uma Página |
| **Bluesky** | Busca completa, por idioma | Post com árvore de respostas | 727 registros para um termo |
| **Mastodon** | Hashtags em 11 instâncias | Post com respostas | 150 posts e 71 respostas |
| **Lemmy** | Busca em 6 instâncias | Post com todos os comentários | 60 posts e 938 comentários |
| **Telegram** | Canais públicos achados por palavra (índice Lyzem e busca na web) | Posts que citam o termo, comentários quando o canal tem | 60 posts e 65 comentários em português; 10 posts em inglês |
| **Kwai** | Busca do próprio site | Legenda, números, fala do vídeo | 150 vídeos para um termo; comentários pedem login |
| **Hacker News** | Busca do Algolia | História com toda a árvore de comentários | 3 histórias, 600 comentários |
| **Stack Exchange** | Qualquer um dos 180 sites | Pergunta, respostas e comentários | 36 registros de dois sites |
| **Fóruns** | Busca na web por discussões, ou dentro de fóruns dados; páginas de lista levam às discussões | Todos os posts da discussão, em várias páginas | "perimenopause": 6 discussões, 115 respostas; Discourse, Flarum, phpBB, XenForo, Invision e Mumsnet lidos ao vivo |
| **Lojas de apps** | Nome do app, pacote ou link | Avaliação, estrelas, data, votos de útil, resposta do desenvolvedor | 300 avaliações por loja de um app |
| **Trustpilot** | Domínio da empresa | Avaliação, estrelas, data | 60 avaliações de uma empresa |
| **Reclame Aqui** | Nome da empresa | Reclamação, resposta da empresa, nota do consumidor | 20 reclamações com 21 respostas |
| **Web** | DuckDuckGo, Startpage e Google em cadeia, por idioma, site ou data; relatos de pessoas primeiro | Texto do artigo, autor, data e comentários do blog | "menopausa calorão": 4 páginas com relato ou com 39 comentários de pacientes, no lugar de páginas institucionais; `--all-pages` traz tudo |
| **Notícias** | Google Notícias e Bing Notícias | Texto completo da matéria | 16 matérias |
| **RSS, blogs, podcasts** | Qualquer feed ou site, ou um blog inteiro pelo sitemap | Texto completo; episódios transcritos | Um episódio de 20 minutos: 1.930 palavras |

Todos os registros têm os mesmos campos em qualquer fonte, com a data em UTC (ou só o dia, quando a fonte não mostra a hora; "ontem 16:33" e "há 2 dias" são convertidos), o termo pesquisado em `query` e o idioma em duas letras (da fonte, ou detectado no texto quando o detector tem certeza). Os nomes de usuário viram um código (`anon-…`) feito com um segredo guardado na sua máquina: a mesma pessoa tem sempre o mesmo código, dá para contar pessoas distintas, mas o código não se desfaz testando uma lista de nomes. Isso vale também para o nome de usuário dentro dos links e identificadores, para as menções `@nome` e `u/nome` no texto e para nomes de canal; a menção ao que foi pesquisado continua legível (`@nubank` numa busca por Nubank). E-mails saem de todo texto, e CPF e telefone saem das reclamações e avaliações. Não são alterados os nomes escritos sem @ e o campo `community` (o subreddit, hashtag, perfil, fórum, app ou empresa pedido). Link com nome de usuário codificado não abre mais: `--keep-authors` mantém os nomes e os links, `--drop-authors` tira até o código.

**Um arquivo, várias coletas.** `--out` acrescenta ao arquivo, e o que ele já tem (mesma fonte, tipo e código) não se grava de novo: rodar outra vez só traz o que é novo. Cada coleta fica registrada ao lado, em `<arquivo>.runs.json`: comando, versão, opções, quantos registros cada fonte deu ou por que falhou, e o que ficou de fora. É o que a seção de método de uma pesquisa pede, e mostra que fonte veio magra. Para cobrir sinônimos ou grafias, rode cada termo no mesmo arquivo: o que se repete fica uma vez, e o `query` de cada registro diz que termo o achou.

**O que sai da sua máquina:** as visitas aos sites de onde você coleta e às páginas lidas com `read`; os termos de busca, para os buscadores e fontes escolhidos; nomes de subreddit, palavras do título, datas e códigos de discussão enviados ao Arctic Shift (arquivo público do Reddit); uma consulta de IP público que o Camoufox faz para acertar o fuso horário do navegador; e, só na primeira execução, downloads do PyPI, do GitHub (o navegador) e do Hugging Face (o modelo opcional do Whisper). Os dados coletados ficam só no seu disco.

## Comandos

O Claude roda por você. Para rodar à mão, clone o repositório e chame `./scripts/social-listen`:

```bash
social-listen topic "menopausa" --lang pt --locale pt-BR   # todas as fontes, um arquivo
social-listen topic "menopausa" --platforms youtube,kwai,reclameaqui,forums --lang pt
social-listen reddit "brain fog" --sub Menopause --threads 20
social-listen tiktok "menopausa" --tag --videos 20 --comments 300 --locale pt-BR
social-listen youtube "menopausa calorão" --limit 5 --comments 300
social-listen x "menopausa" --limit 30
social-listen instagram --search "menopausa" --posts 10 --comments 100
social-listen kwai "menopausa"
social-listen telegram "menopausa"
social-listen reviews "nubank" --country br --lang pt
social-listen reclameaqui "nubank"
social-listen news "menopausa" --lang pt
social-listen web "menopausa calorão" --lang pt --since m
social-listen topic "magalu" --lang pt --after 2026-11-01 --exclude "vaga,emprego"
social-listen export social-listen-data/*.jsonl  # cópia em CSV para planilha
social-listen feeds https://algumblog.com.br
social-listen read https://exemplo.com/pagina   # qualquer página que bloqueia leitores comuns
social-listen doctor                             # o que está instalado
```

Toda fonte tem o próprio comando, com termo de busca, `--urls` para links específicos e, quando existe, `--account` para um perfil, canal ou página; mais `--limit`, `--comments` e `--lang`. Todo comando que coleta aceita `--after` e `--before AAAA-MM-DD` (só o que foi publicado no período, comentários pela própria data), `--exclude "palavra,palavra"` (tira itens e discussões com essas palavras, para nomes que significam várias coisas) e `--out` (conferido antes de começar). Comando que não coleta nada sai com código 1 e diz por quê. A primeira pergunta que lê todas as fontes leva de 10 a 40 minutos; com poucas fontes, alguns minutos. A lista completa está no [README em inglês](README.md#commands).

**Login opcional (X e Instagram).** Tudo acima funciona sem login. Sem login, o X mostra cerca de 3 respostas por post e não tem busca própria, e o Instagram mostra os comentários mas não as respostas a eles. Para ter isso, rode `social-listen login x` ou `social-listen login instagram`: abre uma janela, você entra à mão e fecha. Use uma **conta secundária**; leitura automatizada pode bloquear a conta.

## Uso responsável

A ferramenta lê páginas públicas com um navegador feito para não ser detectado como robô. Coleta automatizada vai contra os termos de uso da maioria desses sites, e eles podem bloquear sua rede ou conta. Você é responsável pelo uso. Use para leitura, pesquisa e análise:

- Mantenha os nomes de usuário codificados (o padrão) e cite sem nome de usuário. Parafraseie quando a citação puder ser buscada de volta até a pessoa, sobretudo em comunidades pequenas e temas sensíveis.
- Dados de saúde e de vida sexual são dados pessoais sensíveis pela LGPD e pelo GDPR. Guarde os arquivos de forma privada e apague ao fim do projeto.
- Não republique posts como base de dados, não venda os dados e não use para identificar, perfilar ou contatar pessoas.
- Pesquisa acadêmica: veja se o projeto se qualifica para os programas oficiais ([Meta Content Library](https://transparency.meta.com/researchtools/meta-content-library), [TikTok Research API](https://developers.tiktok.com/products/research-api), [Reddit for Researchers](https://support.reddithelp.com/hc/articles/49381918834964-Reddit-for-Researchers-Program)) e siga o comitê de ética.

## Limitações

- Testado no macOS. Linux deve funcionar, sem teste ainda; Windows não é suportado.
- As plataformas mudam as páginas e a coleta pode quebrar de vez em quando; abra uma [issue](https://github.com/TiagoBotelhoSantos/social-listen/issues/new?template=platform-broke.yml).
- Sem login: o X traz cerca de 3 respostas por post, o Instagram não traz respostas a comentários, o Facebook só lê Páginas públicas com os primeiros comentários e o Kwai não entrega comentários. Grupos do Facebook ficam fora.
- O resultado da busca é o que cada plataforma ou buscador escolhe mostrar, não uma amostra aleatória do que as pessoas pensam.

Como funciona, solução de problemas e comparação com as alternativas estão no [README em inglês](README.md).

## Licença

[MIT](LICENSE). Sem afiliação com nenhum dos sites lidos nem com a Anthropic.
