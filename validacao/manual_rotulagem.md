# Manual de rotulagem humana — LIAA (R11.1)

Este manual define como classificar manualmente a amostra selecionada.
As classificações humanas são a **referência independente** contra a qual o
sistema será avaliado depois. Por isso:

- **Não** consulte as previsões do sistema (`previsoes_*_sistema.csv`) durante
  a rotulagem — elas ficam fora do alcance do anotador de propósito.
- **Não** use a nota em estrelas como atalho: ela não aparece nos arquivos de
  anotação e não deve ser inferida como rótulo.
- Em caso de dúvida real, use INDETERMINADO e registre a observação — não force
  uma classe.

Arquivos do anotador: `amostra_sentimento.csv` (texto tratado, produto,
plataforma, idioma, validade) e `amostra_absa.csv` (mesmos registros, para a
análise por aspecto). Textos são o `comentario_limpo` da Etapa 2 (artefatos de
interface removidos); o texto original permanece preservado na base.

## 1. Sentimento geral (`gabarito_sentimento_template.csv`)

Uma classe por avaliação:

| Classe | Definição operacional |
|---|---|
| POSITIVO | Predomina opinião favorável sobre o produto/uso. |
| NEGATIVO | Predomina opinião desfavorável. |
| NEUTRO | Predominantemente informativo ou sem polaridade definida, **com** informação suficiente para afirmar que não há polaridade predominante. |
| INDETERMINADO | Informação insuficiente para classificar com confiança (texto vazio/curto demais, só emojis ambíguos, idioma não compreendido, contradição sem predominância). |

> Ausência de opinião **com** texto informativo é NEUTRO. Falta de informação
> para decidir é INDETERMINADO. Não confundir os dois.

Regras:

- **Negação:** leia a frase inteira ("não gostei", "não é ruim", "sem defeito"
  têm polaridades diferentes — classifique o sentido final).
- **Ironia/sarcasmo:** se o texto sustenta leitura irônica com confiança,
  classifique a intenção; se ficar ambíguo entre literal e irônico, use
  INDETERMINADO e explique na observação.
- **Opiniões contraditórias:** se um polo claramente predomina (conclusão,
  repetição, intensidade), use esse polo. Equilíbrio sem predominância →
  INDETERMINADO (registre "contraditório").
- **Muito curtos:** "Excelente." / "Péssimo." têm polaridade legível →
  POSITIVO/NEGATIVO. "Ok." isolado é fraco: NEUTRO apenas se o contexto do
  comentário inteiro sustentar ausência de polaridade; senão INDETERMINADO.
- **Só emojis:** emoji com polaridade inequívoca no uso comum (👍/❤️) pode ser
  POSITIVO; 👎/😡 NEGATIVO; ambíguos (😂, 👀) → INDETERMINADO.
- **Entrega/vendedor:** sentimento geral é sobre a experiência relatada no
  comentário como um todo para fins desta rotulagem — mas, se o texto fala
  **só** de entrega/vendedor/prazo e nada do produto, ainda assim classifique
  a polaridade expressa sobre essa experiência; não invente opinião sobre o
  produto. Registre na observação quando a polaridade for só de serviço.
- **Confianca do avaliador:** `alta`, `media` ou `baixa` — metadado de qualidade
  da anotação, não vira classe.
- Uma linha por `id_humano`. Não altere o texto, o produto nem a plataforma.

Exemplos ilustrativos (não fazem parte da amostra):

| Texto | Rótulo | Motivo |
|---|---|---|
| "A câmera é ótima, mas a bateria descarrega rápido e o preço não compensa." | NEGATIVO | Ressalva final predominante; contradição com polo claro. |
| "Chegou rápido. Produto conforme o anúncio." | POSITIVO | Favorável à experiência, sem crítica ao produto. |
| "Comprei na promoção por R$ X. Tem 256GB." | NEUTRO | Informativo, sem avaliação do produto. |
| "👍" | POSITIVO | Emoji inequívoco isolado. |
| "😂" | INDETERMINADO | Emoji ambíguo isolado. |
| "" (vazio) | INDETERMINADO | Sem informação — nunca NEGATIVO. |

Para o ABSA, um mesmo texto pode ser geral NEGATIVO e ter um aspecto POSITIVO
(câmera elogiada numa avaliação crítica) — são tarefas independentes.

## 2. Análise de aspectos (ABSA) (`gabarito_absa_template.csv`)

