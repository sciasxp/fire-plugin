# Plataforma jvm-gradle

- plataforma: fire-plataforma/1
- id: jvm-gradle
- ferramentas: java
- sonda: ./gradlew -q help
- placeholder: -
- campos_do_perfil: -

## Preflight

Rode `java -version` e confirme saída 0 (no macOS, `/usr/bin/java` existe mesmo sem JDK) e registre em `## Notas` a linha `- <ISO> jvm: <primeira linha de java -version>; JAVA_HOME=<valor ou vazio>`. A compatibilidade com o Gradle do wrapper é verificada depois do preparo (ver Recursos).

## Recursos

Ao reservar `ambiente.md`, o campo de recurso fica entre `worktree` e `teardown`:

- `- emulador: -`, até a criação.

`build/` e `.gradle/` ficam dentro da worktree e saem com ela.

Depois do `preparo_worktree` do perfil, rode `./gradlew -q help` na worktree. Código diferente de 0 pausa antes do Programador, com a primeira linha depois de `* What went wrong:` (ou, sem ela, a última linha de erro) em `próxima ação`. Causa provável: JDK incompatível com o Gradle do wrapper; o humano ajusta `JAVA_HOME`. A sonda repete o wrapper no ambiente do worker.

Emulador dedicado: crie-o depois da worktree só quando alguma linha `- E<n>:` do contrato aprovado diz `no emulador` (tela inteira, ver "Validação visual"). Sem essa linha, `emulador: -` fica até o teardown.

1. Escolha o pacote `system-images;android-<API>;google_apis;<abi>` de maior API instalado em `$ANDROID_HOME/system-images/` (`<abi>` é `arm64-v8a` no Apple Silicon). Sem imagem `google_apis` ou sem `$ANDROID_HOME/emulator/emulator`, pause antes do Programador com `próxima ação: instalar <pacote> com sdkmanager --sdk_root="$ANDROID_HOME", ou trocar o método no contrato`. O download tem cerca de 1,5 GB e é decisão do humano.
2. Crie a AVD: `echo no | AVDMANAGER_OPTS="-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest" avdmanager create avd -n "fire-<RUN_ID>" -k "<pacote>" -d medium_phone` (1080×2400, 420 dpi, 2 GB). A variável aponta o `avdmanager` para o SDK; sem ela, o do Homebrew procura imagens na própria pasta e recusa o pacote (`Package path is not valid`). As linhas `Error: ... devices.xml` não impedem a criação: vale o código de saída.
3. Grave `- emulador: fire-<RUN_ID> <pacote>` no manifesto e a nota `- <ISO> emulador: fire-<RUN_ID> <pacote>` em `run.md` antes de seguir. A AVD é desta execução: nunca use emulador de outro fluxo.

## Teardown

Nunca rode `./gradlew --stop` (derruba daemons de outras sessões) nem apague `~/.gradle`.

- Emulador: com `emulador:` diferente de `-`, desligue antes a instância cujo `adb -s <serial> emu avd name` responde `fire-<RUN_ID>` (`adb -s <serial> emu kill`) e espere o serial sair de `adb devices`. Apague a AVD com `AVDMANAGER_OPTS="-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest" avdmanager delete avd -n "fire-<RUN_ID>"` somente se o nome do manifesto for `fire-<RUN_ID>` desta execução. AVD ausente de `avdmanager list avd -c` (com a mesma variável) já está removida. Nome divergente ou falha na remoção preserva a AVD e marca teardown parcial.

## Validação visual

- variantes reproduzíveis: idioma; tela; fonte; tema

Vale para projeto Android com Robolectric no classpath de teste. O Fire não tem emulador com login nem dado real: tela atrás de autenticação não se alcança pela UI. A expectativa de tela ou de texto visível declara o método, em ordem de preferência:

1. Harness de evidência Robolectric com `@GraphicsMode(GraphicsMode.Mode.NATIVE)`, que monta o componente real (bind do ViewHolder ou do layout, ou o composable) com fixtures e mede o texto renderizado. A medida é offscreen e usa as fontes do Robolectric, não as do fabricante: o contrato diz isso. No modo gráfico padrão o texto não é medido, então conferir `maxLines` ou `text` sem `NATIVE` não prova que o texto cabe.
2. Teste permanente com a mesma medida, quando o contrato pede cobertura de regressão. O que ele confere vai em Intent ou Context.

