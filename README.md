# Relatório multicanal de pedidos via API do Bling

Automação em Python que lê os pedidos de venda de todos os canais (loja própria, Mercado Livre, Shopee, Amazon e outros) pela API v3 do Bling e gera, em um comando, um Excel consolidado por canal, data e situação e um dashboard que abre no navegador.

> **Projeto de portfólio com cenário fictício.** Todos os números, pedidos e clientes deste repositório são gerados artificialmente. Nenhum dado real de empresa ou cliente é usado (LGPD).

![Dashboard gerado a partir dos pedidos](docs/print_dashboard.png)

---

## 1. O problema

Toda semana, o resumo de pedidos era montado à mão:

1. exportar os pedidos do Bling;
2. juntar as planilhas de cada canal;
3. consolidar tudo no Excel.

Consequências: horas de trabalho repetitivo por semana, risco de erro de cópia e números que dependem de quem montou a planilha.

## 2. A solução

```mermaid
flowchart LR
    A[Bling API v3] -->|OAuth 2.0<br/>somente leitura| B[Extração<br/>paginação + limite de requisições]
    B --> C[Transformação<br/>canal, data, situação]
    C --> D[Exportação<br/>.xlsx com 2 abas]
    C --> F[Dashboard<br/>.html para o navegador]
    B --> E[Log da execução]
```

Um comando substitui o processo manual:

```bash
python -m bling_report relatorio --ultima-semana
```

Resultado em `output/`: a planilha `relatorio_pedidos_AAAAMMDD_AAAAMMDD.xlsx`, o dashboard `relatorio_pedidos_AAAAMMDD_AAAAMMDD.html` e um log em `logs/`.

### O que o relatório entrega

| Requisito | Como foi atendido |
|---|---|
| RF01 Período informado pelo usuário | `--inicio` e `--fim` (AAAA-MM-DD ou DD/MM/AAAA) ou o atalho `--ultima-semana` (segunda a domingo anteriores) |
| RF02 Todos os pedidos, com paginação | Lê página por página (100 por página, máximo do endpoint) até a última; remove duplicados se um pedido mudar durante a leitura |
| RF03 Por canal: pedidos, faturamento bruto e ticket médio | Tabela 1 da aba Resumo, com participação de cada canal e gráfico |
| RF04 Pedidos por situação | Tabela 2: Em aberto, Atendido, Cancelado e Outras, por canal |
| RF05 Excel com duas abas | `Resumo` e `Pedidos detalhados` |
| RF06 Log por execução | `logs/execucao_AAAAMMDD_HHMMSS.log` com pedidos lidos, páginas, novas tentativas, erros e duração ([exemplo](exemplos/execucao_exemplo.log)) |

Extras que agregam na rotina real:

- **Faturamento por dia e canal** (tabela 3), útil para ler picos como a Black Friday.
- **Resumo com fórmulas**, não valores colados: os números sempre batem com a aba de pedidos e se recalculam se alguém filtrar ou corrigir uma linha.
- **Regra de cancelados editável no próprio Excel** (célula B9 do Resumo: Sim/Não).

![Aba Resumo do Excel](docs/print_resumo.png)

![Aba Pedidos detalhados](docs/print_pedidos_detalhados.png)

Arquivo de exemplo completo: [`exemplos/relatorio_pedidos_exemplo.xlsx`](exemplos/relatorio_pedidos_exemplo.xlsx).

### Dashboard no navegador

Cada execução também grava um `.html` autocontido: os pedidos vão embutidos na página, então ele abre com dois cliques, sem servidor e sem instalar nada. Exemplo: [`exemplos/relatorio_pedidos_exemplo.html`](exemplos/relatorio_pedidos_exemplo.html).

- **Manchete calculada dos dados**, como em editoria de jornal: o canal líder e sua fatia do faturamento.
- **Indicadores** de faturamento, pedidos, ticket médio e cancelamento, com a curva diária de cada um.
- **Faturamento por dia e canal** em barras empilhadas, com detalhe ao passar o mouse. Clicar em um dia filtra a lista de pedidos.
- **Destaques automáticos**: concentração de faturamento, canal com muito pedido e pouco valor, maior taxa de cancelamento e pedidos ainda não atendidos.
- **Filtros por canal e regra de cancelados**, que recalculam a página inteira.
- **Lista de pedidos** com busca, filtro de situação, ordenação, paginação e botão para copiar em CSV.
- **Tema claro e escuro** automáticos e layout para celular.
- **Privacidade**: o arquivo não leva nome, CPF ou CNPJ de clientes. Pode ser enviado para a equipe sem expor dados pessoais.

