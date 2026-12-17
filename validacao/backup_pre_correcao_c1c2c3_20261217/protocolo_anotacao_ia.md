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
4. **ABSA:** uma linha por menção (duplicar a linha em branco do
   `id_humano`); `id_mencao_humana` = `<id_humano>-M01`, `-M02`, …;
   `aspecto_canonico` somente do catálogo do produto; `trecho` copiado
   literalmente; polaridade e tipo conforme o manual; justificativa
   obrigatória para implícitas, neutras com evidência e mistas. Avaliação
   sem aspecto identificável: nenhuma linha (a linha-modelo permanece em
   branco ou é removida na consolidação — ausência de menção é um
   resultado válido, não erro).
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

## 5. Critérios de concordância (etapa de métricas, ainda não executada)

- **Sentimento geral:** Kappa de Cohen entre avaliadora 1 e avaliadora 2,
  calculado **antes** da adjudicação, sobre os 300 casos principais
  (avaliação primária) e, separadamente, sobre os 42 complementares.
  Matriz de confusão 4×4 por estrato. Implementação preparada em
  `metricas_r112.py` (recusa automática enquanto alguma avaliadora estiver
  em branco; Kappa definido apenas com variabilidade nas duas marginais).
  Interpretação segue os limiares convencionais da literatura, sempre
  reportada junto de n, prevalência das classes e da matriz — nunca como
  número isolado. **Concordância IA×humano, se calculada um dia, será
  rotulada como tal; jamais como Kappa entre avaliadores humanos.**
- **ABSA:** concordância de presença/ausência de aspecto por
  (avaliação × aspecto canônico) — Kappa por aspecto onde aplicável — e
  concordância de polaridade restrita às menções coincidentes; divergências
  de trecho/tipo são resolvidas na adjudicação. A estrutura em
  `metricas_r112.py` já separa presença de polaridade.
- **Etapa posterior (contra o gabarito consolidado):** precisão, recall,
  F1 e macro-F1 por aspecto do sistema, matriz de confusão e, depois,
  NDCG dos rankings por aspectos/estrelas. Esses cálculos pertencem à
  avaliação do Perspecta e **não** foram executados aqui.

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