Use somente os **aspectos canônicos já definidos no projeto** para o produto
da avaliação (lista no código do ABSA, `ASPECTOS_POR_PRODUTO`, e na página
ABSA). Não invente aspectos. Sinônimos contam para o canônico (ex.: "foto",
"imagem", "vídeo" → `camera`; "dura", "autonomia", "carrega" → `bateria`).

Uma linha por menção (`id_mencao_humana`: `<id_humano>-M01`, `-M02`, …):

| Coluna | Valores |
|---|---|
| `id_humano` | Identificador da avaliação (da amostra) |
| `id_mencao_humana` | Novo a cada menção (ex.: HUM-000001-M01) |
| `aspecto_canonico` | Um dos canônicos do produto |
| `trecho` | O menor trecho literal que sustenta a menção (copie do texto; não reescreva) |
| `polaridade_humana` | `positivo`, `negativo`, `neutro`, `indeterminado` |
| `tipo_mencao` | `explicita` (aspecto nomeado) ou `implicita` (retomado por pronome/contexto claro) |
| `justificativa` | Obrigatória para implícitas, neutras com evidência e mistas |

Regras:

- **Múltiplas menções:** registre cada aspecto citado; o mesmo aspecto pode
  aparecer duas vezes com polaridades distintas se o texto realmente contiver
  opiniões distintas (trechos diferentes).
- **Sem opinião explícita:** aspecto citado sem elogio/crítica ("a tela tem
  6.2 polegadas") → linha com polaridade `neutro` e justificativa
  "menção sem opinião explícita". Não force positivo/negativo.
- **Serviço ≠ produto:** entrega, vendedor, embalagem e pagamento **não** são
  aspectos do produto — não crie linhas para eles (eventual ausência de posse
  de um recurso do produto, ex. "veio sem ANC", é menção negativa do aspecto
  correspondente).
- **Misto:** se o mesmo aspecto recebe elogio e crítica em trechos distintos,
  crie duas linhas com os trechos respectivos. Se o mesmo trecho mistura os
  dois sem separação, use uma linha neutra com justificativa "misto no trecho"
  (a concordância posterior trata o caso à parte).
- **Não force associação:** se nenhum aspecto é identificável com segurança,
  nenhuma linha é criada para aquela avaliação — ausência de linha significa
  "nenhuma menção de aspecto identificável", não erro.

Exemplos de atribuição:

| Texto | Menções corretas |
|---|---|
| "A câmera é ótima, mas a bateria descarrega rápido." | `camera` positivo ("câmera é ótima", explícita); `bateria` negativo ("bateria descarrega rápido", explícita) |
| "Chegou rápido e embalado, mas ela esquenta muito." | `temperatura`/`aquecimento` negativo ("esquenta muito", explícita conforme o canônico do produto) — **nada** de entrega/embalagem |
| "A tela tem 6.2 polegadas." | `tela` neutro, "menção sem opinião explícita" |
| "Ela é linda e dura o dia todo." (sobre o fone) | `design` positivo ("linda", explícita); `bateria` positivo ("dura o dia todo", implícita — justificativa: retomada por "dura") |
| "A foto ficou boa, mas a outra ficou tremida." | duas menções de `camera`, uma positiva e uma negativa (trechos distintos) |

Incorreto: copiar o sentimento geral para todos os aspectos; atribuir
elogio de bateria à câmera porque estão na mesma frase sem ligação; tratar
"caro" como característica do serviço (preço é aspecto do produto quando o
comentário avalia o valor pago).

## 3. Estratos, anotador único e procedimento com dois avaliadores

**Uso separado dos estratos:** as 300 avaliações representativas sustentam a
avaliação principal; as 42 complementares servem somente à análise separada
de casos difíceis. Não misture os dois estratos nas métricas principais.
A amostra representa somente os 927 registros aptos da base — não o mercado
consumidor em geral.

**Anotador único (situação atual):** existe apenas um anotador até o momento.
Nenhuma métrica de concordância entre avaliadores será calculada sem um
segundo anotador independente. O procedimento abaixo só se aplica se/quando
houver esse segundo anotador.

1. Cada avaliador recebe cópia própria dos gabaritos (mesmos `id_humano`),
   anota **independentemente e às cegas** (sem previsões do sistema, sem notas).
2. Ao final, calcula-se a concordância entre avaliadores (ex.: Kappa de Cohen
   para o sentimento geral; concordância por aspecto/polaridade para o ABSA)
   **antes** de qualquer adjudicação.
3. Divergências são adjudicadas em rodada separada, registrando a decisão final
   sem apagar os votos originais.
4. Esta etapa não inventa um segundo avaliador: se houver só um, o procedimento
   fica registrado e a concordância interavaliador é documentada como não
   calculada.
