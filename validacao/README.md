# Validação experimental — base de referência humana (R11.1)

Base de referência independente para avaliar, depois, o classificador lexical
de sentimentos (Etapa 3) e o ABSA (Etapa 4) do LIAA. Os rótulos humanos são
produzidos por pessoas, a partir do texto — **nunca** a partir das previsões
do sistema. Este diretório é isolado do pipeline de produção: nenhum arquivo
aqui altera bases, relatórios, API ou frontend.

## Arquivos

| Arquivo | Para quem | Conteúdo |
|---|---|---|
| `manual_rotulagem.md` | Anotador | Regras, classes, exemplos e procedimento |
| `amostra_sentimento.csv` | Anotador | Registros sorteados (sem nota, sem previsão automática) |
| `amostra_absa.csv` | Anotador | Mesmos registros para a tarefa por aspecto |
| `gabarito_sentimento_template.csv` | Anotador | Colunas de rótulo humano **vazias** para preencher |
| `gabarito_absa_template.csv` | Anotador | Uma linha-modelo por avaliação; duplicar por menção |
| `previsoes_sentimento_sistema.csv` | **Não usar na rotulagem** | Saída automática da Etapa 3 + nota (análise posterior) |
| `previsoes_absa_sistema.csv` | **Não usar na rotulagem** | Saída automática da Etapa 4 (análise posterior) |
| `manifesto_amostra.json` | Auditoria | Semente, critérios, distribuições e hashes das fontes |
| `mapeamento_interno.json` | **Interno** | Liga `HUM-xxxxxx` → `id_registro` (auditoria posterior) |
| `gerar_amostra.py` | Reprodução | Gera tudo deterministicamente (`python -X utf8 validacao/gerar_amostra.py`) |

## Amostra (resumo; detalhes em `manifesto_amostra.json`)

- Fonte: `dados/dados_tratados/base_absa.json` (1.071 registros) — somente leitura.
- Elegíveis à amostra principal: 927 aptos para análise (Etapa 2).
- Estrato representativo: 300 registros, alocação proporcional por
  produto × nota **com arredondamento por maiores restos** e seleção
  aleatória reproduzível (semente fixa 20261215). A proporcionalidade é
  aproximada por construção (arredondamento inteiro por estrato) — não há
  "distorção zero" nem representatividade estatística além dos estratos
  declarados.
- Estrato complementar: até 60 casos raros/difíceis (negativos/neutros
  automáticos, divergências nota×texto, mistos), identificados à parte no
  manifesto/mapeamento — nunca misturados sem identificação ao principal.
- **Uso separado (obrigatório nas métricas):** as 300 avaliações
  representativas serão utilizadas na **avaliação principal**; as 42
  complementares serão utilizadas **separadamente**, apenas para análise
  de casos difíceis. As duas amostras não são misturadas nas métricas
  principais.
- Excluídos da amostragem (contados, não apagados): 144 não aptos, incluindo
  os 78 sem texto. Duplicatas suspeitas são mantidas quando sorteadas e
  registradas no mapeamento interno.

## Limitações declaradas

- Amostra principal é proporcional **sobre os aptos** — vazios/curtos não a
  compõem (o estrato complementar cobre casos difíceis textuais, não vazios).
  A amostra representa **somente os 927 registros aptos da base**, não o
  mercado consumidor em geral nem os 1.071 registros totais.
- O estrato complementar foi localizado com auxílio das previsões automáticas
  (para achar casos raros); os rótulos humanos continuam independentes e cegos.
- Data e país não existem na base e não entram na amostragem.
- **Existe apenas um anotador até o momento.** Nenhuma métrica de
  concordância entre avaliadores (como o Kappa de Cohen) será calculada
  sem um segundo anotador independente — procedimento registrado no manual,
  sem nenhum resultado inventado.

## Como começar

1. Leia `manual_rotulagem.md`.
2. Abra `amostra_sentimento.csv` e preencha `gabarito_sentimento_template.csv`.
3. Abra `amostra_absa.csv` e preencha `gabarito_absa_template.csv`
   (uma linha por menção; copie a linha do `id_humano` para menções extras).
