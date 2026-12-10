# Auditoria metodológica do Consensus Evidence Engine

## Escopo

`src/consensus_calibration.py` é uma camada de diagnóstico shadow. Ela lê os
artefatos persistidos e o report do consenso, mas não altera `recape_clean.csv`,
decisões humanas, cobertura oficial ou qualquer módulo de geração de
geometria. Não houve ajuste de threshold.

O artefato de entrada contém o universo de IDs do consenso e as geometrias
oficiais do conjunto local. A auditoria também executa controles negativos
reutilizados, cenários com IDs-base e controles positivos sintéticos derivados
das geometrias oficiais. As contagens operacionais não são publicadas.

## Por que uma taxa de aceitação zero era ambígua

O número anterior misturava a existência de um registro oficial com a
possibilidade de avaliar esse registro pelo consenso. No estado auditado, os
IDs oficiais tinham registro mapeado de `street_resolution`, mas nenhum
`candidate_wkt` nos artefatos independentes usados pelo consenso. Assim, nenhum
controle oficial era avaliável.

Portanto, a taxa de aceitação principal não é zero: ela é `undefined` entre
avaliáveis, pois o denominador avaliável é zero. O CSV classifica esses
controles como `NOT_EVALUABLE`, com causa primária
`MISSING_CANDIDATE_GEOMETRY`. Isso é uma limitação de ligação/cobertura dos
controles, não uma rejeição demonstrada pelo consenso.

## Regra de avaliabilidade

Um controle positivo é avaliável somente quando:

- existe candidato canônico;
- o candidato é `EXACT_OFFICIAL` ou `NEAR_OFFICIAL`;
- o snapshot está `SNAPSHOT_ALIGNED`;
- há pelo menos duas famílias independentes;
- há evidência explícita de topologia e componente.

`PARTIAL_OFFICIAL`, `DIFFERENT_FROM_OFFICIAL` e `NO_CANDIDATE` são separados
como falha do desenho do controle (`POSITIVE_CONTROL_CANDIDATE_WRONG` ou
`MISSING_CANDIDATE_GEOMETRY`). Ausência de uma família não é rejeição.

As classes de saída são `NOT_EVALUABLE`, `EVALUABLE_ACCEPTED`,
`EVALUABLE_REJECTED`, `EVALUABLE_CONFLICTING` e `SNAPSHOT_INVALID`.

## Controles sintéticos

Foram construídos bundles coerentes a partir das geometrias oficiais, sem
inventar geometria:

| variante | resultado (todos os casos da variante) |
| --- | --- |
| completa | `CONSENSUS_HIGH` |
| sem validator | `CONSENSUS_MEDIUM` |
| sem boundary | `CONSENSUS_MEDIUM` |
| sem topology | `INSUFFICIENT_EVIDENCE` |
| sem component | `INSUFFICIENT_EVIDENCE` |
| sem margem, mas `candidate_count=1` | `CONSENSUS_HIGH` |

O resultado comprova que `HIGH` é alcançável e que a remoção de topologia ou
componente não pode ser tratada como evidência positiva. A ausência da margem
não implica competição quando o bundle informa um único candidato.

## Correção mínima

Foi corrigido um bug lógico em `src/consensus_evidence.py`:

- antes, `topology_ok is not False` e `component_ok is not False` permitiam
  que `None` fosse aceito como válido para `HIGH`/`MEDIUM`;
- agora ambos precisam ser explicitamente `True`;
- os loaders preservam campos ausentes como `None`, em vez de convertê-los em
  `True`.

Essa mudança não altera threshold, StreetResolver, RoadGraph, módulos de
geometria, outputs oficiais ou decisões humanas. No dataset local, as contagens
por classe do consenso permaneceram iguais antes e depois da correção.

## Conflitos e rejeitados

Os conflitos são distribuídos por motivos derivados dos campos persistidos:
geometry mismatch, boundary conflict, component conflict, true source
disagreement, topology conflict, codlog conflict e candidate competition.

Não houve `PSEUDO_CONFLICT_MISSING_DATA` no report auditado. Todos os
rejeitados possuem pelo menos duas famílias independentes rejeitando. A
auditoria não encontrou rejeitados com apenas uma família ou evidência
insuficiente para a regra de rejeição.

## Controles negativos e revisão humana

Os controles negativos foram separados, mas nenhum é avaliável: o mesmo problema de
ligação deixa esses cenários sem candidato/famílias independentes. Assim,
`negative_false_accepted=0` é descritivo, mas a taxa de falsa aceitação entre
avaliáveis é `undefined`, não zero.

A amostra de revisão humana é pequena: as linhas aprovadas aparecem como
`CONFLICTING_EVIDENCE` e as rejeitadas como `REJECTED_BY_CONSENSUS`. Ela não
foi usada para estimar precisão/recall populacional.

## Limitações e decisão

A limitação dominante é a ausência de join entre as geometrias oficiais e
candidate geometries dos artefatos independentes. A auditoria demonstra que a
lógica consegue produzir todas as cinco classes solicitadas e que a correção
necessária foi pontual. Ela não demonstra poder estatístico para medir
aceitação de positivos reais até que os controles oficiais tenham candidatos
comparáveis e famílias independentes ligadas ao mesmo ID/snapshot.

Os números completos e hashes ficam em
`data/processed/consensus_calibration_report.json`; o detalhamento por ID fica
em `data/processed/consensus_positive_control_audit.csv`.
