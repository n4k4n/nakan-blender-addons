# Nakan MoGraph Live: passagem de bastão

Documento para quem continuar o desenvolvimento (outra conversa ou conta do Claude).
Estado em 03/12/2026, versão **1.8.0**.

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
- O Nakan **não quer Cloner/Matrix como objeto à parte**. Cloner fica só como **Generator**, com Linear/Grid/Radial/Honeycomb/On Points/**Volume** (o nome "Volume" foi pedido por ele; não "Object").
- **Ordem do painel** (pedido dele): Generator (com Tracer e MoSpline dentro), Effectors, Dynamics, Bake, Output. Os sub-painéis viraram *layout panels* (`layout.panel()`) dentro do `NMG_PT_main`: a ordem é a do código. Não volte para sub-painéis com `bl_parent_id`: o Blender guarda a ordem deles no .blend e embaralhava a cada arquivo.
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
3. (Até a 1.7.2 a ordem dos sub-painéis invertia ao reinstalar; desde a 1.8.0 é um painel só, não precisa mais re-registrar.)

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
| `ui.py` | Um painel (`NMG_PT_main`) com seções `Sec_*` desenhadas por `draw_section` (layout panels): Generator (+ Tracer and MoSpline aninhado), Effectors, Dynamics, Bake, Output and Utilities. |
| `engine/fill.py` | Cloner > Volume: winding number generalizado (folhas + dipolo, numba) e a grade. Também usado pelo effector/falloff Volume para dentro/fora. |

## 6. Desempenho medido (Mac do Nakan, 1.7.2)

- **Cloner Grid** com 10.648 clones, Plain com falloff Sphere animado, Random e Noise com W animado: **~1,7 ms/frame** do addon, ~3,5 ms/frame no passo de animação com desenho.
- **Vertices (Deform)** numa grade de 10.201 vértices, com Noise (W animado) e Inheritance para uma esfera com ID Cascade animado, junto com a cena acima: **~3,3 ms** do addon, **~6,3 ms/frame** no total com as duas.
- O Noise 4D com 7 canais custa ~0,35 ms para 10 mil clones (numba).
- **Pesados:** recálculo de **fratura** (segundos; Voxel pequeno com Watertight piora muito) e **Push Apart** com milhares de peças. São os candidatos naturais a otimizar.

## 6b. Coisas não óbvias da 1.8.0

- **Releitura da fonte por frame:** `runtime._source_changed_this_frame` olha o depsgraph do `frame_change_post`, que só lista o que depende do tempo. Fonte GN parada não é relida (`r.time_dep_own` separa "anda sozinho" de "a fonte anda"). Em render (`depsgraph.mode != "VIEWPORT"`) sempre relê.
- **Noise 4D:** `_xyz_prepared` guarda o hash XYZ dos 8 cantos por clone (chave: id do array + crc dos pontos + escala + seeds); por frame só entra o W (`_w_pass_nb`).
- **Push Apart:** broad phase é `sap_pairs` (sweep and prune compilado, raio por peça); o narrow guarda o último eixo separador por par (`bwarm`).
- **Push Apart (Stabilize > 0) é determinístico:** `Pipeline.push_hist[frame][idx]` guarda o estado de cada frame; o frame N parte do N−1 (`_push`, src "seq"); sem o N−1 o runtime faz pré-roll (`push_sequential`, `preroll(push=True)`). Editando (slider, até `PREROLL_DEFER` depois) usa a última avaliação (src "edit") e marca `preroll_pending` para refazer certo ao soltar. Stabilize 0 = do zero a cada frame. Teste: `fz_pushwarm.py`.
- **Relaxamento do warm start:** só os clones PARADOS relaxam (× `WARM_KEEP` 0,6) quando outros se mexem. Relaxar todos dobrava o custo numa grade com Noise (todo mundo voltava a se sobrepor).
- **Falloff segue os clones:** `EffectorSpec.follow` (prop `falloff_follow`, ligado em effectors novos): o falloff mede `pos` atual em vez de `rest_pos`. O falloff Object e o effector Volume são um `GeoField` (callable em `FIELD_DATA`, avaliado nos pontos pedidos; distância e winding compilados em `engine/fill.py`). VERTEX_MAP e CURVE continuam no rest. Também seguem: falloffs do Push Apart (`_push(follow=)`), da Dinâmica (`DynParams.follow`, prop `dynamics.falloff_follow`, ligado em objetos novos por `output.create_output_object`) e a imagem/cor do Shader. Noise e Formula continuam amostrando no rest (o cache XYZ do Noise depende disso). Teste: `fz_follow2.py`.
- **Read Clones v4** (`marker.get_reader`, `_READER_VERSION = 4`): input Effector (string) → output Weight = Named Attribute("w_" + nome). Por isso `runtime.passthrough` grava o peso também como `w_<nome exato>` (`r.weight_raw`). Teste: `fz_reader.py`.
- **Busca de vizinhos do Push Apart:** `neighbor_pairs` escolhe `grid_pairs` (grade numba, tamanhos parecidos) ou `sap_pairs` (tamanhos muito variados). Margem da lista ≤ maior raio; `MAX_PAIRS` (3 M) → `PushStats.too_dense` e aviso no painel. Hulls > 32 vértices simplificados (`hulls.simplify_points`). `fill_scale` escala o Distance dos Push Apart (`_fill_scale_changed`). Teste: `fz_pushdense.py`.
- **Cloner de collection:** num MoGraph de collection, Generator > Cloner usa `clone_mode = COLLECTION`; "Back to Collection" (kind VERTICES sem source_object). Variante `SORT` com `sort_axis`. Teste: `fz_collvol.py`.
- **Teste de pilhas:** `fz_stack.py` (NMG_SEED, NMG_TRIALS): pilhas aleatórias de 2–4 effectors; NaN, tocar = pular, sem tremer.
- **Saída v11:** no Deform as instâncias continuam (um vértice invisível por clone: Read Clones/Tracer leem por elas), sempre no modo 0; quem obedece Full/Box/Points é a malha deformada (`disp_mode_raw`).
- **Cache do numba nos testes:** `fz_w.py` carrega `noise.py` com outro nome de módulo; ele usa `NUMBA_CACHE_DIR` temporário para não quebrar os outros.
- **Inheritance > Match** (`inherit_match`, INDEX | NEAREST): `engine/match.py::match_relative(S, T)` normaliza as duas nuvens pela própria caixa ([-1,1] por eixo) e atribui em ordem aleatória fixa (seed 0) o lugar livre mais perto, com no máximo ceil(n/m) clones por lugar (grade + anéis Chebyshev, numba). Cache por (n, m, crc dos pontos). Custo: ~90 ms para 27k clones, uma vez. Teste: `fz_match.py`.
- **Painel:** cada seção de `SECTIONS` é desenhada dentro de `layout.box()` (todas iguais). O Nakan achou feio o fundo alternado. A cor do contorno vem do tema (User Interface > Box) e o addon não mexe no tema dele.
- **Recarregar o addon no Mac:** `addon_utils.disable`, apagar `sys.modules` de `bl_ext.user_default.nakan_mograph_live*` e depois `enable`. Só disable/enable mantém os módulos antigos na memória.
- **Tube completo** (`ui.draw_tube`): o painel desenha todas as entradas `Tube: *` do modificador Tracer/MoSpline/Trail em layout panels iguais aos do 'Curve to hair shape'. O liga/desliga do painel fica no cabeçalho, e `_TUBE_ONLY_IF` esconde o que não vale no modo atual. Teste: `fz_tube.py`.
- **Generator > Trail** (`marker.NMG_OT_add_trail`, kind `TRAIL`, `node_group["nmg_kind"]`): lê `Read Clones > Trails`, remove curvas de comprimento < 1e-5, vira a curva (raiz no clone) e usa raio = clamp(comprimento / (2 × Scale)). Esse raio evita que o cap Round do hair shape exploda com Tip Radius 0 numa curva curta. **Whole Path** (`trail_full`, `props.trail_length`) pega do frame inicial da cena até o atual. A seção "Curves" junta Tracer, MoSpline e Trail. Teste: `fz_trail.py`.
- **GN só com pontos:** `_clones_from_vertices` cai em `read_points` (nuvem de pontos), e o Apply mostra "Clone Each Point". Se a fonte passar a gerar instâncias, `build_clones` remove `nmg_vertices` e o MoGraph vira um clone por instância. Teste: `fz_gnpoints.py`.
- O Generator não tem mais a linha de botões Fracture/Cloner/Parts; agora só existe o menu **+**.

## 7. Histórico recente (1.2 → 1.8.0)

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
- **1.8.0:** **Cloner > Volume** (preencher volume, qualquer malha lida como sólida, Stagger, Shell), painel com ordem fixa e Tracer/MoSpline dentro do Generator, Display Points/Box no Deform, **ID Cascade > Order = Falloff** (o "ponto a ponto" do Inheritance), Volume effector robusto, **Inheritance > Match: Nearest**, seções do painel em quadros, Tube completo, Generator > Trail (Whole Path), Apply em GN só com pontos, pincel do Paint segue a viewport sob o mouse, otimizações (fonte GN parada, Noise 4D, Random, Push Apart).

## 8. Pendências e ideias

- **Pincel do falloff Paint:** a lógica (viewport sob o mouse, pincelada, borracha) tem teste (`fz_paint.py`), mas ainda falta testar com mouse de verdade no Mac.
- **Cloner > Volume com collection:** hoje preenche com o Clone Object/Collection do Cloner (variação Random/Sequence vale). Ideias: modo Surface (só na casca, aleatório), Jitter.
- **Otimização possível:**
  - fratura em thread (hoje ~1 ms por peça, numa fila Python por célula);
  - narrow phase do Push Apart (SAT) ainda domina com milhares de peças;
  - a 1ª execução depois de instalar compila o numba (~20 s com fratura grande); dá para pré-aquecer em background no `register`.
- `tests/regression/test_migrate.py` precisa de `old_tracer.blend`, que não está no repositório/zip.
- Notion: manter as páginas de estudo em dia quando a UI mudar (ID Cascade e Cloner mudaram na 1.7.x).
- **NeXus (INSYDIUM)**: o Nakan perguntou, só por curiosidade, como entregar os clones para gravidade e rigid bodies. Resposta: **Realize** (objetos reais) → rigid body do Blender ou nxRigidBody (Beta; aceita Empty com *Each Child Is a Body*). A outra saída é usar os pontos do MoGraph como emissor (One per Element), perdendo rotação, escala e peça. Ideias, se ele pedir: Realize com filhos de um Empty e/ou rigid body já ligado; passar a velocidade de cada clone no frame da entrega. Nada foi implementado nem testado com o NeXus.
- **Crash do Blender ao criar arquivo novo pelo splash:** a causa é o addon **Light Wrangler** (`unregister_keymaps` durante o `disable_all`), não o MoGraph. O Nakan foi orientado a atualizar o addon ou avisar o desenvolvedor.
- **Ideias pendentes:** o Realize poderia criar filhos de um Empty para o nxRigidBody do NeXus e passar a velocidade de cada clone. O cabeçalho do Generator ainda diz "Vertices (Deform)" quando a fonte é só pontos.
