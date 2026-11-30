# Changelog

## 0.16.0 — Canais, Cascata por ID e Tracer
- Node "NMG Marcar MoGraph" ganhou **Principal** e **Canal**. Vários nodes no mesmo GN
  (juntados com Join Geometry) marcam grupos diferentes: as marcadas com Principal viram
  os clones; as outras ficam guardadas como alvo no seu Canal e não aparecem.
  Arquivos com o node antigo são atualizados ao abrir (Principal ligado = comportamento de antes).
- Inheritance → **Canal da fonte**: cada clone vai para a instância alvo do Canal com o mesmo ID
  (sem par pelo ID, usa a ordem). Os alvos acompanham animações do GN, no Live Edit e no bake.
- Falloff **Cascata por ID**: um clone depois do outro, na ordem do ID, com Início, Espaçamento e
  Duração em frames (espaçamento menor que a duração = movimentos sobrepostos) e opção do último
  ao primeiro. Já vem com Contorno Smooth.
- Node **NMG Tracer** e botão "Criar Tracer" (Saída e utilidades): curva pelos clones na ordem do
  ID, suave ou em retas com cantos arredondados, Início/Fim para desenrolar, Fechar e Espessura (tubo).

## 0.15.2
- Escala uniforme: o painel mostra um campo só (era o único que valia); o cadeado ao lado libera X, Y e Z, que começam com o valor de X.

## 0.15.1
- Bakes de versões anteriores continuam aparecendo com o node tree novo (máscara de slots invertida: ausente = vivo).

## 0.15.0 — Integração com Geometry Nodes
- Atributos do GN passam para os clones: cor, floats, vetores, inteiros e booleanos das instâncias
  (ou dos pontos do Cloner) chegam nas instâncias do MoGraph, no Live Edit e no bake.
  O atributo "color" do GN é a cor inicial; effectors com Cor misturam a partir dela.
- Field "Atributo do GN" aceita qualquer nome de atributo (cor usa o brilho, vetor o comprimento).
- Quantidade variável no tempo: clones identificados por ID (node de marcação, atributo id do GN
  ou índice). Quem continua existindo mantém a memória (Delay/Spring/Freeze); o bake guarda um
  slot por ID e esconde os que não existem em cada frame.
- Effector Geometry Nodes: um node group seu age nos clones dentro da pilha (um ponto por clone
  com position, rotation, scale, color, weight, rest_position, clone_index, id). Entradas do
  node group aparecem no painel. Botão cria um node group de exemplo.
- Node "NMG Ler Clones" e botão "Usar em outro Geometry Nodes": o resultado do MoGraph em
  qualquer GN, como instâncias ou pontos com rotation/scale/color/atributos.
- Peso de cada effector vira atributo nas instâncias (w_<nome do effector>).
- Field "Geometria": distância até a superfície/volume de um objeto (inclusive malha gerada no GN).
- Live Edit: arrastar slider com histórico (Delay/Freeze…) não recalcula a cena a cada passo.
- Node tree de saída v7 (migração automática). Aviso de hull achatado corrigido.

## 0.14.0 — Cor por clone, Inheritance e Live Edit mais fluido
- Cor por clone: opção "Cor" em cada effector (pelo peso/Field). Shader usa as cores da
  imagem, Random cores aleatórias, Step degradê. No material: Attribute (Instancer) "color".
  A cor vai junto no bake. Node tree de saída v5 (migração automática).
- Effector Inheritance: herda posição/rotação/escala de outro objeto MoGraph (morph entre
  arranjos) ou leva os clones para os vértices de uma malha (formar um logo). Strength/falloff
  fazem a transição. Herança circular não trava.
- Live Edit: com Delay/Spring/Freeze/dinâmica num frame avançado, arrastar um slider não
  refaz mais o histórico a cada passo; mostra na hora e refaz 0,3 s depois de soltar.

## 0.13.0 — Fields, novos effectors e node de marcação do GN
### Fields (camadas de falloff)
- Novas camadas: Random (por clone), Fórmula, Textura (imagem projetada por um Empty de imagem),
  Atributo do GN, Freeze (o que foi atingido fica) e Decay (rastro que some aos poucos).
