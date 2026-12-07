<p align="center">
  <img src="assets/banner.svg" alt="social-listen: o que as pessoas realmente dizem no Reddit, TikTok e Instagram, coletado e analisado pelo Claude Code. Sem chaves de API." width="100%">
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

A API do Reddit agora exige uma aprovação que apps novos raramente conseguem, o Instagram esconde os comentários de quem não está logado e a API de pesquisa do TikTok só atende acadêmicos aprovados em poucas regiões. Por isso, quando você pergunta a uma IA *"o que as mulheres estão dizendo sobre a perimenopausa?"*, ela responde a partir de blogs e notas de imprensa, não das próprias pessoas.

O **social-listen** devolve a conversa ao Claude Code: discussões do Reddit com seus comentários, vídeos do TikTok com comentários e transcrição, posts e Reels do Instagram. Roda no seu computador, não precisa de conta nem chave de API para Reddit e TikTok, não custa nada e guarda tudo num arquivo JSONL, para que cada conclusão possa ser rastreada até o que alguém de fato escreveu.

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

> O que as mulheres brasileiras estão dizendo sobre menopausa no TikTok e no Reddit?

Na primeira vez o Claude instala o resto (pacotes Python e o navegador Camoufox, cerca de 700 MB, alguns minutos) e avisa quando terminar. Os dados ficam em `social-listen-data/`, na pasta onde o Claude Code foi aberto.

**Opcional: transcrição de vídeos sem legenda** (Reels e alguns TikToks), feita na sua máquina com whisper.cpp. O modelo tem 1,6 GB.

```bash
brew install ffmpeg whisper-cpp            # Linux: apt install ffmpeg e compile o whisper.cpp pelo README dele
mkdir -p ~/.social-listen/models
curl -L -o ~/.social-listen/models/ggml-large-v3-turbo.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
```

## O que dá para obter

Medido em dezembro de 2026, numa conexão residencial, sem login:

| Plataforma | Descoberta | Por item | Profundidade |
|---|---|---|---|
| **Reddit** | Busca do próprio Reddit, ou histórico de um subreddit por data | Post, todos os comentários ainda no ar, com nota, data e árvore de respostas | 53 de 53 comentários de uma discussão num teste |
| **TikTok** | Busca ou página de hashtag | Legenda, visualizações, curtidas, compartilhamentos, transcrição, comentários com curtidas | 321 comentários lidos de um vídeo |
| **Instagram** | Perfil (sem login); hashtag (com login) | Legenda, curtidas, número de comentários, transcrição de Reels; comentários com login (`--comments N`) | Últimos 12 posts de um perfil sem login |

Todos os registros têm os mesmos campos em qualquer plataforma. Os nomes de usuário viram um código (`anon-…`) feito com um segredo guardado na sua máquina: a mesma pessoa tem sempre o mesmo código, dá para contar pessoas distintas, mas o código não se desfaz testando uma lista de nomes. Isso vale também para o `@usuário` dentro dos links. Não são alterados o texto dos posts, que pode citar nomes, e o campo `community` (o subreddit, hashtag ou perfil pedido). `--keep-authors` mantém os nomes.

**O que sai da sua máquina:** as visitas a Reddit, TikTok, Instagram e às páginas lidas com `read`; nomes de subreddit, palavras do título, datas e códigos de discussão enviados ao Arctic Shift (arquivo público do Reddit); uma consulta de IP público que o Camoufox faz para acertar o fuso horário do navegador; e, só na primeira execução, downloads do PyPI, do GitHub (o navegador) e do Hugging Face (o modelo opcional do Whisper). Os dados coletados ficam só no seu disco.

## Comandos

O Claude roda por você. Para rodar à mão, clone o repositório e chame `./scripts/social-listen`:

```bash
social-listen topic "menopausa" --subreddits brasil,desabafos --tiktok-tag menopausa --locale pt-BR
social-listen reddit "brain fog" --sub Menopause --threads 20
social-listen reddit-archive AskWomen --term dating --after 2026-01-01 --limit 300
social-listen tiktok "menopausa" --tag --videos 20 --comments 300 --locale pt-BR
social-listen instagram natgeo --posts 12
social-listen reddit-thread https://www.reddit.com/r/Perimenopause/comments/1nw2kpy/
social-listen tiktok --urls https://www.tiktok.com/@usuario/video/123
social-listen read https://exemplo.com/pagina   # qualquer página que bloqueia leitores comuns
social-listen instagram-login      # uma vez, à mão, com conta secundária
social-listen doctor               # o que está instalado
```

Comentários e hashtags do Instagram só aparecem para contas logadas: rode `social-listen instagram-login`, faça login à mão, feche a janela e acrescente `--comments N` ao comando `instagram`. Use uma **conta secundária**; leitura automatizada pode bloquear a conta.

## Uso responsável

A ferramenta lê páginas públicas com um navegador feito para não ser detectado como robô. Coleta automatizada vai contra os termos de uso de Reddit, TikTok e Instagram, e as plataformas podem bloquear sua rede ou conta. Você é responsável pelo uso. Use para leitura, pesquisa e análise:

- Mantenha os nomes de usuário codificados (o padrão) e cite sem nome de usuário.
- Dados de saúde e de vida sexual são dados pessoais sensíveis pela LGPD e pelo GDPR. Guarde os arquivos de forma privada e apague ao fim do projeto.
- Não republique posts como base de dados, não venda os dados e não use para identificar, perfilar ou contatar pessoas.
- Pesquisa acadêmica: veja se o projeto se qualifica para os programas oficiais ([Meta Content Library](https://transparency.meta.com/researchtools/meta-content-library), [TikTok Research API](https://developers.tiktok.com/products/research-api), [Reddit for Researchers](https://support.reddithelp.com/hc/articles/49381918834964-Reddit-for-Researchers-Program)) e siga o comitê de ética.

## Limitações

- Testado no macOS. Linux deve funcionar, sem teste ainda; Windows não é suportado.
- As plataformas mudam as páginas e a coleta pode quebrar de vez em quando; abra uma [issue](https://github.com/TiagoBotelhoSantos/social-listen/issues/new?template=platform-broke.yml).
- O resultado da busca é o que cada plataforma escolhe mostrar, não uma amostra aleatória do que as pessoas pensam.

Como funciona, solução de problemas e comparação com as alternativas estão no [README em inglês](README.md).

## Licença

[MIT](LICENSE). Sem afiliação com Reddit, TikTok, Meta, Instagram ou Anthropic.
