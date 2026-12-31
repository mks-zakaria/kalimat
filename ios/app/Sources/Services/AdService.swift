import Foundation
import GoogleMobileAds
import UserMessagingPlatform
import AppTrackingTransparency
import SwiftUI
import UIKit
import Observation

/// The only file that knows the ad SDK (replica/ads-mediation.md: swapping to MAX later
/// touches this file only).
///
/// Order at launch, never changed: UMP consent (only where required) → Apple's tracking prompt →
/// start the SDK → load ads. The SDK must not start before the prompt is answered: Truss 1.0.0
/// asked later, after ads had loaded, and was rejected (2.1, 2026-12-19). No screen of ours goes
/// in front of the prompt (APP-STORE-REVIEW.md ⛔1).
///
/// Ad policy (replica/architecture.md §3):
/// - rewarded: only when the player taps "watch for coins"
/// - interstitial: only between levels, never before the player's 2nd finished level, then
///   ≥ 2 levels and ≥ 120 s apart, and never right after a rewarded ad
/// - banner: one, under the home, packs and levels screens; never on a puzzle, where a finger
///   aiming at a letter could hit it
@MainActor
@Observable
final class AdService: NSObject {
    static let shared = AdService()

    // Release builds use the real AdMob units (app ca-app-pub-4306191597700064~4043802655).
    // Debug builds — the developer's phone, simulators, UI tests — use Google's published demo
    // units, so nobody on the team ever loads or taps a live ad (invalid traffic gets AdMob
    // accounts suspended).
    enum Unit {
        #if DEBUG
        static let rewarded = "ca-app-pub-3940256099942544/1712485313"
        static let interstitial = "ca-app-pub-3940256099942544/4411468910"
        static let banner = "ca-app-pub-3940256099942544/2435281174"
        #else
        static let rewarded = "ca-app-pub-4306191597700064/6791199584"        // rewarded-coins
        static let interstitial = "ca-app-pub-4306191597700064/4339316123"    // between-levels
        #endif
    }
    static let rewardCoins = 50
    static let interstitialEveryLevels = 2
    static let interstitialMinSeconds: TimeInterval = 120
    static let firstInterstitialAfterFinished = 2
    static let adLifetime: TimeInterval = 55 * 60        // Google expires a loaded ad after 1 hour

    private(set) var canRequestAds = false
    private(set) var sdkReady = false
    private(set) var rewardedReady = false
    private(set) var privacyOptionsRequired = false

    private var rewarded: RewardedAd?
    private var interstitial: InterstitialAd?
    private var levelsSinceInterstitial = 0
    private var lastFullScreenAd = Date.distantPast
    private var rewardedLoadedAt = Date.distantPast
    private var interstitialLoadedAt = Date.distantPast
    private var rewardedLoading = false
    private var interstitialLoading = false
    private var rewardedFailures = 0
    private var interstitialFailures = 0
    private var started = false
    private var onRewardedClosed: (() -> Void)?