- Remapear por camada: Contorno (Smooth, Ease In/Out, Degraus, Onda) e faixa Mín/Máx.
- Freeze/Decay têm memória entre frames (pré-roll no Live Edit, bake por frame).
### Effectors
- Shader (imagem controla Position/Rotation/Scale), Formula (fórmula por clone) e
  Time (valores por segundo, gira sem keyframes).
- Fórmulas seguras: só matemática (nada de código vindo de um .blend de terceiros).
### Node de marcação no Geometry Nodes
- "NMG Marcar MoGraph": Seleção (quais instâncias viram clones), ID (ordem da cascata) e
  Peso (camada de Field "Atributo do GN"). Botão no painel coloca o node antes do Group Output.
- As instâncias não marcadas e a geometria normal do GN continuam aparecendo no objeto MoGraph.
- Node tree de saída v4 (migração automática).

## 0.12.1
- Aviso do Live Edit mostra a contagem quando há mais de 2 objetos.

## 0.12.0 — Escala e detalhes da fratura
### Escala
- Push Apart: fase fina compilada numa passada só + solver Gauss-Seidel nos contatos.
  20 mil clones: de 13 s (sem convergir) para ~0,5 s convergido.
- Fratura: cada célula só corta os triângulos que tocam nela; células internas não
  testam dentro/fora; vizinhos limitados (memória não explode com milhares de pedaços);
  dentro/fora por raio em grade para malhas fechadas; todos os núcleos do processador.
- Refazer a fratura reescreve as malhas existentes no lugar (criar/apagar milhares de
  datablocks era o maior custo). 8 mil pedaços: refratura de 51 s para 13,6 s (2 núcleos).
### Detalhes da fratura (painel Gerador → Detalhes)
- Ruído no corte: faces internas onduladas; o calombo de um pedaço encaixa na cavidade do
  vizinho (volume conservado). Escala e Resolução ajustáveis; arestas vivas no contorno.
- Agrupar células (clusters): pedaços maiores e irregulares, fechados, inclusive com Gap.
- Concentrar em: pedaços menores perto de um objeto (ponto de impacto), com Raio e
  Densidade longe. Mover o objeto refaz a fratura no Live Edit.

## 0.11.1
- Corrigido (Blender 5.x): a timeline e as edições da fonte não atualizavam saídas novas no Live Edit,
  e o aviso "● LIVE EDIT" e os pontos de peso não apareciam no viewport.
- Aplicar um preset de texto liga o Live Edit automaticamente.

## 0.11.0 — Fase 9: Texto / Logo
- Novo gerador **Texto / Logo**: separa por Letra, Palavra, Linha, Ilha ou Inteiro.
  Pingos, acentos e vírgulas ficam junto da letra. Clones em ordem de leitura (Step/Delay = cascata).
- Mantém extrude, bevel e materiais do texto. O objeto Texto original continua editável:
  mudar o texto no Live Edit refaz as partes.
- Opção **Fraturar cada parte** (motor compilado). Texto plano é engrossado automaticamente.
- Presets de transição com Empty de varredura animado: Montar a partir de pedaços,
  Estilhaçar e remontar, Dissolver em pedaços (início e duração ajustáveis).
- Rótulo do tipo de gerador no cabeçalho do painel Gerador.

## 0.10.0 (painel reorganizado)
- Painel em subpainéis recolhíveis (Gerador, Effectors, Dinâmica, Bake, Saída e utilidades).
- Push Apart virou um effector da pilha (pode ficar em qualquer posição e ter mais de um).
  Objetos antigos migram sozinhos (Random Rotation antigo vira um effector Random).
- Fratura é só um dos tipos de gerador (Objeto/GN, Collection, Pontos, Fratura); os parâmetros
  dela ficam no subpainel Gerador. Fraturas novas já vêm com um Push Apart (Distance 0).

## 0.9.0 (Fase 6: dinâmica simples)
- Dinâmica no fim da cadeia (effectors → Push Apart → Dinâmica): gravidade, chão (altura ou
  objeto plano), quique, atrito, arrasto, colisão entre pedaços pela forma real (Push Apart
  compilado) e "dormir" quando parados.
- Ativação por falloff (ex.: plano Linear animado solta os pedaços ao passar) ou tudo no 1º frame.
  Ao soltar: velocidade herdada do movimento, explosão para fora, aleatória e giro.
