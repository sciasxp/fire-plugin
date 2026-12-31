# Platform jvm-gradle

- platform: fire-platform/1
- id: jvm-gradle
- tools: java
- probe: ./gradlew -q help
- placeholder: -
- profile_fields: -

## Preflight

Run `java -version` and confirm exit 0 (on macOS, `/usr/bin/java` exists even without a JDK) and record in `## Notes` the line `- <ISO> jvm: <first line of java -version>; JAVA_HOME=<value or empty>`. Compatibility with the wrapper's Gradle is verified after the setup (see Resources).

## Resources

When reserving `environment.md`, the resource field goes between `worktree` and `teardown`:

- `- emulator: -`, until creation.

`build/` and `.gradle/` stay inside the worktree and leave with it.

After the profile's `setup`, run `./gradlew -q help` in the worktree. A code other than 0 pauses before the Developer, with the first line after `* What went wrong:` (or, without it, the last error line) in `next action`. Probable cause: a JDK incompatible with the wrapper's Gradle; the human adjusts `JAVA_HOME`. The probe repeats the wrapper in the worker's environment.

Dedicated emulator: create it after the worktree only when some `- E<n>:` line of the approved contract says `on the emulator` (full screen, see "Visual validation"). Without that line, `emulator: -` stays until teardown.

1. Choose the package `system-images;android-<API>;google_apis;<abi>` with the highest API installed in `$ANDROID_HOME/system-images/` (`<abi>` is `arm64-v8a` on Apple Silicon). Without a `google_apis` image or without `$ANDROID_HOME/emulator/emulator`, pause before the Developer with `next action: install <package> with sdkmanager --sdk_root="$ANDROID_HOME", or change the method in the contract`. The download is about 1.5 GB and is the human's decision.
2. Create the AVD: `echo no | AVDMANAGER_OPTS="-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest" avdmanager create avd -n "fire-<RUN_ID>" -k "<package>" -d medium_phone` (1080×2400, 420 dpi, 2 GB). The variable points `avdmanager` to the SDK; without it, Homebrew's looks for images in its own folder and refuses the package (`Package path is not valid`). The `Error: ... devices.xml` lines do not prevent the creation: the exit code is what counts.
3. Write `- emulator: fire-<RUN_ID> <package>` to the manifest and the note `- <ISO> emulator: fire-<RUN_ID> <package>` to `run.md` before going on. The AVD belongs to this run: never use another flow's emulator.

## Teardown

