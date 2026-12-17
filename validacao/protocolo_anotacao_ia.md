# Protocolo R11.2 — Anotação humana assistida por IA (Perspecta)

> **Estado atual (declarado):** a estrutura R11.2 está preparada
> (planilhas das duas avaliadoras em branco, mecanismo de sugestão da IA,
> verificações e estrutura de métricas). **Nenhuma sugestão de IA foi
> executada neste ambiente** — não há credenciais de API configuradas
> (`PERSPECTA_IA_*` ausentes), nenhum modelo local (Ollama/modelos em cache)
> disponível, e nenhuma chamada externa foi feita. **As duas avaliadoras
> ainda não anotaram**: portanto este trabalho **não** está validado por
> duas pessoas e nenhum Kappa foi calculado. A IA produz apenas sugestões;
> a referência final depende da revisão humana independente e da
> adjudicação documentada.

## 1. Arquivos do protocolo

| Arquivo | Papel | Quem acessa |
|---|---|---|
| `amostra_sentimento.csv` / `amostra_absa.csv` | Amostra R11.1 (342 avaliações), entrada única da IA | IA, avaliadoras |
| `anotacao_ia_sentimento.csv` / `anotacao_ia_absa.csv` | Sugestões da IA (somente cabeçalho enquanto não executada) | Coordenador/pesquisador — **nunca** as avaliadoras |
| `metadados_anotacao_ia.json` | Provedor, modelo, versão, data, parâmetros, versão/hash do prompt, status | Auditoria |
| `anotacao_avaliadora_1_*.csv` | Cópia independente da avaliadora 1 (respostas em branco) | Somente avaliadora 1 |
| `anotacao_avaliadora_2_*.csv` | Cópia independente da avaliadora 2 (respostas em branco) | Somente avaliadora 2 |
| `gabarito_consolidado_*.csv` | Consolidação posterior + adjudicação (vazio até as duas anotarem) | Coordenador |
| `anotacao_ia.py` | Mecanismo de sugestão (provedor configurável ou importação JSON) | Coordenador |
| `preparar_planilhas_r112.py` | (Re)gera as cópias em branco; aborta se houver respostas | Coordenador |
| `verificar_r112.py` | Controle de qualidade automatizado (QC) | Todos/auditoria |
| `metricas_r112.py` | Estrutura de métricas futuras (recusa planilhas vazias) | Coordenador |
| `previsoes_*_sistema.csv` | Previsões do Perspecta — **nunca** entrada da IA nem das avaliadoras | Análise posterior apenas |

## 2. Mecanismo de anotação assistida por IA

1. **Entrada única e cega:** o prompt de cada avaliação contém somente
   `id_humano`, `produto_ref`, o texto da avaliação e a lista de aspectos
   canônicos do produto (de `ASPECTOS_POR_PRODUTO` em
   `processamento/extracao_aspectos.py`, reutilizados sem criar catálogo
   novo). A nota em estrelas não é enviada nem inferível; as previsões do
   sistema não são consultadas (verificado por construção em
   `anotacao_ia.carregar_amostra()` e registrado em
   `arquivos_nao_consultados` dos metadados). O `estrato`
   (representativa/complementar) só etiqueta a saída, para análise
   separada posterior — nunca entra no prompt.
2. **Regras aplicadas no prompt (versão `anotacao_ia_r112_v1`):** classes
   POSITIVO/NEGATIVO/NEUTRO/INDETERMINADO do `manual_rotulagem.md`
   (incluindo negação, ironia, contradição, comentários curtos, emojis e a
   distinção NEUTRO × INDETERMINADO); ABSA com trecho literal verbatim,
   sem inventar aspectos, sem atribuir serviço (entrega/vendedor/
   pagamento/embalagem) ao produto, menção sem opinião → neutro, mistos
   como menções separadas, implícitas com justificativa. O manual completo
   continua em `manual_rotulagem.md` — este protocolo não o substitui.
3. **Provedor configurável, sem chamada implícita:** a execução exige as
   variáveis `PERSPECTA_IA_PROVEDOR`, `PERSPECTA_IA_MODELO`,
   `PERSPECTA_IA_API_URL`, `PERSPECTA_IA_API_KEY` (e opcionalmente
   `PERSPECTA_IA_VERSAO_MODELO`, `PERSPECTA_IA_TEMPERATURA`,
   `PERSPECTA_IA_TIMEOUT_S`). Sem elas, `anotacao_ia.py` registra status
   `nao_executado` e **não simula resultado algum**. Implementação apenas
   com a stdlib (`urllib`), para um endpoint em formato compatível com
   chat-completions que retorne JSON — nenhuma dependência foi instalada.
   Alternativa offline: `--from-json arquivo.json` importa anotações
   produzidas externamente no mesmo formato de saída do prompt, passando
   pela mesma validação integral antes de gravar qualquer coisa.