4. Não abra os arquivos `previsoes_*_sistema.csv` durante a rotulagem.

---

# Protocolo R11.2 — Anotação humana assistida por IA

Etapa preparada sobre a mesma amostra R11.1 (300 representativas + 42
complementares, nunca misturadas nas métricas principais). A IA produz
apenas **sugestões** para revisão; a referência final depende da anotação
independente de **duas avaliadoras** e da adjudicação documentada.
**Estado atual: estrutura pronta, IA NÃO executada** (sem credenciais de
API/modelo disponível neste ambiente — nenhuma chamada externa feita,
nenhum resultado simulado) **e avaliadoras ainda não anotaram**; por
isso nenhum Kappa foi calculado e nada está validado por duas pessoas.
Detalhes completos em `protocolo_anotacao_ia.md`.

| Arquivo | Conteúdo / acesso restrito |
|---|---|
| `protocolo_anotacao_ia.md` | Protocolo completo: sugestão da IA, cegamento, adjudicação, concordância, limitações |
| `anotacao_ia.py` | Mecanismo de sugestão (provedor configurável por `PERSPECTA_IA_*` ou `--from-json`); nunca lê `previsoes_*_sistema.csv` |
| `anotacao_ia_sentimento.csv` / `anotacao_ia_absa.csv` | Sugestões da IA — somente cabeçalho até uma execução real |
| `metadados_anotacao_ia.json` | Status, provedor/modelo/versão, data, parâmetros e versão/hash do prompt |
| `anotacao_avaliadora_1_sentimento.csv` / `_absa.csv` | Cópia em branco só da avaliadora 1 (sem IA, sem previsões, sem nota/`id_registro`); ABSA tem `revisao_absa_concluida` por avaliação (`sim` = revisada, inclusive sem menções) |
| `anotacao_avaliadora_2_sentimento.csv` / `_absa.csv` | Cópia em branco só da avaliadora 2 (idem) |
| `gabarito_consolidado_sentimento.csv` / `_absa.csv` | Consolidação posterior à anotação independente (vazio até lá) |
| `preparar_planilhas_r112.py` | Regera as cópias em branco; aborta se já houver respostas |
| `verificar_r112.py` | QC automatizado (IDs, trechos literais, catálogo, polaridades, hashes dos originais R11.1) |
| `metricas_r112.py` | Concordância (Kappa de sentimento; ABSA por presença/polaridade agregada/misto, por aspecto e estrato) e macro-F1 sistema×gabarito adjudicado; gate de completude C3 bloqueia qualquer número parcial como definitivo |

Como preparar/executar (coordenador):

1. `python -X utf8 validacao/preparar_planilhas_r112.py` — cópias das
   avaliadoras em branco (já executado uma vez; idempotente e seguro).
2. `python -X utf8 validacao/anotacao_ia.py` — sem credenciais, só
   registra `nao_executado`. Para gerar sugestões reais, configure
   `PERSPECTA_IA_PROVEDOR`, `PERSPECTA_IA_MODELO`, `PERSPECTA_IA_API_URL`
   e `PERSPECTA_IA_API_KEY` e rode com `--executar` (ou `--from-json`).
3. Distribua cada par `anotacao_avaliadora_N_*.csv` somente à sua
   avaliadora, com o `manual_rotulagem.md`; nunca envie as sugestões da
   IA, as previsões do sistema ou a planilha da outra avaliadora.
4. `python -X utf8 validacao/verificar_r112.py` — QC a qualquer momento.
5. Após as duas concluírem (sentimento + ABSA com
   `revisao_absa_concluida = sim` em cada avaliação, inclusive nas sem
   menções): `python -X utf8 validacao/metricas_r112.py` calcula a
   concordância **antes** da adjudicação (Kappa de sentimento e ABSA
   presença/polaridade por aspecto), liberando **cada estrato
   independentemente** quando seus 300 (principais) ou 42
   (complementares) estiverem completos nas duas avaliadoras; depois
   adjudique em `gabarito_consolidado_*.csv` e rode novamente para o
   macro-F1 do sistema contra o gabarito adjudicado, conforme
   `protocolo_anotacao_ia.md` §5.