    /// UI tests pass `-uitest` (debug builds only) so no consent form, ATT alert or ad
    /// covers the screen they are checking.
    private var isUITest: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("-uitest")
        #else
        false
        #endif
    }

    // MARK: start

    func start() {
        guard !started, !isUITest else { return }
        started = true
        let params = RequestParameters()
        ConsentInformation.shared.requestConsentInfoUpdate(with: params) { [weak self] error in
            if let error { print("[Ads] consent info update failed: \(error)") }
            Task { @MainActor in
                guard let self else { return }
                if let root = Self.topViewController() {
                    try? await ConsentForm.loadAndPresentIfRequired(from: root)
                }
                self.privacyOptionsRequired =
                    ConsentInformation.shared.privacyOptionsRequirementStatus == .required
                await self.askTrackingOnce()
                self.startSDKIfAllowed()
            }
        }
    }

    /// iOS ignores the request unless the app is active, and reports "not determined" without
    /// showing anything. So wait for active, and ask again if the system swallowed the request.
    private func askTrackingOnce() async {
        while ATTrackingManager.trackingAuthorizationStatus == .notDetermined {
            if UIApplication.shared.applicationState == .active {
                _ = await ATTrackingManager.requestTrackingAuthorization()
            }
            if ATTrackingManager.trackingAuthorizationStatus == .notDetermined {
                try? await Task.sleep(for: .milliseconds(500))
            }
        }
    }

    private func startSDKIfAllowed() {
        print("[Ads] consentStatus=\(ConsentInformation.shared.consentStatus.rawValue) canRequestAds=\(ConsentInformation.shared.canRequestAds)")
        guard ATTrackingManager.trackingAuthorizationStatus != .notDetermined,
              ConsentInformation.shared.canRequestAds, !canRequestAds else { return }
        canRequestAds = true
        MobileAds.shared.start { [weak self] _ in
            Task { @MainActor in
                self?.sdkReady = true
                self?.loadRewarded()
                self?.loadInterstitial()
            }
        }
    }

    /// Lets the player change their consent choices (required in some regions).
    func showPrivacyOptions() {
        guard let root = Self.topViewController() else { return }
        Task { try? await ConsentForm.presentPrivacyOptionsForm(from: root) }
    }

    // MARK: rewarded

    private func loadRewarded() {
        guard canRequestAds, !rewardedLoading else { return }
        rewardedLoading = true
        RewardedAd.load(with: Unit.rewarded, request: Request()) { [weak self] ad, error in
            if let error { print("[Ads] rewarded load failed: \(error)") } else { print("[Ads] rewarded loaded") }
            Task { @MainActor in
                guard let self else { return }
                self.rewardedLoading = false
                guard let ad else {
                    self.rewardedFailures += 1
                    self.retry(after: self.rewardedFailures) { if !self.rewardedReady { self.loadRewarded() } }
                    return
                }
                self.rewardedFailures = 0
                self.rewardedLoadedAt = Date()
                self.rewarded = ad
                ad.fullScreenContentDelegate = self
                self.rewardedReady = true
            }
        }
    }

    /// A failed load (no network, no fill) is tried again after 30 s, 60 s, 120 s… up to 10 min.
    private func retry(after failures: Int, _ load: @escaping @MainActor () -> Void) {
        let wait = min(600, 30 * pow(2, Double(min(failures, 6) - 1)))
        Task { @MainActor in
            try? await Task.sleep(for: .seconds(wait))
            load()
        }
    }

    /// Call when the app comes back to the front: an expired ad fails to show and earns nothing.
    func refreshExpiredAds() {
        guard canRequestAds else { return }
        if rewarded != nil, Date().timeIntervalSince(rewardedLoadedAt) > Self.adLifetime {
            rewarded = nil; rewardedReady = false
            loadRewarded()
        }
        if interstitial != nil, Date().timeIntervalSince(interstitialLoadedAt) > Self.adLifetime {
            interstitial = nil
            loadInterstitial()
        }
    }

    /// Shows a rewarded ad; `earned` runs only if the player watched it through.
    func showRewarded(earned: @escaping () -> Void, closed: (() -> Void)? = nil) {
        guard let ad = rewarded, let root = Self.topViewController() else { return }
        onRewardedClosed = closed
        rewarded = nil; rewardedReady = false                 // one ad, one show
        ad.present(from: root) { earned() }
    }

    // MARK: interstitial

    private func loadInterstitial() {
        guard canRequestAds, !interstitialLoading else { return }
        interstitialLoading = true
        InterstitialAd.load(with: Unit.interstitial, request: Request()) { [weak self] ad, _ in
            Task { @MainActor in
                guard let self else { return }
                self.interstitialLoading = false
                guard let ad else {
                    self.interstitialFailures += 1
                    self.retry(after: self.interstitialFailures) { if self.interstitial == nil { self.loadInterstitial() } }
                    return
                }
                self.interstitialFailures = 0
                self.interstitialLoadedAt = Date()
                self.interstitial = ad
                ad.fullScreenContentDelegate = self
            }
        }
    }

    /// Call when the player leaves a finished level. Shows an interstitial only if the
    /// frequency rules allow it; otherwise does nothing.
    /// `totalFinished` counts every finished level in the save. (It used to be the level's number
    /// inside its pack, so each new pack started with three levels without ads.)
    func levelFinished(totalFinished: Int) {
        levelsSinceInterstitial += 1
        guard !isUITest,
              totalFinished >= Self.firstInterstitialAfterFinished,
              levelsSinceInterstitial >= Self.interstitialEveryLevels,
              Date().timeIntervalSince(lastFullScreenAd) >= Self.interstitialMinSeconds,
              let ad = interstitial, let root = Self.topViewController() else { return }
        levelsSinceInterstitial = 0
        lastFullScreenAd = Date()
        interstitial = nil                                    // one ad, one show
        ad.present(from: root)
    }

    // MARK: helpers

    static func topViewController() -> UIViewController? {
        let scene = UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .first { $0.activationState == .foregroundActive } ?? UIApplication.shared.connectedScenes.first as? UIWindowScene
        var vc = scene?.windows.first { $0.isKeyWindow }?.rootViewController
        while let presented = vc?.presentedViewController { vc = presented }
        return vc
    }
}

extension AdService: FullScreenContentDelegate {
    // The solve clock (Game/IQ.swift) pauses while an ad covers the screen.
    nonisolated func adWillPresentFullScreenContent(_ ad: FullScreenPresentingAd) {
        Task { @MainActor in NotificationCenter.default.post(name: .fullScreenAdWillPresent, object: nil) }
    }

    nonisolated func adDidDismissFullScreenContent(_ ad: FullScreenPresentingAd) {
        Task { @MainActor in
            NotificationCenter.default.post(name: .fullScreenAdDidDismiss, object: nil)
            self.lastFullScreenAd = Date()                    // no interstitial right after a rewarded ad
            if ad is RewardedAd {
                self.onRewardedClosed?(); self.onRewardedClosed = nil
                self.loadRewarded()
            } else {
                self.loadInterstitial()
            }
        }
    }

    nonisolated func ad(_ ad: FullScreenPresentingAd, didFailToPresentFullScreenContentWithError error: Error) {
        Task { @MainActor in
            NotificationCenter.default.post(name: .fullScreenAdDidDismiss, object: nil)
            if ad is RewardedAd { self.loadRewarded() } else { self.loadInterstitial() }
        }
    }
}

// MARK: banner

/// One anchored adaptive banner. Takes no space until ads may load.
struct BannerSlot: View {
    var body: some View {
        if AdService.shared.sdkReady {
            let width = AdService.topViewController()?.view.window?.bounds.width ?? 320
            let size = currentOrientationAnchoredAdaptiveBanner(width: width)
            BannerRepresentable(size: size)
                .frame(width: size.size.width, height: size.size.height)
                .frame(maxWidth: .infinity)
                .background(Theme.C.coinPill.ignoresSafeArea())
        }
    }
}

private struct BannerRepresentable: UIViewRepresentable {
    let size: AdSize

    func makeUIView(context: Context) -> BannerView {
        let view = BannerView(adSize: size)
        view.adUnitID = AdService.Unit.banner
        view.rootViewController = AdService.topViewController()
        view.load(Request())
        return view
    }

    func updateUIView(_ view: BannerView, context: Context) {}
}