4. **Validação antes de gravar:** classes e polaridades válidas, aspecto
   pertencente ao catálogo do produto daquela avaliação, trecho literal
   presente no texto (comparação após normalização CRLF→LF), justificativa
   obrigatória para menção implícita, confiança em [0,1], os 342 IDs
   exatamente uma vez. Qualquer erro: status `erro_validacao` nos
   metadados, nenhum CSV de sugestões é sobrescrito.
5. **Registro (metadados):** provedor, modelo, versão do modelo (quando o
   provedor a informar), data/hora UTC da execução, parâmetros
   (temperatura, timeout, idioma), versão e hash do prompt+catálogo,
   SHA-256 da amostra de entrada, quantidades por estrato e a lista de
   arquivos não consultados.

### Registro de versões (preencher ao executar)

| Data (UTC) | Provedor | Modelo | Versão do modelo | Versão do prompt | Status |
|---|---|---|---|---|---|
| 2026-12-17 (auditoria R11.2) | — | — | — | `anotacao_ia_r112_v1` | `nao_executado` — sem credenciais/modelo disponível neste ambiente |

## 3. Procedimento independente das duas avaliadoras

1. O coordenador distribui **somente** à avaliadora 1 o par
   `anotacao_avaliadora_1_*.csv` e somente à avaliadora 2 o par
   `anotacao_avaliadora_2_*.csv`, acompanhados do `manual_rotulagem.md`
   (ou de cópia dele). As planilhas já contêm `id_humano`, `produto_ref` e
   `texto_avaliacao`; as avaliadoras preenchem apenas as colunas de
   resposta.
2. **Cegamento mútuo e total:** nenhuma avaliadora recebe as sugestões da
   IA, as previsões do sistema, a nota em estrelas, IDs originais
   (`id_registro`) ou as respostas da outra. As cópias das avaliadoras não
   contêm essas informações verificavelmente (`verificar_r112.py`).
3. **Sentimento:** uma classe por avaliação (POSITIVO, NEGATIVO, NEUTRO,
   INDETERMINADO), `confianca_avaliador` (alta/media/baixa) e observação
   quando houver dúvida — sem usar a nota como atalho.
4. **ABSA:** uma linha por menção (duplicar a linha do `id_humano`);
   `id_mencao_humana` = `<id_humano>-M01`, `-M02`, …; `aspecto_canonico`
   somente do catálogo do produto; `trecho` copiado literalmente;
   polaridade e tipo conforme o manual; justificativa obrigatória para
   implícitas, neutras com evidência e mistas. **Revisão explícita:**
   preencher `revisao_absa_concluida` = `sim` em (ao menos) uma linha de
   cada avaliação ao concluir sua revisão ABSA. Avaliação revisada **sem**
   nenhuma menção: manter a linha-modelo com os campos de menção em
   branco e `revisao_absa_concluida = sim` — é assim, e só assim, que se
   registra "revisado, nenhuma menção". Linha sem `sim` (vazio ou `nao`)
   significa revisão não realizada/não concluída e bloqueia a
   concordância ABSA daquele estrato (§5.1). Valores misturados `sim`/`nao`
   no mesmo `id_humano` são erro de validação.
5. **Nenhuma comunicação entre avaliadoras durante a anotação** e nenhuma
   consulta às sugestões da IA antes de concluírem e entregarem suas
   planilhas ao coordenador.

## 4. Adjudicação (após as duas concluírem)

1. **Primeiro as métricas de concordância** sobre as anotações
   independentes (§5) — a adjudicação nunca retroage sobre elas.
2. Divergências de sentimento e de menções ABSA são examinadas pelo
   coordenador (com as duas planilhas lado a lado) usando exclusivamente o
   manual e o texto; a decisão final vai para `gabarito_consolidado_*`
   (`sentimento_final_consolidado` / menções consolidadas), registrando
   `justificativa_criterio`, `adjudicador`, `data_adjudicacao` e
   `origem_mencao`. Os votos originais das avaliadoras **não são
   alterados** — o consolidado guarda as duas colunas de voto
   (`sentimento_avaliadora_1/2`) antes do campo final.
3. Casos de contradição sem predominância, ironia ambígua e informação
   insuficiente permanecem INDETERMINADO conforme o manual; a adjudicação
   não força classe onde o manual manda indeterminar, apenas documenta o
   critério aplicado.
4. Somente o gabarito consolidado adjudicado pode ser usado, na etapa
   posterior, como referência para avaliar o sistema — nunca as sugestões
   da IA.

