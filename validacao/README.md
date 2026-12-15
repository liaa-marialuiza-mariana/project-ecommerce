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