Never run `./gradlew --stop` (it takes down other sessions' daemons) or delete `~/.gradle`.

- Emulator: with `emulator:` other than `-`, first shut down the instance whose `adb -s <serial> emu avd name` answers `fire-<RUN_ID>` (`adb -s <serial> emu kill`) and wait for the serial to leave `adb devices`. Delete the AVD with `AVDMANAGER_OPTS="-Dcom.android.sdkmanager.toolsdir=$ANDROID_HOME/cmdline-tools/latest" avdmanager delete avd -n "fire-<RUN_ID>"` only if the manifest name is this run's `fire-<RUN_ID>`. An AVD missing from `avdmanager list avd -c` (with the same variable) is already removed. A divergent name or a removal failure preserves the AVD and marks the teardown partial.

## Visual validation

- reproducible variants: language; screen; font; theme

Holds for an Android project with Robolectric on the test classpath. Fire has no emulator with login or real data: a screen behind authentication cannot be reached through the UI. The expectation of a screen or of visible text declares the method, in order of preference:

1. Robolectric evidence harness with `@GraphicsMode(GraphicsMode.Mode.NATIVE)`, which mounts the real component (bind of the ViewHolder or the layout, or the composable) with fixtures and measures the rendered text. The measurement is offscreen and uses Robolectric's fonts, not the manufacturer's: the contract says so. In the default graphics mode the text is not measured, so checking `maxLines` or `text` without `NATIVE` does not prove that the text fits.
2. Permanent test with the same measurement, when the contract asks for regression coverage. What it checks goes in Intent or Context.

Mandatory matrix for new or changed visible text and for a layout that changes width, `maxLines`, weight or guideline:

- Languages: `values/` (default) and each `values-<language>` of `app/src/main/res` that has `strings.xml`, read at the evaluated commit. A density or screen qualifier (`values-es-hdpi`) is not a language. Never a fixed list.
- Widths `w320dp` and `w360dp`, with `h800dp-xhdpi`; font scale 1.0 and 1.3.
- Per scenario, `RuntimeEnvironment.setQualifiers("<language>-w<dp>dp-h800dp-xhdpi")` and `RuntimeEnvironment.setFontScale(<scale>)`, recreating context, adapter or composable after them.

Measurement per scenario, one line in the report (`language`, `width`, `scale`, `lines`, `limit`, `content per line`, `cut`):

- View: `measure` with the width in px (`EXACTLY`) and height `UNSPECIFIED`, then `layout`. Passes with `layout.lineCount <= maxLines` and `getEllipsisCount(i) == 0` on every line.
- Compose: the `TextLayoutResult` through the action `SemanticsActions.GetTextLayoutResult`. Passes with no line with `isLineEllipsized` and `getLineEnd(lineCount - 1, visibleEnd = true)` equal to the length of the text. `hasVisualOverflow == false` only holds as a criterion for start-aligned text: with `TextAlign.Center` it gives `true` through `didOverflowWidth` without any cut.
- Every string new or changed in the diff exists in all the `strings.xml` of the matrix. A missing key falls back to the default language without an error: it is a `FAIL` with the key and the file.

Evidence: the harness source stays in `<run_dir>/evidence/rNN-<name>.kt` and is copied to `app/src/test/...` only to run, through `test` with `--tests <FQN>`. The images go straight to `<run_dir>/evidence/rNN-<language>-<dp>dp-<scale>.png` by an absolute path written in the source: a system property passed to Gradle does not reach the test JVM. Copy to `evidence/` the `app/build/test-results/testDebugUnitTest/TEST-<FQN>.xml` (not just the path), with the measurement lines the test prints. At the end, remove the harness and check that `git status --porcelain` is empty with the same `HEAD`. `NATIVE` starts a Robolectric sandbox of its own: a single class per harness.

Measured in a real case: the harness line break matched the device's in Portuguese at 360dp ("Enviado após o / prazo:") and in Spanish at 320dp ("Enviado / después del / plazo:"); the matrix caught the cut in Spanish that the validation in Portuguese only let through. A font above 1.3 and a screen below 320dp are outside the matrix.

In a visual ticket, QA also writes, per variant declared in the contract (combination of language, width, scale and theme; `theme` by `RuntimeEnvironment.setQualifiers("+night")`), the measurements file `rNN-measurements-<variant>.json` in the `fire-measurements/1` format (`scripts/appearance.py`), with `platform: android`, `view` when the `Appearance` table has the column (one file per screen) and measurements in dp: the frame of each view by `getLocationInWindow` and `width`/`height` divided by the density, or, in Compose, `boundsInWindow` of the semantics node; `truncated` by the text measurement above; color by a pixel sample of the `NATIVE` image. The measurement is of the component mounted offscreen, without a system bar or a real safe area.

Full screen (safe area, position on the screen, dialog, sheet, navigation bar) is measured on the emulator, by this method, probed in a real app (API 35, 1080×2400, 420 dpi):

The expectation measured this way says `on the emulator`: that is what makes the Orchestrator create the AVD `fire-<RUN_ID>` (see Resources).

1. Emulator `fire-<RUN_ID>` of the manifest, with a `google_apis` image (on `google_apis_playstore` adb stays `unauthorized` without a window). With `ANDROID_HOME` empty in the worker's shell (the host's terminal may not load the shell profile), QA reads it from `sdk.dir` in the worktree's `local.properties` (`ANDROID_HOME=$(sed -n 's/^sdk.dir=//p' local.properties)`) before any command, and exports `ANDROID_SERIAL=<serial>` instead of keeping `adb -s <serial>` in a variable (in zsh it does not split into words). QA boots it with `"$ANDROID_HOME/emulator/emulator" -avd fire-<RUN_ID> -no-window -no-audio -no-snapshot -no-boot-anim > <run_dir>/evidence/rNN-emulator.log 2>&1 &`. It finds the serial by name, not by port, which changes when another emulator is on: it is the `emulator-<port>` in `adb devices` whose `adb -s <serial> emu avd name` answers `fire-<RUN_ID>`; if it already answers before booting, use the running instance. It waits for the boot with `adb -s <serial> wait-for-device shell 'while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 2; done'` (about 20 s) and shuts it down at the end of the round with `adb -s <serial> emu kill`.
2. Instrumented harness in `app/src/androidTest/`, which opens the real screen with fixtures on the device (`createComposeRule().setContent {}` for a composable, `ActivityScenario` or `FragmentScenario` for a view), writes `cacheDir/qa-io/<step>.ready` and waits for `<step>.go` for up to 120 s. It runs with `ANDROID_SERIAL=<serial> ./gradlew app:connectedDebugAndroidTest -Pandroid.testInstrumentationRunnerArguments.class=<FQN>`; the first build took about 5 min. The source stays in `evidence/rNN-<name>.kt` and leaves the worktree like the Robolectric harness.
3. With the `.ready` (`adb shell run-as <applicationId> ls cache/qa-io`), QA captures with `adb exec-out screencap -p`, reads the tree with `adb shell uiautomator dump /sdcard/<step>.xml`, `adb pull` and `adb shell rm` of the file (`dump /dev/tty` returns the XML and the final message on a single line, and cutting the last line empties the output; `bounds` in px), the density with `adb shell wm density` (dp = px × 160 / dpi) and the insets in `adb shell dumpsys window`, in the `InsetsFrameProvider` lines of `statusBars` and `navigationBars` (`insetsSize` in px). Then it releases with `adb shell run-as <applicationId> touch cache/qa-io/<step>.go`.
4. Variants: `font` by `adb shell settings put system font_scale <scale>`; `theme` by `adb shell cmd uimode night yes|no`; `screen` by `adb shell wm size <W>x<H>` and `wm density <dpi>`; `language` by `adb shell cmd locale set-app-locales <applicationId> --locales <tag>`, reopening the app (`cmd locale set-system-locales` does not exist in the image). Return each setting to its default at the end (`wm size reset`, `wm density reset`, `--locales ""`).

