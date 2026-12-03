# Nakan MoGraph Live: passagem de bastão

Documento para quem continuar o desenvolvimento (outra conversa ou conta do Claude).
Estado em 03/12/2026, versão **1.7.2**.

## 1. O que é

Extensão de Blender (id `nakan_mograph_live`, Blender 5.2+, testada no 5.3) que traz o MoGraph do Cinema 4D para o Blender. O autor é o Nakan, motion designer que veio do C4D.

O que ela faz:
- Pega uma fonte (instâncias de Geometry Nodes, collection, texto, curva, mesh) e transforma em **clones**.
- Os clones passam por uma **pilha de effectors com falloffs/fields**.
- O resultado aparece **ao vivo** como instâncias, por um modificador de GN gerenciado pelo addon.
- Também tem **bake** dentro do .blend, **fratura Voronoi** própria, **Push Apart** por convex hull, **dinâmica** simples, Tracer/MoSpline e nodes nativos de GN.

A interface é toda em **inglês**. A conversa com o Nakan é em **português**.

## 2. Regras do Nakan (decisões dele: respeite)

- **"A performance é soberana."** Qualquer feature nova não pode pesar no playback. Medir antes e depois.
- **Integração com Geometry Nodes** é prioridade: atributos por clone, nodes em Shift+A > MoGraph.
- **Nada anda sozinho com o tempo**, a não ser que o tempo seja a ideia do effector. Continuam por tempo: Time, Delay, Spring, Sound, Freeze/Decay, Dynamics, Trails, Formula com `t`. O resto usa sliders (Noise tem **W**, ID Cascade tem **Offset**) e o usuário anima com keyframe.
- **Painel limpo:** nada de textos explicativos na sidebar. Só status (Live, bake, nº de clones e ms) e erros. As explicações vão em **tooltips** (`description` das propriedades, dos itens de enum e dos operadores). Nos menus enum dos operadores, o tooltip por item vem de um `@classmethod description(cls, context, properties)`.
- **Sem limites de slider** (`soft_min/soft_max`) em nada, exceto Strength. Ficam só os limites físicos (tamanhos ≥ 0, fatores 0–1, Angle 360°, Resolution do Cut Noise ≤ 6).
- **Apply** decide a fonte sozinho, sem menu de fonte. **Qualquer mesh** vira **Vertices (Deform)**: cada vértice é um clone e os effectors deformam a malha. Um clone por parte solta fica em Generators > **Parts**.
- O Nakan **não quer Cloner/Matrix como objeto à parte**. Cloner fica só como **Generator**, com Linear/Grid/Radial/Honeycomb/On Points.
- Títulos das páginas do Notion no formato **"situação: ferramenta"**, sem "Nakan MoGraph" na frente.
- Modo de exibição padrão é **Full** (ele gosta de ver a peça inteira). Box/Points/Show % são opcionais.

## 3. Onde está tudo

**Código.** Repo público **github.com/n4k4n/nakan-blender-addons**, pasta `addons/mograph-live/nakan_mograph_live`.
- Testes em `addons/mograph-live/tests/` (fuzz + regression). Ficam fora do zip.
- Este arquivo é `addons/mograph-live/HANDOFF.md`. O histórico detalhado está em `nakan_mograph_live/CHANGELOG.md`.

**Release.**
1. Trocar `version` no `blender_manifest.toml`, escrever a entrada no CHANGELOG e dar push na `main`.
2. O workflow `.github/workflows/release.yml` (com `.github/scripts/build_releases.py`) baixa do PyPI os wheels de numba/llvmlite listados no manifest. Ele gera 3 zips por plataforma e cria a Release `mograph-live-v<versão>`.
3. Se o workflow falhar com erro de SSL do PyPI, é só rodar de novo (`gh run rerun <id>`).
4. Commits como `git -c user.name="Claude" -c user.email="noreply@anthropic.com" commit`, push em `HEAD:main`.

**Notion.**
- Página "MoGraph Live" na database Freebies (id `41d3933fe80180ee8d98cfa8825e713a`). A cada versão, trocar os 3 links de Download para a nova Release.
- Database "Blender" (`collection://2f93933f-e801-80f6-9ce4-000b49d885b5`): umas 69 páginas de estudo do addon, uma por effector, mais técnicas. Tags: Addon "Nakan mograph", Geometry Nodes "MoGraph" (+"Techniques").

