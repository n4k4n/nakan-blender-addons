# MoGraph Live: resumo da sessão de 03/12/2026 (1.7.2 → 1.8.0)

Leia junto com o `HANDOFF.md`, que está atualizado dentro do zip do código (`addons/mograph-live/HANDOFF.md` no repo). As regras do Nakan continuam valendo. A conversa é em português, a interface do addon em inglês.

## 1. Estado agora

- A **versão 1.8.0** está pronta: manifest, CHANGELOG e HANDOFF atualizados.
- Ela está **instalada e rodando no Blender do Nakan** (Mac, 5.3). Foi aplicada como patch, arquivo por arquivo e com conferência de hash, direto em `~/Library/Application Support/Blender/5.3/extensions/user_default/nakan_mograph_live`, recarregando o addon pelo MCP do Blender.
  - Backup da 1.7.2: `~/Library/Application Support/Blender/5.3/nakan_mograph_live_1.7.2_backup`.
  - O código instalado é idêntico ao do zip `nakan_mograph_live-1_8_0-macos_arm64.zip`.
- **Ainda não publicado:**
  1. **GitHub:** nesta sessão o push no repo `n4k4n/nakan-blender-addons` foi negado por permissão. Falta copiar o código do zip para `addons/mograph-live/`, fazer commit e push na `main`. O workflow gera a Release `mograph-live-v1.8.0`. Os testes novos (`tests/fuzz/fz_*.py` listados abaixo) também vão no commit.
  2. **Notion:** atualizar os 3 links de Download da página "MoGraph Live" (Freebies) e as páginas de estudo que mudaram: Cloner (novo modo Volume), ID Cascade (Order: ID / Falloff / Random), painel, Read Clones, Follow Clones. O conector do Notion estava com a conexão incompleta.
  3. **Site Super.so:** `sync_page` depois do Notion.
- Os 3 zips por plataforma (Mac, Windows, Linux) desta entrega foram montados com o próprio `build_releases.build_split_extension`. O de Linux foi testado instalando num Blender limpo: registra e liga o numba.

## 2. O que mudou na 1.8.0

**Pedidos do Nakan**
- **Painel com ordem fixa:** Generator (com Tracer e MoSpline dentro), Effectors, Dynamics, Bake, Output.
  - Antes eram sub-painéis com `bl_parent_id`, e o Blender guarda a ordem deles no .blend, então embaralhava a cada arquivo. Agora são *layout panels* dentro de `NMG_PT_main`.
  - **Não volte para sub-painéis.**
- **Cloner > Volume** (o nome é escolha dele, não "Object"): preenche o volume de outro objeto.
  - Usa winding number (`engine/fill.py`, numba), então lê como sólida qualquer malha: aberta, non-manifold, em partes ou com normais invertidas.
  - Opções: Spacing, Stagger, Shell, Rotation e Scale.
  - **O Scale manda no espaçamento:** passo = Spacing × Scale. Clone menor = mais clones, sempre encostados. Foi pedido dele.
  - O cache não depende de posição e rotação: mover ou animar o Fill Object não refaz o volume.
- **Display Points/Box no Vertices (Deform):** Points mostra só os vértices, Box mostra a caixa da malha. As instâncias continuam como um vértice invisível por clone, porque o Read Clones e o Tracer leem por elas.
- **ID Cascade > Order:** ID / Falloff (ponto a ponto pelo peso das camadas acima, para o Inheritance) / Random (com Seed).
- **Falloffs recolhíveis:** `panel_prop` com `show_expanded`.
- **Weight Dots:** liga/desliga também em Output > Viewport Display. São os pontinhos azul→amarelo com o peso do falloff, e ele achou que eram instâncias.
- **Follow Clones:** o falloff mede o clone onde ele está, depois dos effectors de cima, como no C4D.
  - Effectors novos já vêm com isso ligado. Os de arquivos antigos ficam como estavam e mostram uma seta para trás na lista; clicar liga.
  - Vale também para os falloffs do Push Apart, da Dynamics (`dynamics.falloff_follow`, ligado em objetos novos) e para a imagem e cor do Shader.
  - O effector Volume e o falloff Object viraram `GeoField`: calculam nos pontos pedidos, com distância compilada.
  - **Noise e Formula continuam medindo a posição original de propósito** (o cache XYZ do Noise depende disso).
- **Read Clones v4:** campo **Effector** (nome do effector) e saída **Weight**. Cada peso também é gravado como `w_<nome exato>` (ex.: `w_Plain 2`), além de `w_plain_2`. A saída **Instances** sempre trouxe os clones de verdade com todos os atributos; ele só não estava usando.