- Integração PBD (velocidade = deslocamento conseguido): pilhas em repouso param de verdade.
- Mesmo histórico do Delay/Spring: tocar, scrub com pré-roll e bake dão o mesmo resultado.

## 0.8.0 (Fase 4: Delay / Spring)
- Effectors com memória entre frames: Delay (atraso exponencial) e Spring (mola com Rigidez e
  Amortecimento: overshoot e balanço). Seguem o resultado dos effectors acima deles; posição,
  rotação e escala separadas; falloff próprio.
- Histórico por frame: tocar = um passo por frame; pular/scrubbar = pré-roll automático desde o
  frame inicial (mesmo resultado que tocar em sequência). Editar algo invalida o histórico;
  a animação tocando não.
- Bake sequencial já carrega o estado (bake = tocar).

## 0.7.1
- Corrige: com o Motor Nakan (e pedaços de ilhas), se o objeto original não estava na origem do
  mundo, os pedaços apareciam deslocados pela posição dele. Objetos existentes se corrigem sozinhos
  (refaça o bake dos que estavam bakeados).

## 0.7.0 (Fase 3: falloff + effectors)
- Pilha de effectors (reordenável, liga/desliga): Plain, Random, Noise (animado), Step, Target
  (aponta um eixo para o alvo e/ou atrai). Strength e falloffs próprios em cada um.
- Falloff: Infinito, Esfera, Caixa, Cilindro, Cone, Linear (plano de varredura) e Noise.
  Formas com área criam um Empty com o desenho certo: mova, escale e anime no viewport.
  Combinação Max/Add/Subtract/Multiply/Min, Suavidade, Inverter, Peso.
- Push Apart com falloff: a Distance vira por clone, e clones com peso 0 ficam fixos
  (varredura de explosão estilo C4D: anime o Empty Linear).
- Escala dos effectors entra na colisão do Push Apart.
- Visualização de peso no Live Edit (pontos azul → amarelo) para o falloff do effector selecionado.
- Bake detecta Empties/alvos animados e ruído animado.
- Painel: aviso da saída para GN em duas linhas.

## 0.6.0 (entrada e saída universais para Geometry Nodes)
- Fonte "Pontos" (Cloner): clona um objeto ou uma collection nos pontos de qualquer objeto
  (pontos do GN, vértices de malha, pontos de curva). Variação Random / Sequência / Atributo
  (instance_index ou piece_index). Usa os atributos rotation e scale dos pontos; opção Alinhar à normal.
  Mudou o GN (densidade, forma)? Os clones atualizam ao vivo.
- Saída para GN: as instâncias do objeto MoGraph levam piece_index e clone_index; "Só pontos"
  entrega pontos com rotation, scale, piece_index e clone_index para outro GN instanciar.
  Uso: Object Info → objeto MoGraph.
- Node tree de saída v3 (migração automática).

## 0.5.0 (fratura em tempo real)
- Fratura compilada (numba): célula Voronoi como poliedro convexo + corte só da superfície +
  tampas mínimas montadas no fim (face da célula ∩ interior da malha). Células em paralelo.
  Cubo 64 pedaços: 162 → 14 ms; Suzanne 43k faces: 20 s → 1,3 s. Volumes exatos, pedaços fechados.
- Tampas com ear clipping próprio que mantém vértices colineares (sem rachaduras) e aceita furos.
- Sementes testadas em lotes só até Max Pieces; malha fonte (e Watertight) em cache entre atualizações.
- Objetos-pedaço reaproveitados ao refazer a fratura (só troca a malha).
- Hull de colisão = a célula cortada pela caixa do pedaço (poucos vértices): Push Apart da Suzanne 63 → 24 ms.
- Sem espera após o slider quando a fratura leva < 50 ms.
- Sem numba, continua o motor bmesh.

## 0.4.0 (Push Apart unificado + motor compilado)
- Explosion removido: o Push Apart faz tudo com um slider só, Distance (folga entre as formas).
  Distance 0 = como estão; aumentar abre folgas iguais (explosão). Strength sumiu; as
  iterações são automáticas (param ao chegar na Distance).
- Eixos X/Y/Z no Push Apart: Both / Positive / Negative / Off + Influence.
- Colisão pela forma real (convex hull, teste de eixo separador). Modo Esfera continua em Avançado.
- Random Rotation + Seed no Push Apart (vão para o effector Random na Fase 3).
- Motor compilado (numba) empacotado na extensão (macOS Apple Silicon, Windows, Linux);
  sem ele, cai para numpy. 600 pedaços: 5,8 s → 0,15 s.