Precautions measured in the probe: the harness mounts the same container the app uses (Dialog, BottomSheet, Activity), because the body of a dialog in a `setContent` stays in the Activity's window, edge to edge under the status bar, and measures neither the dialog's position nor its insets. The tree cuts the `bounds` to the visible part of the scrollable list (the row behind the navigation bar came out 5.7 dp high, and there are inverted `bounds`): a cut element goes in the file only after being fully scrolled in. The tree does not report ellipses: `truncated` comes from the harness (`TextLayoutResult` or `Layout.getEllipsisCount`). In Compose, the `bounds` of the clickable node include the touch area extended to 48 dp.

With `emulator: -` in the manifest, an `on the emulator` expectation is `BLOCKED` in QA.

## New tests

The `gate` (`app:testDebugUnitTest`) runs every test of `src/test`, without a plan or list: a new permanent test enters the gate without an extra file. QA runs the new class through `test`. The Reviewer checks that it ran in the gate by the log and by the `TEST-<FQN>.xml` that `step.py gate` copied to `evidence/` (`rNN-gate-TEST-<FQN>.xml`; right after the gate, it copies every `TEST-*.xml` written after its start) (`tests` greater than 0 and `skipped="0"`). The Developer verifies the new test in a targeted way before delivering.

## Hosts

- `claude-code`, `herdr`: the probe repeats the wrapper in the worker's environment. Confirm that the Developer runs `./gradlew` without a permission prompt and with a compatible JDK.
