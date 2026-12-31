# Kalimat for Android (كلمات)

The Android version of the iOS game (repo `mks-zakaria/kalimat-ios`), written in Kotlin with Jetpack Compose.
Same puzzles, same rules, same look. The same seed gives the same letter bank and the same
word-search grid on both platforms.

## Build and run

Open this folder in Android Studio and press Run, or from a terminal:

```sh
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"   # Android Studio's JDK
./gradlew :app:installDebug          # build and install on the running emulator / phone
./gradlew :app:testDebugUnitTest     # 41 unit tests (game rules, save file, IQ, parity with iOS)
```

Debug builds only show Google's **test** ads.

## Where things are

```
app/src/main/java/com/zakaria/crossword/
├── MainActivity.kt        start-up: loads packs, save file, sounds, ads; RTL; fixed font size
├── AppState.kt            what every screen needs (packs + progress store), via LocalApp
├── AppLinks.kt            privacy / terms / support pages
├── model/                 Pack, Level, Entry, CellPos, LevelProgress, GameMode
├── data/                  ContentStore (reads the pack JSON), ProgressStore (the save file)
├── game/                  the rules, no UI:
│   ├── GameEngine.kt          crossword: letter bank, checking, hints, stars
│   ├── WordSearch*.kt         regrouping clues, building the letter square, finding words
│   ├── IQ.kt                  the speed score
│   ├── SeededRng.kt           random numbers identical to the iOS app's
│   └── ArabicText.kt          normalising answers, decoy letters
├── sound/Sounds.kt        sounds + vibration
├── ads/                   AdMob + consent (Ads.kt), Play rating card (Review.kt)
└── ui/
    ├── theme/             colours, sizes, the Arabic font, arNum() for ٠١٢ digits
    ├── components/        tiles, buttons, board, slots, keys, scene, dialogs…
    ├── navigation/        the back stack (Navigator) and which screen shows (AppNavHost)
    ├── screens/           Home, Packs, Levels, Board (crossword), WordSearch, LevelComplete
    ├── iq/                solve timer, IQ box, IQ button, IQ card
    └── coins/             coins card, not-enough-coins card
```

Each Kotlin file starts with a comment saying what it is for, and most follow the Swift file
of the same name in the iOS repo (`app/Sources`).

## Content copied from the iOS repo

These files in `app/src/main/assets/` are copies from `kalimat-ios/app/Resources/`.
When the iOS ones change, copy them again:

- `p01.json` … `p08.json`: the puzzles (`Packs/`)
- `NotoNaskhArabic.ttf` and its licence `OFL.txt` (`Fonts/`)
- `*.wav`: the sounds (`Sounds/`)

`app/src/test/resources/wordsearch-ios.json` was exported by the iOS code
(`app/tools/export_wordsearch.swift`). `WordSearchTest` checks that every Android grid matches it.
**After changing the packs or the word-search code, export it again** from the iOS repo,
or the test fails:

```sh
cd kalimat-ios/app && swiftc -O -parse-as-library tools/export_wordsearch.swift Sources/Models/Content.swift \
  Sources/Game/*.swift -o /tmp/wsexport && /tmp/wsexport Resources/Packs /path/to/kalimat-android/app/src/test/resources/wordsearch-ios.json
```

## Play-through test

`app/src/androidTest/.../PlayThroughTest.kt` plays the debug build on a phone or emulator by itself:
two crosswords, an interstitial, a hint, a word search, a rewarded ad and a restart (about 3 minutes,
Google test ads, needs a network). It erases the debug app's save. Keep the phone unlocked.

    ./gradlew :app:assembleDebug :app:assembleDebugAndroidTest
    adb install -r app/build/outputs/apk/debug/app-debug.apk
    adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
    adb shell am instrument -w com.zakaria.crossword.test/androidx.test.runner.AndroidJUnitRunner

## Before the first Google Play release

1. **AdMob:** the Android app and its rewarded and interstitial units exist; their ids are in
   `gradle.properties`. Kalimat Android must also be on the published GDPR consent message.
2. **Signing:** `./gradlew :app:bundleRelease` signs with the upload key described by
   `~/keys/kalimat-android/keystore.properties` (outside git; another path can be given with the
   Gradle property `kalimat.keystoreProperties`). Back that folder up. Turn on Play App Signing.
3. **Play Console:** texts, images and form answers are in `store/` (see `store/PLAY-CONSOLE.md`).
4. Always launch the *release* build once before uploading: R8 can break things a debug build
   doesn't show (see `app/proguard-rules.pro`).
5. Lint suggests newer library versions and dropping the portrait lock (Android 16 ignores it
   on tablets). Neither blocks a phone release.