**Site (Super.so).** Site `b33bc539-6008-41c7-8abc-a12c5f415916`, página `/freebies/online-content/mograph-live`. Rodar `sync_page` depois de mexer no Notion.

**Blender do Nakan.** Mac, Blender 5.3. Módulo `bl_ext.user_default.nakan_mograph_live`. Para instalar uma Release pelo MCP do Blender:
1. Baixar o asset pela **API** (`https://api.github.com/repos/n4k4n/nakan-blender-addons/releases/assets/<id>`, headers `Accept: application/octet-stream` e um `User-Agent`). O link `releases/download` dá 404 logo depois do release.
2. Rodar `bpy.ops.extensions.package_install_files(filepath=..., repo="user_default", enable_on_install=True)`.
3. **Depois de reinstalar com o Blender aberto**, a ordem dos sub-painéis inverte. Re-registre as classes de `ui.py` em ordem para consertar (`unregister` reverso + `register`).

## 4. Testar

```
pip install bpy==5.3.*        # Blender como módulo (Python 3.13)
cd addons/mograph-live/tests/fuzz && python3 -I fz1.py        # 378 combinações effector × falloff
python3 -I fz_apply.py fz_ui.py fz_cloner.py fz_casc2.py ...  # um por vez
cd ../regression && python3 -I test_regress.py                # e os outros test_*.py
```

- Todos imprimem `bugs 0` / `BUGS 0` quando passam.
- `common.py` registra o addon e tem helpers: `grid_source`, `eff`, `fall`, `ov`.
- Se aparecer `ModuleNotFoundError: '<dynamic>'`, apague os `*.nbi`/`*.nbc` (cache do numba).
- QA no Mac: sempre numa **cena temporária** (ex. `NMG_QA`), apagada no fim. Nunca mexer nos objetos do Nakan sem ele pedir.

## 5. Arquitetura (resumo)

| Arquivo | Papel |
|---|---|
| `props.py` | Todas as propriedades: `NMG_ObjectSettings` (objeto MoGraph), `NMG_Effector`, `NMG_Falloff`, `NMG_SceneSettings`… Enums `EFFECTOR_KINDS`, `FALLOFF_SHAPES` (descrições = tooltips do menu +). |
| `ops.py` | Generate/Apply (`detect_source`), Bake, Realize, `NMG_OT_add_generator` (Fracture, Cloner, Vertices, Parts, Tracer, MoSpline), Outliner "MoGraph Apply". |
| `effector_ops.py` | Adicionar/remover/mover effectors e falloffs (cria Empties nos Helpers). |
| `source.py` | Lê a fonte e monta `Clones`: instâncias de GN, collection, texto, curva (`curve_samples`), vértices (`nmg_vertices`), partes (`nmg_parts`), pontos/Cloner (`layout_points`). |
| `runtime.py` | Estado por objeto (`rt(ob)`), traduz props → specs do engine (`effector_specs`, `falloff_specs`), `write_live`, handlers de frame/depsgraph, bake. |
| `output.py` | Modificador "MoGraph Output (automatic)" (node tree `.MoGraph Clones Output v10`): instâncias, Display Box/Points, ramo Deform. |
| `engine/pipeline.py` | Roda a pilha: snapshots para ReEffector, Group, Push Apart (warm start), effectors com estado, dinâmica. |
| `engine/effectors.py` | Matemática de cada effector. |
| `engine/falloff.py` | Shapes de falloff, blend entre camadas, contour, ID Cascade (Offset/Overlap/Ease/ID Offset). |
| `engine/noise.py` | Perlin 3D e **4D** (numba + numpy, paridade testada). `noise4_multi` é o caminho do Noise com W. |
| `engine/fast.py` | Kernels numba da passada única (Plain/Random…). |
| `engine/push_hull.py` | Push Apart por convex hull (inversa por cofator, aguenta escala 0). |
| `native.py`, `engine/voronoi.py` etc. | Fratura Voronoi própria. |
| `gn_nodes.py`, `marker.py` | Nodes de GN: MoGraph Mark, Read Clones (v3), Clone Info, Nearest Clone, MoGraph Field v2, MoGraph Effector v2 (W), Tracer, MoSpline, asset "Curve to hair shape" (`assets/curve_to_hair_shape.blend`). |
| `paint.py`, `curves_store.py` | Falloff Paint (pincel modal) e curvas desenhadas do contour. |
| `ui.py` | Painéis (ordem fixa por `bl_order`): Main, Generator, Effectors, Tracer and MoSpline, Dynamics, Bake, Output and Utilities. |