Matriz obrigatória para texto visível novo ou alterado e para layout que muda largura, `maxLines`, peso ou guideline:

- Idiomas: `values/` (padrão) e cada `values-<idioma>` de `app/src/main/res` que tenha `strings.xml`, lidos no commit avaliado. Qualificador de densidade ou de tela (`values-es-hdpi`) não é idioma. Nunca uma lista fixa.
- Larguras `w320dp` e `w360dp`, com `h800dp-xhdpi`; escala de fonte 1.0 e 1.3.
- Por cenário, `RuntimeEnvironment.setQualifiers("<idioma>-w<dp>dp-h800dp-xhdpi")` e `RuntimeEnvironment.setFontScale(<escala>)`, recriando contexto, adapter ou composable depois deles.

Medida por cenário, uma linha no relatório (`idioma`, `largura`, `escala`, `linhas`, `limite`, `conteúdo por linha`, `cortado`):

- View: `measure` com a largura em px (`EXACTLY`) e altura `UNSPECIFIED`, depois `layout`. Passa com `layout.lineCount <= maxLines` e `getEllipsisCount(i) == 0` em toda linha.
- Compose: o `TextLayoutResult` pela ação `SemanticsActions.GetTextLayoutResult`. Passa com nenhuma linha com `isLineEllipsized` e `getLineEnd(lineCount - 1, visibleEnd = true)` igual ao tamanho do texto. `hasVisualOverflow == false` só vale como critério para texto alinhado ao início: com `TextAlign.Center` ele dá `true` por `didOverflowWidth` sem corte nenhum.
- Toda string nova ou alterada no diff existe em todos os `strings.xml` da matriz. Chave ausente cai no idioma padrão sem erro: é `FAIL` com a chave e o arquivo.

Evidência: o fonte do harness fica em `<run_dir>/evidence/rNN-<nome>.kt` e é copiado para `app/src/test/...` só para rodar, pelo `teste_alvo` com `--tests <FQN>`. As imagens vão direto para `<run_dir>/evidence/rNN-<idioma>-<dp>dp-<escala>.png` por caminho absoluto escrito no fonte: propriedade de sistema passada ao Gradle não chega à JVM do teste. Copie para `evidence/` o `app/build/test-results/testDebugUnitTest/TEST-<FQN>.xml` (não só o caminho), com as linhas de medida que o teste imprime. Ao fim, remova o harness e confira `git status --porcelain` vazio com o mesmo `HEAD`. O `NATIVE` sobe um sandbox próprio do Robolectric: uma classe só por harness.

Medido num caso real: a quebra de linha do harness bateu com a do aparelho em português a 360dp ("Enviado após o / prazo:") e em espanhol a 320dp ("Enviado / después del / plazo:"); a matriz pegou o corte em espanhol que a validação só em português deixou passar. Fonte acima de 1.3 e tela abaixo de 320dp ficam fora da matriz.

Em ticket visual, o QA grava também, por variante declarada no contrato (combinação de idioma, largura, escala e tema; `tema` por `RuntimeEnvironment.setQualifiers("+night")`), o arquivo de medidas `rNN-medidas-<variante>.json` no formato `fire-medidas/1` (`scripts/aparencia.py`), com `plataforma: android`, `vista` quando a tabela `Aparência` tem a coluna (um arquivo por tela) e medidas em dp: frame de cada view por `getLocationInWindow` e `width`/`height` divididos pela densidade, ou, no Compose, `boundsInWindow` do nó de semântica; `truncado` pela medida de texto acima; cor por amostra de pixel da imagem `NATIVE`. A medida é do componente montado offscreen, sem barra do sistema nem área segura real.

Tela inteira (área segura, posição na tela, diálogo, sheet, barra de navegação) se mede no emulador, por este método, sondado num app real (API 35, 1080×2400, 420 dpi):

A expectativa medida assim diz `no emulador`: é o que faz o Orquestrador criar a AVD `fire-<RUN_ID>` (ver Recursos).