**Bugs encontrados e corrigidos**
- **Push Apart acumulava empurrão.** O warm start só afasta. Clones voando por dentro de outros já pousados os deixavam deslocados para sempre (na cena dele, 8 m contra 0,2 m). Agora só os clones **parados** relaxam (× `WARM_KEEP`) enquanto outros se mexem. A primeira tentativa, relaxar todos, dobrava o custo numa grade com Noise; isso foi medido e corrigido.
- **O frame dependia do caminho.** Tocar, pular ou renderizar dava resultados diferentes (0,96 m). Agora há `push_hist` por frame e pre-roll como no Delay/Spring, o que deixa o resultado determinístico. Com Stabilize 0, cada frame é calculado sozinho. Durante edição de slider usa um atalho e refaz ao soltar.
- **Volume effector/falloff errava dentro e fora** com malha aberta ou normais invertidas. Agora usa winding number.
- **Pincel do Paint:** segue a 3D View sob o mouse (o Nakan usa duas viewports), deixa a sidebar receber os cliques e desenha o círculo só na viewport certa. **Ainda não foi testado com mouse de verdade.**
- **Fill Object animado, shape keys na fonte e GN que lê objetos animados** não atualizavam no playback. Corrigido.

**Depois da pausa (12h50)**
- **Cloner de collection:** um MoGraph aplicado numa collection agora aceita Generator > Cloner. Ele clona os objetos dela, e o Volume preenche outro objeto com eles. Há o botão **Back to Collection** para voltar. Modo novo **Sort**: faixas ao longo de um eixo (X/Y/Z ou invertido), pedido dele.
- **Push Apart em volume grande:** a cena dele (29 mil clones, Distance maior que os clones) levava 2 s por atualização. Mudanças:
  - busca de vizinhos por grade compilada;
  - margem menor na lista de vizinhos;
  - hulls com mais de 32 vértices simplificados;
  - aviso no painel quando o Distance é grande demais;
  - o Distance acompanha o Scale do Volume.
  Resultado: 0,16 s por atualização. O `test_pushfall` mudou um número num caso impossível (4 clones presos numa grade, não converge em nenhuma versão); a versão nova deixa menos sobreposições.

**Performance** (medida no Mac dele)
- Fonte GN parada não é mais relida a cada frame (`_source_changed_this_frame` usa o depsgraph do `frame_change_post`).
- Noise 4D ~2× mais rápido: hash XYZ em cache, por frame só entra o W.
- Os valores do Random ficam guardados entre frames.
- Push Apart: sweep-and-prune compilado (`sap_pairs`) e eixo separador reaproveitado de uma iteração para a outra (warm start do SAT).
- Grade de 1.728 cubos com Noise e Push Apart: 21 ms/frame. Grade de 10 mil clones com Noise W: 1,0 ms/frame.

## 3. Testes

Rodar como no HANDOFF (`pip install bpy==5.3.*` e `python3 -I <teste>`). Testes novos em `tests/fuzz/`:

| Teste | Cobre |
|---|---|
| `fz_display.py` | Display Full/Box/Points no Deform |
| `fz_fill.py` | Cloner > Volume |
| `fz_order.py` | ID Cascade > Order (Falloff, Random) |
| `fz_dyn.py` | Releitura da fonte e Fill animado |
| `fz_paint.py` | Lógica do pincel do Paint |
| `fz_volfield.py` | Volume effector com malha aberta e invertida |
| `fz_follow.py`, `fz_follow2.py` | Follow Clones (effectors, Push Apart, Dynamics, Shader) |
| `fz_pushwarm.py` | Push Apart sem acúmulo, tocar = pular, sem tremer |
| `fz_stack.py` | Pilhas aleatórias de 2–4 effectors (`NMG_SEED`, `NMG_TRIALS`) |
| `fz_reader.py` | Read Clones v4 (Weight, Instances) |

- **Tudo passa.** A exceção é `regression/test_migrate.py`, que precisa de `old_tracer.blend` (não está no repo).
- `test_tracer.py` depende do `channels.blend` que o `test_channels.py` gera: rode o channels antes.
- `fz_w.py` usa `NUMBA_CACHE_DIR` temporário. Se aparecer `ModuleNotFoundError: '<dynamic>'` em outro teste, apague os `*.nbi`/`*.nbc`.

## 4. A cena atual do Nakan (arquivo sem salvar)

- **`Cube_MoGraph`:** Cloner > Volume do Suzanne (Spacing 2), com três effectors, todos com Follow ligado:
  - **Plain 1:** sobe 12,63 m, com ID Cascade Random e Invert.
  - **Plain 2:** escala 0, com falloff Box e **Invert ligado**. Ele queria zerar os clones de dentro da caixa; foi avisado para desligar o Invert.
  - **Push Apart:** distance 0,053.
- **`Cube_MoGraph_Reader.001`:** passei a ligação para **Instances** e coloquei Effector = "Plain 2". Avisei que os clones aparecem em dobro enquanto o `Cube_MoGraph` estiver visível.
- **QA:** sempre numa cena temporária (`NMG_QA`), apagada no fim. Ao enquadrar a vista na QA, a viewport grande dele mudou; recoloquei a vista no cubo dele.

## 5. Próximos passos sugeridos (conversados com ele)

