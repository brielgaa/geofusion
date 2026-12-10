# Boundary Name Recovery (shadow)

`src/boundary_name_recovery.py` é uma camada diagnóstica independente para investigar os casos `NAME_PROBLEM` apontados pela auditoria de contradições De/Até. Ela não altera `RoadGraph`, `StreetResolver`, o ETL, o dashboard, o arquivo oficial de aliases ou qualquer geometria oficial.

## Fluxo

1. Lê `data/processed/boundary_contradiction_audit.csv` e mantém as linhas cujo `root_cause` ou `secondary_causes` indicam problema de nome.
2. Junta o contexto persistido da geometria shadow e da coordenada GPS.
3. Localiza candidatos somente na vizinhança da via principal, da geometria candidata e do endpoint De/Até. Não existe fuzzy global da cidade.
4. Compara os nomes depois da confirmação espacial, preservando a diferença entre tokens estruturais, auxiliares e críticos.
5. Registra score, margem top-2, interseção, distância GPS, componente, tipologia lexical e advertências.

## Critério conservador

`NAME_RECOVERED_HIGH` exige tokens críticos exatos, interseção real ou geométrica, mesmo componente e margem suficiente. `NAME_RECOVERED_MEDIUM` admite evidência geométrica forte com incerteza controlada. Similaridade lexical sem confirmação espacial, troca de token crítico, componente errado ou margem pequena permanecem como `NAME_AMBIGUOUS`, `NAME_DATA_CONTRADICTION` ou `NAME_NOT_FOUND`.

O score é independente de `geometry_score` e de `boundary_validation_score`. A margem top-2 impede que um nome apenas parecido seja tratado como único.

## Tipos e aliases

Os tipos lexicais são apenas classificatórios: abreviação, typo, truncamento, token faltante/extra, tipo de logradouro, acento, ordem de tokens e variação numérica. A ausência de fonte histórica não é convertida artificialmente em `OLD_OR_ALTERNATIVE_NAME`.

`data/processed/boundary_alias_candidates.csv` é uma lista de oportunidades. `GLOBAL_ALIAS` só é sugerido com recorrência, baixa ambiguidade, confirmações geográficas e coerência dos tokens críticos; os demais ficam como `CONTEXTUAL_ALIAS` ou `DO_NOT_ALIAS`. Nenhuma linha é escrita em `data/config/street_aliases.csv`.

## Controles

Os controles positivos usam geometrias oficiais somente como referência conhecida e degradam nomes de forma determinística. Os negativos exercitam troca de token crítico, nomes semelhantes, ausência de interseção e componente errado. O relatório apresenta `recovery_rate`, acurácia top-1/top-2, taxa de rejeição, falsa aceitação, intervalos de Wilson e o tamanho mínimo de 30 casos.

## Execução

```powershell
python src/boundary_name_recovery.py --shadow --sample 30
python src/boundary_name_recovery.py --shadow --sample 100
python src/boundary_name_recovery.py --shadow --resume
python src/boundary_name_recovery.py --shadow --only-side DE --only-problem-type TYPO
```

Saídas:

- `data/processed/boundary_name_recovery.csv`
- `data/processed/boundary_name_recovery_report.json`
- `data/processed/boundary_alias_candidates.csv`
- `data/processed/boundary_name_recovery_cache.json`

Todas são shadow. O relatório inclui hashes antes/depois dos arquivos protegidos e exige igualdade para considerar a execução íntegra.

## Resultado da execução completa

A execução completa roda sobre a população oficial local e registra, por lado e por caso, as classes `NAME_RECOVERED_HIGH`, `NAME_RECOVERED_MEDIUM`, ambíguo, não encontrado e contradição de dados. Nenhuma decisão oficial é aplicada.

Os controles positivos medem recovery rate e acurácia top-1/top-2; os controles negativos medem falsa aceitação com intervalo de Wilson. Cada tipo de controle precisa de pelo menos 30 casos. A baixa taxa de promoção é intencional: o candidato correto pode ser identificado sem receber evidência suficiente para promoção.

Os candidatos de alias são classificados como `CONTEXTUAL_ALIAS` ou `GLOBAL_ALIAS`; um alias global exige recorrência, baixa ambiguidade e confirmação geográfica. As contagens da execução sobre dados operacionais não são publicadas; elas ficam no relatório local em `data/processed/`.

## Limitações

O engine não inventa nomes antigos, não transforma uma aproximação lexical em alias e não corrige a base. Controles sintéticos não substituem revisão humana; resultados com poucos casos ou falsa aceitação relevante não devem virar heurística oficial.
