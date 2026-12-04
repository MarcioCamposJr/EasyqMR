# EasyqMR

Estação desktop de ressonância magnética quantitativa do **Inbrain Lab**.
A proposta original é tornar a análise de RM e a geração de mapas paramétricos
mais acessíveis, incluindo visualização, regiões de interesse e inspeção do sinal.

A versão em desenvolvimento concentra esse fluxo em **T2 monoexponencial**,
com uma base científica independente da interface e parâmetros rastreáveis.
**Uso em pesquisa: ainda não validado para diagnóstico ou decisões clínicas.**

## Instalar e abrir

Python 3.11 ou superior. Na raiz do repositório:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[desktop,dev]"
.venv\Scripts\easyqmr
```

No Linux/macOS, use `.venv/bin/python` e `.venv/bin/easyqmr`.
Também é possível abrir com `python -m easyqmr` no ambiente instalado.
O extra `desktop` instala Qt 6 (PySide6 Essentials) e VTK para imagens e gráficos; o núcleo e a
CLI não dependem de Qt, OpenCV, DIPY ou SimpleITK.

A interface é em **inglês**, com tema cinza escuro, painéis recolhíveis e VTK
para imagens e curvas. O pacote VTK declara Matplotlib como dependência transitiva;
o EasyqMR não o usa para renderizar a interface.

Para reproduzir as versões do lockfile com `uv`:

```powershell
uv sync --locked --extra desktop --extra dev
uv run --no-sync easyqmr
```

## Fluxo desktop

1. Use **Demo** para testar dados inteiramente sintéticos,
   ou abra uma aquisição NIfTI/DICOM.
2. Confira a geometria, os tempos de eco e o protocolo de aquisição. Confirme
   que a aquisição é spin-echo multi-eco apropriada para o modelo T2.
3. Defina limites de ajuste e, se necessário, importe uma máscara NIfTI binária
   com a mesma matriz e affine. O contorno é mostrado sobre a imagem de origem.
4. Gere os mapas. A análise roda em segundo plano e pode ser cancelada.
5. Explore os planos, os ecos, T2, R², RMSE e status. Clique em um voxel para
   conferir os pontos observados e a curva ajustada.
6. Revise o controle de qualidade e exporte. Cada exportação cria uma pasta
   nova com mapas e relatório; resultados existentes não são sobrescritos.

Mudar parâmetros, máscara ou aquisição invalida os resultados anteriores.
A visualização usa os planos da aquisição, sem reorientação anatômica automática.
Use **Cursor**, **Pan**, **Zoom**, **Window / level**, **Fit view** e **Auto levels**
para interagir com as imagens. A roda percorre os cortes; Ctrl+roda ajusta o zoom.
Origem e mapa compartilham o enquadramento e mantêm escalas de intensidade independentes.

## Formatos aceitos

| Entrada | Contrato |
| --- | --- |
| NIfTI `.nii` / `.nii.gz` | Volume **4D `(x,y,z,eco)`**, unidades espaciais `mm`, qform ou sform definido. TE explícito em **ms**, na ordem dos volumes. |
| JSON adjacente opcional | Para `exame.nii.gz`, usar `exame.json` com `{"EchoTime": [0.010, 0.030, 0.060]}`. O vetor usa **segundos** e corresponde ao último eixo do NIfTI. Este contrato não implementa um leitor BIDS completo. |
| DICOM | Uma série MR clássica de magnitude, com imagens de um frame, matriz/posição/orientação consistentes e o mesmo conjunto completo de ecos em todos os planos. TE vem de `EchoTime`, em **ms**. |
| Máscara | NIfTI 3D com valores 0/1, matriz e affine iguais à aquisição. Sem reamostragem implícita. |

São necessários pelo menos **três ecos distintos**, finitos e positivos. Não há
inferência de TE pela imagem, nem classificação automática de T2/T2* pela aparência.
DICOM Enhanced, mosaicos, mistura de séries, ecos repetidos e espaçamento irregular
são rejeitados. Codecs para DICOM comprimido não estão incluídos nesta etapa.

## Processamento em lote

```powershell
easyqmr-map exame.nii.gz results/analise-001 --echo-times-ms 10 30 60 90 120
easyqmr-map exame.nii.gz results/analise-002 --mask roi.nii.gz --max-t2-ms 3000
easyqmr-map data/serie-dicom results/analise-003
```

O destino deve ser um diretório novo. `--help` apresenta os parâmetros.
TE e T2 são sempre em milissegundos no núcleo. A CLI usa o mesmo cálculo e os mesmos
adaptadores da interface; conferir o protocolo é responsabilidade do operador.

## Modelo e resultados

O ajuste minimiza os resíduos do sinal original para `S(TE) = S0 × exp(-TE/T2)`,
com limites positivos e explícitos de T2. Não normalizamos cada eco separadamente.
Os limites padrão (0,1 a 5000 ms) são parâmetros computacionais, não intervalos
de normalidade de tecido. Não há offset, correção do piso de ruído, movimento,
ecos estimulados ou avaliação de adequação do protocolo de aquisição.

Cada exportação contém `t2_ms.nii.gz`, `s0.nii.gz`, `r2.nii.gz`, `rmse.nii.gz`,
`status.nii.gz` e `report.json`. Os mapas preservam a affine RAS em mm da entrada;
na importação DICOM, a geometria LPS é convertida explicitamente para RAS.
O relatório registra versões, parâmetros, ecos, resumo de qualidade e hashes.
Nomes de pacientes e caminhos de origem não são copiados para a exportação.
Isso não constitui uma ferramenta geral de anonimização dos arquivos originais.

| Status | Significado |
| --- | --- |
| 0 | Fora da região ou abaixo do limiar |
| 1 | Ajuste convergiu dentro dos limites |
| 2 | Sinal não finito ou não positivo em algum eco |
| 3 | Sinal constante ou sem decaimento log-linear |
| 4 | Ajuste falhou |
| 5 | Ajuste atingiu um limite de T2 |

Valores inválidos/excluídos são **NaN**, acompanhados pelo status; não são
substituídos por valores T2 aparentemente válidos. R² é `1 − SSE/SST`, pode ser
negativo e descreve o ajuste. R² alto não demonstra exatidão nem validação clínica.

## Desenvolvimento

```powershell
python -m pytest
ruff check src/easyqmr tests
ruff format --check src/easyqmr tests
python -m build
```

Os testes geram sinais e arquivos sintéticos; não requerem dados de pacientes.
Os testes desktop são executados quando o extra `desktop` está instalado.
Em servidores sem tela, use `QT_QPA_PLATFORM=offscreen`.
O teste que projeta e seleciona um voxel na imagem renderizada requer OpenGL:
ative-o com `EASYQMR_RENDER_TESTS=1`. Os demais testes não exigem renderização.

O código original está preservado em [archive/prototype](archive/prototype/README.md),
fora do pacote instalado. Consulte também a [arquitetura](docs/architecture.md).

Referências do modelo: [qMRLab mono_t2](https://qmrlab.readthedocs.io/en/master/mono_t2_batch.html)
e [ajuste com limites no SciPy](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.curve_fit.html).