1. **Cloner > Surface:** distribuição na superfície com contagem e seed, e também por arestas e centros de polígono. É a maior lacuna frente ao Cloner Object do C4D.
2. **Blend entre clones** (como o Blend do Cloner do C4D).
3. **Dinâmica com conectores** (molas, dobradiças, quebra).
4. **Pré-aquecer o numba** no `register`: a primeira fratura grande depois de instalar compila (~20 s).
5. **Pre-roll do Push Apart:** pular a frio custa (1,2 s para 59 frames de 1.728 cubos). Dá para mostrar algo na hora e completar depois, como já é feito na edição.
6. Testar o pincel do Paint com mouse de verdade.

## 6. Dica: instalar no Mac dele sem Release

Sem push nem acesso à pasta do Mac, o caminho que funcionou nesta sessão foi este:
1. Gerar um `diff -ruN` só dos arquivos mudados.
2. Mandar em base64 + zlib por `execute_blender_code`.
3. No Mac, conferir os hashes antes, aplicar com `/usr/bin/patch -p1` e conferir os hashes depois.
4. Recarregar o addon: `addon_disable`, apagar `sys.modules` de `bl_ext.user_default.nakan_mograph_live*` e `addon_enable`.

Com o Release publicado, volte ao método do HANDOFF (baixar o asset pela API e `package_install_files`).

## Depois do resumo
- **Inheritance > Match** (Index | Nearest), em `engine/match.py`: as duas nuvens são normalizadas pela própria caixa e cada clone pega o lugar livre mais perto do mesmo ponto relativo, com no máximo ceil(n/m) clones por lugar. Usa numba e cache. Leva ~90 ms para 27k clones e só roda uma vez. Teste: `tests/fuzz/fz_match.py`.
- **Painel**: cada seção fica no próprio quadro com contorno, todas iguais (o Nakan achou feio o fundo alternado).
- Instalado no Mac via patch, com md5 conferido. Recarregar o addon exige limpar `sys.modules`, porque só disable/enable mantém os módulos antigos.
- **NeXus**: foi só uma conversa, nada implementado. Ver HANDOFF §8.
- **Estado final**: o Mac do Nakan está com a mesma versão dos zips (1.8.0 + Match + quadros no painel). Todos os testes relacionados passaram (fz_match, fz_order, fz_ui, fz1, fz_follow, test_channels, test_tracer, fz_stack seed 9).
- **Ainda não publicado** (faltou permissão): push no GitHub e Release mograph-live-v1.8.0, páginas do Notion, sync do Super.so.
- **Tube completo no painel** (`ui.draw_tube`): o painel agora mostra todas as entradas `Tube: *` do modificador Tracer/MoSpline, em layout panels iguais aos do 'Curve to hair shape'. O liga/desliga de cada painel fica no cabeçalho, e `_TUBE_ONLY_IF` esconde entradas de outro modo (ex.: Merge Distance só com Merge ligado). Round Corners/Resolution do Tracer são opcionais e não acusam "Old version". Teste: `fz_tube.py`. Instalado no Mac.
- **Crash ao abrir o Blender (15:28)**: era o addon **Light Wrangler** (`unregister_keymaps` num `disable_all` do File > New). O MoGraph não tem nada a ver.
- **Generator > Trail** (`marker.NMG_OT_add_trail`, kind `TRAIL`): é um objeto à parte que lê `Read Clones > Trails`, vira a curva (raiz no clone) e passa pelo tubo do hair shape. Ao ser criado, liga `trail_frames` = 20 no MoGraph se estiver em 0. É reconhecido por `node_group["nmg_kind"] == "TRAIL"`. A seção virou "Curves". Teste: `fz_trail.py`.
- Saiu do Generator a linha de botões Fracture/Cloner/Parts; agora só existe o menu **+**.
- **Trail**: o tubo inchava porque o cap Round do hair shape, com Tip Radius 0, extrapola o raio pela inclinação, e numa curva quase sem comprimento isso explode. Agora o raio do rastro = clamp(comprimento / (2 × Scale)), e curvas com comprimento < 1e-5 são removidas. Opção nova **Whole Path** (`trail_full`, via `props.trail_length`): o rastro vai do frame inicial da cena até o atual.
- **GN só com pontos**: o Apply passa a tratar a nuvem de pontos como fonte de vértices (`_clones_from_vertices` cai em `read_points`), com o rótulo "Clone Each Point". Antes dava "No pieces found". Teste: `fz_gnpoints.py`.
- Um MoGraph criado em modo pontos/vértices passa sozinho para instâncias quando a fonte começa a gerar instâncias (`build_clones` remove `nmg_vertices`).

## Estado final (16:35)
- O Mac do Nakan está com a mesma versão dos zips: 1.8.0 + Match Nearest + painel em quadros + Tube completo + Trail/Whole Path + GN só com pontos + troca automática para instâncias.
- Testes que passaram: fz_match, fz_tube, fz_trail, fz_gnpoints, fz_ui, fz1, fz_display, fz_reader, fz_order, fz_follow, fz_stack (seed 9), test_channels, test_tracer, test_v11.
- Ainda não publicado (faltou permissão): push no GitHub e Release mograph-live-v1.8.0, páginas do Notion, sync do Super.so.
- Para instalar no Mac sem Release, use o método de patch (§6). Recarregar o addon exige limpar `sys.modules`.