| Escuro | Celular |
|---|---|
| ![Dashboard no tema escuro](docs/print_dashboard_escuro.png) | ![Dashboard no celular](docs/print_dashboard_celular.png) |

**Diretrizes de interface aplicadas:** [make-interfaces-feel-better](https://github.com/jakubkrehel/make-interfaces-feel-better) (números tabulares, raios concêntricos, sombras no lugar de bordas, área de clique mínima de 40 px, animação de entrada escalonada e troca de ícone com escala, opacidade e desfoque), [better-icons](https://github.com/better-auth/better-icons) (ícones Lucide do acervo Iconify), [superdesign](https://github.com/superdesigndev/superdesign-skill) (página desenhada direto em HTML, no caminho "design with your model") e, nos textos da tela, [anti-ai-slop-writing](https://github.com/jalaalrd/anti-ai-slop-writing), [no-ai-slop](https://github.com/petergyang/no-ai-slop) e [humanizer](https://github.com/blader/humanizer). As cores dos canais vêm de uma paleta testada para daltonismo nos dois temas.

---

## 3. Como rodar

### 3.1 Pré-requisitos

- Python 3.11 ou superior
- Para usar a API real: uma conta do Bling (de teste) com acesso à API e um aplicativo cadastrado

### 3.2 Instalação

```bash
git clone https://github.com/<seu-usuario>/bling-relatorio-pedidos.git
cd bling-relatorio-pedidos
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3.3 Teste sem credenciais (modo demo)

O modo demo simula a API do Bling em memória, inclusive a paginação e um erro 429, e gera o relatório com dados fictícios:

```bash
python -m bling_report relatorio --inicio 2026-11-24 --fim 2026-11-30 --demo --abrir
```

Saída esperada no terminal:

```
619 pedidos lidos em 15 requisições.
Canal                           Pedidos  Faturamento (R$)  Ticket médio (R$)
Mercado Livre                       212         28.983,00             141,38
Loja virtual (site próprio)         132         27.323,32             208,57
...
```

### 3.4 Conectar a uma conta de teste do Bling

1. **Cadastre o aplicativo** no Bling, na Central de Extensões, área de aplicativos.
   - Link de redirecionamento: por exemplo `http://localhost:8765/callback`
   - Escopos: apenas **leitura** de Pedidos de Venda, Canais de Venda e Situações (os nomes podem variar na tela do Bling). Nenhum escopo de escrita é necessário.
2. **Crie o `.env`** a partir do modelo e preencha `BLING_CLIENT_ID`, `BLING_CLIENT_SECRET` e `BLING_REDIRECT_URI`:
   ```bash
   cp .env.example .env
   ```
3. **Autorize o app** (uma vez):
   ```bash
   python -m bling_report auth
   ```
   O navegador abre a tela de autorização. Com redirecionamento para `localhost`, o script captura o retorno sozinho. Se o Bling não aceitar `localhost`, use outro link e rode `python -m bling_report auth --manual` para colar a URL de retorno (rápido: o code expira em cerca de 30 segundos).
4. **Gere o relatório:**
   ```bash
   python -m bling_report relatorio --inicio 2026-11-24 --fim 2026-11-30
   # ou, abrindo o dashboard no navegador ao terminar
   python -m bling_report relatorio --ultima-semana --abrir
   ```
   Use `--sem-dashboard` se quiser só a planilha.

O access token é renovado automaticamente. O refresh token vale 30 dias: se a automação ficar mais de 30 dias sem rodar, repita o passo 3.

### 3.5 Agendar toda segunda-feira (opcional)

Linux/macOS (`crontab -e`), às 7h:

```
0 7 * * 1 cd /caminho/bling-relatorio-pedidos && .venv/bin/python -m bling_report relatorio --ultima-semana
```

No Windows, use o Agendador de Tarefas com o mesmo comando.

---

## 4. Decisões técnicas

| Tema | Decisão |
|---|---|
| Autenticação | OAuth 2.0 (authorization code). `client_id:client_secret` em HTTP Basic, como o Bling exige. Tokens no modelo JWT. Renovação antes de expirar e também ao receber 401 (uma única vez, sem loop). |
| Credenciais | Só no `.env`, que entrou no `.gitignore` no **primeiro commit**, antes de qualquer código. O log mascara qualquer token. |
| Limite da API | O Bling permite 3 requisições por segundo e 120.000 por dia. O cliente espaça as chamadas em 0,4 s (2,5 req/s) para manter margem, porque estourar o limite repetidamente pode bloquear o IP. |
| Erro 429 e 5xx | Até 5 novas tentativas, respeitando o header `Retry-After` quando existe; senão espera 1, 2, 4, 8 e 16 s. |
| Somente leitura | O cliente HTTP só expõe GET. Não há código capaz de alterar dados no Bling. |
| Falha no meio | Se a extração de pedidos falhar, **nenhum relatório é gerado**. Um Excel com metade dos pedidos é pior que nenhum, porque parece correto. Falhas secundárias (nomes de canais ou situações) usam valores padrão e ficam registradas como aviso. |
| Dados pessoais | Do contato, só o nome vai para o Excel. CPF/CNPJ e demais dados não são exportados (minimização, LGPD). |
| Situações personalizadas | Classificadas pela situação padrão da qual herdam (`idHerdado`). Ex.: "Enviado à transportadora" herda de Atendido. |

### Regras de negócio do faturamento

- **Faturamento bruto** = soma do valor total dos pedidos (produtos + frete + outras despesas, menos descontos). Não desconta taxas e comissões dos marketplaces.
- **Cancelados** ficam fora do faturamento e do ticket médio. Para incluir: `INCLUIR_CANCELADOS_NO_FATURAMENTO=true` no `.env` ou "Sim" na célula B9 do Excel.
- **Ticket médio** = faturamento bruto ÷ pedidos faturados do canal.
- **Período** filtrado pela data do pedido.
- **Pedidos sem canal** (lançados direto no Bling) aparecem como "Venda direta (sem canal)".

---

## 5. Estrutura do projeto

```
bling_report/
├── auth.py            # OAuth 2.0: autorização, troca do code, renovação, tokens no .env
├── client.py          # HTTP somente leitura: limite de requisições, retry 429/5xx, 401
├── extract.py         # pedidos (paginados), canais de venda e situações
├── transform.py       # normalização e consolidação por canal, data e situação
├── export.py          # Excel com as abas Resumo e Pedidos detalhados
├── dashboard.py       # dashboard .html autocontido (dados embutidos, sem dados pessoais)
├── templates/
│   └── dashboard.html # página do dashboard: HTML, CSS e JavaScript sem dependências
├── logging_setup.py   # um log por execução, com tokens mascarados
├── demo.py            # API do Bling fictícia para demonstração e testes
└── cli.py             # comandos "auth" e "relatorio"
tests/                 # 25 testes automatizados (pytest)
exemplos/              # relatório e log de exemplo, gerados com dados fictícios
docs/                  # prints usados neste README
.env.example           # nomes das variáveis, sem valores
```

## 6. Testes

```bash
pip install -r requirements-dev.txt
pytest
```

Cobrem: paginação, espera entre chamadas, retry em 429 (com e sem `Retry-After`), limite de tentativas, renovação de token em 401 sem loop, renovação por expiração com gravação no `.env`, autenticação Basic, validação do `state` do OAuth, regras de faturamento e cancelados, classificação de situações herdadas, abas do Excel, dashboard sem dados pessoais e protegido contra injeção de HTML, e o pipeline completo em modo demo.

## 7. Limitações conhecidas e próximos passos

- **Validação em conta real.** O cliente segue a documentação pública da API v3, mas o projeto foi validado com a API simulada. Antes de usar em produção, rode uma semana em conta de teste e compare o total com o Bling.
- **Faturamento bruto, não líquido.** Taxas de marketplace, frete pago pelo vendedor e devoluções não entram. Margem por canal é a evolução com maior impacto na decisão.
- **Data do pedido.** Pedidos alterados depois do período (ex.: cancelados na semana seguinte) mudam o número se o relatório for gerado de novo. Para fechamento contábil, considere gravar o arquivo de cada semana.
- **Dashboard sem comparação de períodos.** Ele mostra uma semana por vez. Comparar com a semana anterior exige gravar o histórico de cada execução, o próximo passo natural.
- **Volume.** O dashboard embute todos os pedidos no arquivo. Até algumas dezenas de milhares de pedidos ele abre bem; acima disso, vale publicar os dados em Power BI ou Looker Studio.

## Licença

MIT