- Chute inicial proporcional à Distance + teste AABB antes do SAT.
- Diminuir a Distance traz os pedaços de volta (warm start escalado).
- Avançado: Colisão, Max Iterations, Estabilizar, Restrição.

## 0.3.1
- Voxel padrão do Watertight 0.05 (0.02 gerava malha densa demais: 9 s → 1 s na Suzanne).
- Avisos do painel mais curtos.

## 0.3.0 (Fase 2: fratura própria)
- Motor de fratura "Nakan": recorte por planos bissetores com bmesh, sem boolean, tampas com
  triangulação que aceita formas côncavas e furos. Soma dos volumes = volume original (exato).
- ~10× mais rápido que o node group com solver Exact (Suzanne 2k faces: 10 s → 1,1 s).
- Distribution Random/Grid, Cell Size, Jitter, Seed, Stretch, Gap, Max Pieces, Inner Material,
  Watertight (remesh por voxel) e fratura guiada por pontos ("Sementes de": vértices de outro objeto).
- Ao vivo: mexer em qualquer parâmetro (ou editar o original) refaz os pedaços no Live Edit.
- O node group continua disponível como "Motor: Node group".
- Status do painel em duas linhas.

## 0.2.1
- Migração de objetos da 0.1.x traz os parâmetros de fratura do modificador para o painel.

## 0.2.0
- Fonte "objeto" lê as instâncias de qualquer Geometry Nodes ao vivo (API GeometrySet):
  instâncias de objetos reais apontam para o original (sem cópias); geometria pura vira pedaço próprio.
  Mudou o GN? O Live Edit atualiza na hora, mesmo com o original oculto.
- Fratura em tempo real: os parâmetros de fratura ficam no objeto MoGraph e, em Live Edit,
  refazem a fratura no mesmo objeto (com espera de 0,12 s para não refazer a cada pixel do slider).
- Push Apart: "Estabilizar" (cada frame parte da solução do anterior + amortecimento) tira o tremor;
  "Restrição" Livre / Linha dos clones / Objeto (curva ou malha).
- Solver ~3× mais rápido (soma das correções com passo limitado) e tolerância realista (0,01% do tamanho).
- Bake detecta sozinho se a fonte muda no tempo; guarda o pedaço de cada clone por frame.
- Node tree de saída v2 (dependência da fonte); objetos antigos migram sozinhos.

## 0.1.3
- Novo: botão "Fraturar"/"Refraturar" no painel, usando o node group Nakan Voronoi Fracture (trazido da Asset Library se não estiver no arquivo). Refraturar mantém effectors e keyframes.
- Aviso quando Gerar recebe um objeto sem pedaços.

## 0.1.2
- Corrige: Live Edit e Bake quebravam no Blender 5.3 (`Event.timer` não existe mais). Modal agora encerra limpo em qualquer erro.
- Painel: eixos X/Y/Z e Center Offset mais compactos.

## 0.1.1
- Corrige: Live Edit não iniciava automaticamente depois de Gerar (contexto apontava para o objeto fonte).

## 0.1.0 (Fase 1)
- Motor em numpy: clones com transformação de repouso, raio do convex hull e cache por estágio.
- Explosion com a mesma semântica do node group `Nakan Instances Explosion`
  (Radial/Linear, Both/Positive/Negative/Off por eixo, Influence, Center Offset,
  Randomness, Random Seed, Random Rotation), sempre em espaço global.
- Push Apart Sphere com hash espacial em grid, considerando todos os vizinhos
  sobrepostos (Jacobi), com teto de tempo no Live Edit.
- Fontes: pedaços de um objeto (instâncias do Fracture, `piece_id` ou ilhas soltas)
  ou objetos de uma collection (ligados, não copiados: mantêm materiais e modificadores).
- Live Edit (modal, Esc sai) com aviso no viewport.
- Bake guardado dentro do .blend (malha de pontos N × frames + GN com Scene Time),
  com interpolação de subframe para motion blur. Sem animação, grava 1 frame só.
- Realizar, Limpar bake, Atualizar fonte, Mostrar/ocultar original.