## 5. Concordância e avaliação do sistema — definições formais (C1/C2/C3)

Tudo abaixo está implementado em `metricas_r112.py`. **Nenhum valor está
calculado sobre dados reais**: as planilhas das avaliadoras e o gabarito
consolidado continuam vazios, e nenhuma métrica é apresentada como
definitiva sem os gates da §5.1.

### 5.1 Gate de completude (C3) — pré-condição de qualquer número

`calcular_metricas()` audita cada planilha com **gates independentes
por estrato** (`avaliar_liberacao_por_estrato`): as métricas dos 300
principais são liberadas quando **os 300** estão completos e válidos
nas duas avaliadoras; as dos 42 complementares, somente com **os 42**
— comportamento independente (300 completas liberam a principal com as
42 pendentes; 42 completas liberam a complementar sem as principais).
Por estrato, o gate de sentimento exige os IDs daquele estrato sem
duplicados, vazios, inválidos ou extras (`auditar_rotulos_sentimento`);
o de ABSA exige adicionalmente **revisão explícita**
(`revisao_absa_concluida = sim` para cada ID, nas duas avaliadoras —
`auditar_revisao_absa`, onde "revisado sem menções" é válido e qualquer
ausência/conflito `sim`×`nao` bloqueia) e menções válidas
(`validar_mencoes_absa`). Completude de sentimento **não** substitui a
revisão ABSA explícita. Estrato bloqueado é reportado como bloqueado,
com suas pendências — nunca misturado ao outro; o status global é
`calculado_definitivo` só com os dois estratos liberados, `parcial`
quando algum estrato (ou preenchimento) existe, `nao_calculado` quando
nada foi preenchido. Não há bloco "geral" nos relatórios.

### 5.2 Sentimento geral — Kappa de Cohen

- **Unidade:** a avaliação; um par (avaliadora 1, avaliadora 2) por
  `id_humano`, calculado **antes** da adjudicação.
- **Fórmula:** κ = (p₀ − pₑ)/(1 − pₑ), p₀ = fração de concordâncias,
  pₑ = Σ꜀ p꜀₁·p꜀₂ sobre as marginais das 4 classes
  (POSITIVO, NEGATIVO, NEUTRO, INDETERMINADO).
- **Saída:** κ, n e matriz de confusão 4×4 por estrato. κ é `None`
  (indefinido, reportado como tal com p₀) quando pₑ = 1 (ex.: todos os
  pares na mesma classe nas duas marginais) — nunca substituído por 0/1.
- **Limitações:** não ponderado (toda discordância pesa igual); sensível
  à prevalência (amostra fortemente positiva tende a deprimir κ — o
  "paradoxo do Kappa"), por isso sempre reportado com n, prevalências e
  a matriz; sem intervalo de confiança no código atual; n=42 no
  complementar implica incerteza larga. **Concordância IA×humano, se
  calculada um dia, será rotulada como tal; jamais como Kappa entre
  avaliadores humanos.**

### 5.3 ABSA — presença, polaridade agregada, tipo/multiplicidade

A anotação ABSA **não** é reduzida a um conjunto de aspectos nem a
igualdade de conjuntos passa por Kappa. Três camadas, por aspecto
canônico (só produtos que têm o aspecto entram no denominador daquele
aspecto) e por estrato:

1. **Presença (Kappa binário).** Unidade = (avaliação × aspecto
   canônico do produto). Por avaliadora: presente se ≥1 menção naquele
   aspecto (qualquer polaridade/tipo). κ de Cohen sobre os pares
   presente/ausente de **todas** as avaliações do estrato com aquele
   aspecto no produto — **inclui ambos-ausentes**, cujas contagens
   (ambos presentes / só avaliadora 1 / só avaliadora 2 / ambos
   ausentes) são reportadas junto, pois são o denominador real.
   Múltiplas menções colapsam em "presente" **apenas nesta camada**.
2. **Polaridade (Kappa multiclasse sobre coincidentes).** Unidade =
   (avaliação × aspecto) presente **nas duas** avaliadoras (único
   denominador válido para comparar polaridade). Regra de agregação por
   avaliadora-aspecto: polaridades distintas das menções → se houver
   uma só, ela; se houver mais de uma (caso **misto**: mesmo aspecto com
   opiniões distintas), o rótulo agregado é `misto`. Categorias:
   positivo, negativo, neutro, indeterminado, misto — κ não ponderado
   sobre elas, mais a lista de pares divergentes (ex.: positivo×misto).
   Unidades presentes em só uma avaliadora **não** entram aqui (entram
   em FP/FN lógicos da camada 1, nas contagens "só uma").
