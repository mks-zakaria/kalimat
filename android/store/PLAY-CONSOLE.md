# Kalimat: Google Play submission

Package `com.zakaria.crossword`, version 1.0.0 (1), account "Tamlo Apps". Texts are in `listing.json`.

| Field | Value |
|---|---|
| Default language | Arabic (ar); translations en-US, fr-FR |
| Type / price / category | Game / Free / Word |
| Icon, banner, screenshots | `icon-512.png`, `feature-ar.png` (`feature-en.png` for en/fr), `screenshots-ar/` |
| Privacy policy | https://mks-zakaria.github.io/kalimat/privacy.html |
| Contains ads | Yes |
| App access | All features available without an account |
| Target age | 13-15, 16-17, 18+ (the policy says the game is not for under 13s) |
| Advertising ID | Used, for advertising (AdMob) |
| News / health / finance / government app | No |

## Data safety (what the AdMob SDK collects; the app itself sends nothing)

Check against Google's current AdMob disclosure page before submitting.

| Data | Collected | Shared | Purposes |
|---|---|---|---|
| Approximate location (from IP address) | Yes | Yes | Advertising, analytics, fraud prevention |
| App interactions | Yes | Yes | Advertising, analytics, fraud prevention |
| Crash logs, diagnostics | Yes | Yes | Advertising, analytics, fraud prevention |
| Device or other IDs | Yes | Yes | Advertising, analytics, fraud prevention |

Encrypted in transit: yes. Account creation: none. Game progress stays on the device.

## Content rating (IARC)

Category: Game. No violence, sexual content, bad language, drugs, gambling or user interaction.
No location sharing between users, no digital purchases. Contains ads.

## Release

1. `./gradlew :app:bundleRelease` signs with the upload key described by
   `~/keys/kalimat-android/keystore.properties` (never commit it), giving
   `app/build/outputs/bundle/release/app-release.aab`.
2. Turn on Play App Signing, upload to a closed test, 12 testers opted in for 14 days in a row.
3. Apply for production access. Once live, link the store listing in AdMob.

Raise `versionCode` for every upload.
