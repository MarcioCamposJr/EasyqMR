# Arquitetura do EasyqMR

## Objetivo

Preservar a ideia original do Inbrain Lab: uma ferramenta acessível para abrir
aquisições de RM, explorar imagens, definir regiões e produzir mapas quantitativos.
O primeiro fluxo mantido é o ajuste T2 monoexponencial com revisão por voxel.

## Responsabilidades

```mermaid
flowchart LR
    Desktop[Interface desktop Qt] --> App[Casos de uso e estado]
    CLI[CLI de pesquisa] --> App
    Input[Adaptadores NIfTI / DICOM] --> Series[EchoSeries]
    Series --> App
    App --> Core[Núcleo científico T2]
    Core --> Result[T2Result e qualidade]
    Result --> App
    App --> Export[Exportação NIfTI + relatório]
```

| Diretório | Responsabilidade |
| --- | --- |
| `core/` | Modelo, validação do protocolo, ajuste e status por voxel. Não importa Qt ou adaptadores de arquivo. |
| `io/` | Leitura de imagens e máscaras, geometria e exportação. Não infere modalidade pela intensidade. |
| `application/` | Execução da análise, rastreabilidade, demonstração e estado da sessão. Compartilhado entre desktop e CLI. |
| `ui/` | Layout, apresentação, interações e execução em segundo plano. Não implementa ajuste científico. |
| `cli.py` | Entrada para processamento em lote. |
| `tests/` | Sinais, volumes e DICOM sintéticos, integração e fluxo desktop. |
| `archive/prototype/` | Código original, preservado para consulta e excluído do pacote instalado. |

São usados módulos e dataclasses; não há framework de injeção de dependências,
ORM, servidor web ou uma hierarquia genérica de modelos ainda inexistentes.
O layout é separado do coordenador da janela e dos componentes de visualização.

A apresentação usa Qt 6/PySide6 com painéis acopláveis e VTK para imagens e curvas.
`vtkImageSliceMapper` renderiza o plano da aquisição; a affine completa é aplicada
ao ator. A seleção transforma a posição física de volta para índices do volume.
`vtkChartXY` exibe sinais originais e o modelo ajustado. Janela/nível e câmera são
estado de apresentação e não alteram a entrada científica. A interface usa inglês
e locale numérico `en_US`.

## Contratos científicos e espaciais

- `EchoSeries.data`: `(x, y, z, eco)`, intensidades na escala original, incluindo
  a transformação de escala definida no arquivo.
- `EchoSeries.affine`: coordenadas RAS em mm. DICOM LPS é convertido explicitamente.
- TE e T2 são expressos em ms. Somente a leitura do JSON adjacente converte segundos.
- O núcleo recebe dados com o eixo de ecos na primeira dimensão; a aplicação
  faz essa adaptação uma vez.
- Mapas inválidos são NaN e têm um código de status. Qualidade e valor quantitativo
  são dados distintos; um ajuste convergente não estabelece validade clínica.
- Máscaras devem coincidir em matriz e affine; não há reamostragem silenciosa.
- As imagens de visualização podem ter janela/nível próprios. Isso não altera os
  valores usados no ajuste.

## Estado e processamento

`Workspace` contém aquisição, máscara e resultado. Trocar a entrada ou alterar
parâmetros invalida o resultado anterior. Uma tarefa é executada por vez, fora
da thread da interface. Cancelamento é cooperativo entre voxels; o resultado
só é publicado quando a operação termina.

A exportação grava primeiro em uma pasta temporária irmã e publica o conjunto
por renomeação. Não sobrescreve um destino existente em uso normal. Cada saída
contém geometria, parâmetros, versões e hashes dos dados efetivamente ajustados;
nomes de pacientes e caminhos de origem não são copiados para os resultados.

## Limites atuais

O software ainda é de pesquisa. Não há validação com fantomas ou conjunto clínico
independente, autenticação de operadores, histórico persistente de projetos,
PACS, DICOM parametric map, laudo ou instalador assinado. Extração cerebral,
corregistro e outros modelos permanecem fora do novo caminho mantido até que
tenham contratos claros e verificação própria.