1. Emulador `fire-<RUN_ID>` do manifesto, com imagem `google_apis` (na `google_apis_playstore` o adb fica `unauthorized` sem janela). Com `ANDROID_HOME` vazio no shell do worker (o terminal do host pode não carregar o perfil), o QA o lê de `sdk.dir` do `local.properties` da worktree (`ANDROID_HOME=$(sed -n 's/^sdk.dir=//p' local.properties)`) antes de qualquer comando, e exporta `ANDROID_SERIAL=<serial>` em vez de guardar `adb -s <serial>` numa variável (no zsh ela não se divide em palavras). O QA o liga com `"$ANDROID_HOME/emulator/emulator" -avd fire-<RUN_ID> -no-window -no-audio -no-snapshot -no-boot-anim > <run_dir>/evidence/rNN-emulador.log 2>&1 &`. Acha o serial pelo nome, não pela porta, que muda quando outro emulador está ligado: é o `emulator-<porta>` de `adb devices` cujo `adb -s <serial> emu avd name` responde `fire-<RUN_ID>`; se ele já responde antes de ligar, use a instância ligada. Espera o boot com `adb -s <serial> wait-for-device shell 'while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 2; done'` (cerca de 20 s) e desliga no fim da rodada com `adb -s <serial> emu kill`.
2. Harness instrumentado em `app/src/androidTest/`, que abre a tela real com fixtures no aparelho (`createComposeRule().setContent {}` para composable, `ActivityScenario` ou `FragmentScenario` para view), grava `cacheDir/qa-io/<passo>.ready` e espera `<passo>.go` por até 120 s. Roda com `ANDROID_SERIAL=<serial> ./gradlew app:connectedDebugAndroidTest -Pandroid.testInstrumentationRunnerArguments.class=<FQN>`; o primeiro build levou cerca de 5 min. O fonte fica em `evidence/rNN-<nome>.kt` e sai da worktree como o harness Robolectric.
3. Com o `.ready` (`adb shell run-as <applicationId> ls cache/qa-io`), o QA captura com `adb exec-out screencap -p`, lê a árvore com `adb shell uiautomator dump /sdcard/<passo>.xml`, `adb pull` e `adb shell rm` do arquivo (o `dump /dev/tty` devolve o XML e a mensagem final numa linha só, e cortar a última linha esvazia a saída; `bounds` em px), a densidade com `adb shell wm density` (dp = px × 160 / dpi) e os insets em `adb shell dumpsys window`, nas linhas `InsetsFrameProvider` de `statusBars` e `navigationBars` (`insetsSize` em px). Depois libera com `adb shell run-as <applicationId> touch cache/qa-io/<passo>.go`.
4. Variantes: `fonte` por `adb shell settings put system font_scale <escala>`; `tema` por `adb shell cmd uimode night yes|no`; `tela` por `adb shell wm size <L>x<A>` e `wm density <dpi>`; `idioma` por `adb shell cmd locale set-app-locales <applicationId> --locales <tag>`, reabrindo o app (`cmd locale set-system-locales` não existe na imagem). Volte cada ajuste ao padrão no fim (`wm size reset`, `wm density reset`, `--locales ""`).

Cuidados medidos na sonda: o harness monta o mesmo contêiner que o app usa (Dialog, BottomSheet, Activity), porque o corpo de um diálogo num `setContent` fica na janela da Activity, de ponta a ponta sob a barra de status, e não mede posição nem insets do diálogo. A árvore corta os `bounds` pela parte visível da lista rolável (a linha atrás da barra de navegação veio com 5,7 dp de altura, e há `bounds` invertidos): elemento cortado entra no arquivo só depois de rolado inteiro. A árvore não informa reticências: `truncado` vem do harness (`TextLayoutResult` ou `Layout.getEllipsisCount`). No Compose, o `bounds` do nó clicável inclui a área de toque ampliada até 48 dp.

Com `emulador: -` no manifesto, expectativa `no emulador` é `BLOCKED` no QA.

## Testes novos

O `gate_canônico` (`app:testDebugUnitTest`) roda todo teste de `src/test`, sem plano nem lista: teste permanente novo entra no gate sem arquivo extra. O QA executa a classe nova pelo `teste_alvo`. O Revisor confere que ela rodou no gate pelo log e pelo `TEST-<FQN>.xml` que o `etapa.py gate` copiou para `evidence/` (`rNN-gate-TEST-<FQN>.xml`; logo depois do gate, ele copia todo `TEST-*.xml` gravado depois do início dele) (`tests` maior que 0 e `skipped="0"`). O Programador verifica o teste novo de forma direcionada antes de entregar.

## Hosts

- `claude-code`: a sonda repete o wrapper no ambiente do worker. Confirme que o Programador roda `./gradlew` sem prompt de permissão e com JDK compatível.