3. **Tipo e multiplicidade (descritivo, não Kappa).** Sobre as mesmas
   unidades coincidentes: taxa de igualdade dos conjuntos de tipos
   (explícita/implícita) e taxa de igualdade do número de menções.
   Reportadas como taxas com denominador explícito.

Há ainda um κ agregado de presença sobre todas as unidades
avaliação×aspecto, rotulado **secundário** (mistura prevalências entre
aspectos; o primário é o por-aspecto). Limitações: o κ de polaridade por
aspecto pode ter denominador pequeno (reportado); `misto` como categoria
própria evita forçar polaridade única onde o texto mistura opiniões;
divergências de **trecho** são resolvidas na adjudicação, não por
estatística. Divergências de identificação ficam nas contagens
"só uma"; de polaridade, nos pares divergentes da camada 2.

### 5.4 Sistema × gabarito consolidado — macro-F1 (C1)

Compara **somente** `previsoes_*_sistema.csv` (congeladas; integridade
por hash contra `verificar_r112.HASHES_ORIGINAIS_R111` — divergência
bloqueia) com `gabarito_consolidado_*` **adjudicado**. Sugestões da IA
nunca são lidas nem usadas como referência. Gate por estrato:
`sentimento_final_consolidado` válido nos 300/42 do estrato, com as
duas colunas de voto, `justificativa_criterio`, `adjudicador` e
`data_adjudicacao` preenchidos, e menções consolidadas válidas com
`origem_mencao` em {avaliadora_1, avaliadora_2, ambas, adjudicacao}.
Sem isso, o estrato fica `bloqueado_sem_gabarito_adjudicado_completo`.

- **Sentimento:** por classe, precisão = TP/(TP+FP), recall = TP/(TP+FN),
  F1 = 2·P·R/(P+R) (denominador zero → 0, com suporte reportado);
  **macro-F1** = média dos F1 das 4 classes; matriz ouro×predito.
  Classes do sistema (minúsculas) são normalizadas para maiúsculas.
- **ABSA — regra de correspondência de menções:** 1-para-1 guloso
  determinístico (menções ordenadas por id, aspecto, polaridade, trecho)
  exigindo **mesmo `id_humano`, mesmo aspecto e mesma polaridade**.
  Polaridade divergente ⇒ sem casamento: conta FP para o aspecto na
  predição e FN no gabarito (o acerto **não** é dado pelo nome do
  aspecto). Múltiplas menções (inclusive mistas no gabarito, que são
  linhas separadas por polaridade) exigem multiplicidade correspondente.
  P/R/F1 por aspecto; **macro-F1** = média sobre aspectos em
  ouro ∪ predição; micro-F1 apenas suplementar. O tipo de menção não
  entra no casamento e o trecho do sistema não precisa ser idêntico ao
  do gabarito — limitações declaradas (uma F1 de spans é trabalho futuro).
- Tudo por estrato (300 primários; 42 separados), sem mistura.
- **NDCG** de rankings por aspectos/estrelas permanece etapa posterior,
  não implementado aqui.

## 6. Limitações metodológicas (declaradas)

1. **IA como apoio, não como verdade:** sugestões da IA podem enviesar
   revisores que as vejam antes de anotar — por isso as avaliadoras nunca
   as recebem. Se um dia forem usadas em revisão posterior, a ordem
   (cega → assistida) deve ser documentada por avaliadora.
2. **Modelo opaco e mutável:** provedores podem alterar modelos sem aviso;
   por isso versão do modelo, versão/hash do prompt, data e parâmetros são
   registrados nos metadados a cada execução, e resultados de execuções
   distintas nunca são misturados sem esse registro.
3. **Amostra restrita:** os 342 casos representam somente os 927 registros
   aptos da base (300 principais proporcionais por produto×nota + 42
   complementares de casos difíceis, analisados separadamente) — não o
   mercado em geral. Notas raras têm poucos casos por construção.
4. **Estrato complementar localizado com auxílio das previsões do
   sistema** (R11.1): seus rótulos humanos continuam independentes e
   cegos, mas o estrato não sustenta inferência representativa — apenas
   análise de casos difíceis, separada da avaliação principal.
5. **Duas avaliadoras ≠ verdade absoluta:** o Kappa mede concordância, não
   acerto; a adjudicação resolve divergências por critério documentado,
   e casos genuinamente indeterminados permanecem INDETERMINADO.
6. **Trecho literal × evidência implícita:** menções implícitas exigem
   justificativa justamente porque o trecho, sozinho, não nomeia o
   aspecto; a concordância por aspecto deve considerar esse tipo de
   menção separadamente.
