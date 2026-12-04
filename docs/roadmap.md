# Plano de evolução

## Direção do produto

Uma estação de trabalho para RM quantitativa, com imagens no centro e um fluxo
de análise verificável. A interface deve usar tons de cinza escuro, controles
compactos e painéis recolhíveis. A prioridade é conferir dados e interagir com
imagens e curvas; a apresentação visual será revisada com esse objetivo.

## Etapas e evidências de conclusão

| Etapa | Entrega | Evidência necessária |
| --- | --- | --- |
| Base científica | Modelo T2, dados e geometria preservados, status e exportação rastreável | Recuperar T2 conhecido e exercitar entradas inválidas com dados sintéticos; implementado e testado. |
| Estação de trabalho | Tema escuro, área central de imagem, ferramentas de interação e curva personalizada | Prova de compatibilidade do motor visual, teste de coordenadas e teste de uso desktop. Em revisão. |
| Validação quantitativa | Comparação independente e protocolo definido | Fantomas de referência, comparação com ferramenta externa e análise de viés, repetibilidade, ruído e limites. Pendente. |
| Fluxo de pesquisa | Projetos persistentes, sessões reproduzíveis, ROI editável, análise em lote | Reabrir sessão e reproduzir dados/parametrização/resultados; testes com pesquisadores. Pendente. |
| Avaliação clínica | Finalidade de uso específica e validação com especialistas | Requisitos clínicos, dados representativos e critérios de aceitação definidos com a equipe responsável. Pendente. |

## Revisão da interface

Estudar InVesalius para organização espacial e ferramentas de imagem, Medis Suite MR
para revisão integrada e qMRLab para configuração de modelos, conferência de protocolo
e inspeção de ajuste por voxel. Essas referências orientam decisões de usabilidade;
não significam equivalência de funcionalidades ou de validação.

VTK está sendo avaliado para imagens e gráficos nativos, incluindo sua integração
com Qt, personalização de cores/eixos e interação. Não escolher a tecnologia somente
pela aparência de uma captura: verificar coordenadas, zoom/pan, janela/nível,
seleção por voxel e o encerramento correto dos contextos gráficos.

## Decisões que precisam de dados reais

- Quais sequências, fabricantes, anatomias e faixas de TE serão suportadas primeiro.
- Se os ecos chegam em uma série ou em séries DICOM diferentes.
- Necessidade de DICOM Enhanced, codecs e organização BIDS por eco.
- Critérios de rejeição de voxels e de qualidade por aquisição.
- Escolha e validação de corregistro, extração cerebral e correções de sinal.
- Número e tamanho de volumes que a clínica ou laboratório precisa processar.

Essas decisões devem ser verificadas com dados autorizados e adequadamente tratados,
sem incluir exames de pacientes no repositório.