## 6. Desempenho medido (Mac do Nakan, 1.7.2)

- **Cloner Grid** com 10.648 clones, Plain com falloff Sphere animado, Random e Noise com W animado: **~1,7 ms/frame** do addon, ~3,5 ms/frame no passo de animação com desenho.
- **Vertices (Deform)** numa grade de 10.201 vértices, com Noise (W animado) e Inheritance para uma esfera com ID Cascade animado, junto com a cena acima: **~3,3 ms** do addon, **~6,3 ms/frame** no total com as duas.
- O Noise 4D com 7 canais custa ~0,35 ms para 10 mil clones (numba).
- **Pesados:** recálculo de **fratura** (segundos; Voxel pequeno com Watertight piora muito) e **Push Apart** com milhares de peças. São os candidatos naturais a otimizar.

## 7. Histórico recente (1.2 → 1.7.2)

- **1.2.x:** passada compilada (numba), nodes nativos MoGraph Field/Effector, Trails, Strength Attribute. Bug do Push Apart com falloff corrigido.
- **1.3.x:** Viewport Display (Full/Box/Points/Show %), falloff Paint, MoSpline, ReEffector, Torus/Capsule. Bateria de testes com 4 bugs corrigidos.
- **1.4.x:** curva como fonte, Inheritance para uma curva, Tracer automático e painel "Tracer and MoSpline".
- **1.5.0:** Tube com o asset "Curve to hair shape" do Nakan. ID Cascade passa a usar Offset em vez da timeline.
- **1.6.0:** **Apply** com detecção automática, **Vertices (Deform)**, Generators, Noise com **W** no lugar de Speed.
- **1.6.1:** painel sem textos explicativos.
- **1.6.2:** toda mesh vira Deform, mais o generator **Parts**.
- **1.6.3 / 1.6.4:** tooltips em tudo (inclusive por item nos menus) e ordem fixa dos painéis.
- **1.6.5:** Noise **4D de verdade** (o W não para mais nos inteiros) e fim dos limites de slider.
- **1.7.0:** **Cloner** de verdade (Linear/Grid/Radial/Honeycomb/On Points) copiando o próprio objeto.
- **1.7.1 / 1.7.2:** ID Cascade simplificado: Offset, **Overlap** (0 = um por vez, 1 = todos juntos), **Ease**, **ID Offset** (começa em outro clone e dá a volta), Last to First, Invert.

## 8. Pendências e ideias

- **Lego / brick fill:** fraturar ou preencher um objeto com peças de uma collection (modo sort). Foi proposto e o Nakan não confirmou.
- **Pincel do falloff Paint:** ainda não foi testado com mouse de verdade.
- **Ordem do Inheritance:** o Nakan comentou que queria que os pontos assumissem as novas posições "ponto a ponto, de acordo com os falloffs". Hoje o ID Cascade faz isso na ordem do ID. Cheguei a fazer um "Point by Point" no Inheritance, com a ordem dada pelo falloff, mas descartei: ele pediu a simplificação do ID Cascade na mesma hora. Se ele voltar a pedir, a ideia é ordenar os clones pelo peso do falloff (maior primeiro, empate pelo índice) e aplicar a mesma janela Offset/Overlap/Ease.
- **Otimização possível:**
  - fratura incremental ou em thread;
  - Push Apart com grade espacial mais agressiva;
  - juntar os `apply` dos effectors numa passada numba só. Hoje o overhead de Python é ~0,5 ms por effector com 10 mil clones.
- Notion: manter as páginas de estudo em dia quando a UI mudar (ID Cascade e Cloner mudaram na 1.7.x).
