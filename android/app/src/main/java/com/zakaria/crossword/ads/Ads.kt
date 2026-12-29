package com.zakaria.crossword.ads

import android.app.Activity
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.google.android.gms.ads.AdError
import com.google.android.gms.ads.AdRequest
import com.google.android.gms.ads.FullScreenContentCallback
import com.google.android.gms.ads.LoadAdError
import com.google.android.gms.ads.MobileAds
import com.google.android.gms.ads.interstitial.InterstitialAd
import com.google.android.gms.ads.interstitial.InterstitialAdLoadCallback
import com.google.android.gms.ads.rewarded.RewardedAd
import com.google.android.gms.ads.rewarded.RewardedAdLoadCallback
import com.google.android.ump.ConsentInformation
import com.google.android.ump.ConsentRequestParameters
import com.google.android.ump.UserMessagingPlatform
import com.zakaria.crossword.BuildConfig
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The only file that knows the ad SDK (swapping networks later touches this file only).
 *
 * Order, per Google's rules: consent form (UMP) → if ads may be requested, start the SDK → load ads.
 *
 * Ad policy (same as iOS):
 * - rewarded: only when the player taps "watch for coins"
 * - interstitial: only between levels, never before the player's 2nd finished level, then at
 *   least 2 levels and 120 s apart, and never right after a rewarded ad
 */
object Ads {
    const val REWARD_COINS = 50
    private const val INTERSTITIAL_EVERY_LEVELS = 2
    private const val INTERSTITIAL_MIN_MS = 120_000L
    private const val FIRST_INTERSTITIAL_AFTER_FINISHED = 2
    private const val AD_LIFETIME_MS = 55 * 60_000L          // Google expires a loaded ad after 1 hour
    private const val TAG = "Ads"

    // Compose state: the coin cards and the solve clock read these.
    var canRequestAds by mutableStateOf(false); private set
    var rewardedReady by mutableStateOf(false); private set
    var privacyOptionsRequired by mutableStateOf(false); private set
    /** True while a full-screen ad covers the game (the IQ clock pauses). */
    var showingFullScreen by mutableStateOf(false); private set

    private var rewarded: RewardedAd? = null
    private var interstitial: InterstitialAd? = null
    private var levelsSinceInterstitial = 0
    private var lastFullScreenAt = -INTERSTITIAL_MIN_MS
    private var rewardedLoadedAt = 0L
    private var interstitialLoadedAt = 0L
    private var rewardedLoading = false
    private var interstitialLoading = false
    private var rewardedFailures = 0
    private var interstitialFailures = 0
    private val retryHandler = Handler(Looper.getMainLooper())
    private val sdkStarted = AtomicBoolean(false)
    private var consent: ConsentInformation? = null

    // ---- start ----

    /** Call once from the activity. Shows Google's consent form when the law requires it. */
    fun start(activity: Activity) {
        if (consent != null) return
        val info = UserMessagingPlatform.getConsentInformation(activity)
        consent = info
        info.requestConsentInfoUpdate(
            activity, ConsentRequestParameters.Builder().build(),
            {
                UserMessagingPlatform.loadAndShowConsentFormIfRequired(activity) { error ->
                    if (error != null) Log.w(TAG, "consent form: ${error.message}")
                    privacyOptionsRequired =
                        info.privacyOptionsRequirementStatus == ConsentInformation.PrivacyOptionsRequirementStatus.REQUIRED
                    startSdkIfAllowed(activity)
                }
            },
            { error -> Log.w(TAG, "consent info update failed: ${error.message}") },
        )
        // Consent given on an earlier launch may already allow ads.
        startSdkIfAllowed(activity)
    }

    private fun startSdkIfAllowed(activity: Activity) {
        if (consent?.canRequestAds() != true || sdkStarted.getAndSet(true)) return
        canRequestAds = true
        MobileAds.initialize(activity.applicationContext) {
            activity.runOnUiThread {
                loadRewarded(activity)
                loadInterstitial(activity)
            }
        }
    }

    /** Lets the player change their consent choices (required in some regions). */
    fun showPrivacyOptions(activity: Activity) {
        UserMessagingPlatform.showPrivacyOptionsForm(activity) { error ->
            if (error != null) Log.w(TAG, "privacy options: ${error.message}")
        }
    }

    // ---- rewarded ----

    private fun loadRewarded(activity: Activity) {
        if (!canRequestAds || rewardedLoading) return
        rewardedLoading = true
        rewardedReady = false
        RewardedAd.load(activity, BuildConfig.AD_UNIT_REWARDED, AdRequest.Builder().build(), object : RewardedAdLoadCallback() {
            override fun onAdLoaded(ad: RewardedAd) {
                rewardedLoading = false
                rewardedFailures = 0
                rewardedLoadedAt = SystemClock.elapsedRealtime()
                rewarded = ad
                rewardedReady = true
            }

            override fun onAdFailedToLoad(error: LoadAdError) {
                Log.w(TAG, "rewarded load failed: ${error.message}")
                rewardedLoading = false
                rewarded = null
                retry(++rewardedFailures) { if (rewarded == null) loadRewarded(activity) }
            }
        })
    }

    /** A failed load (no network, no fill) is tried again after 30 s, 60 s, 120 s… up to 10 min. */
    private fun retry(failures: Int, load: () -> Unit) {
        val wait = minOf(600_000L, 30_000L shl (minOf(failures, 6) - 1))
        retryHandler.postDelayed(load, wait)
    }

    /** Call when the app comes back to the front: an expired ad fails to show and earns nothing. */
    fun refreshExpiredAds(activity: Activity) {
        if (!canRequestAds) return
        val now = SystemClock.elapsedRealtime()
        if (rewarded != null && now - rewardedLoadedAt > AD_LIFETIME_MS) {
            rewarded = null
            loadRewarded(activity)
        }
        if (interstitial != null && now - interstitialLoadedAt > AD_LIFETIME_MS) {
            interstitial = null
            loadInterstitial(activity)
        }
    }

    /** Shows a rewarded ad; [earned] runs only if the player watched it through. */
    fun showRewarded(activity: Activity, earned: () -> Unit) {
        val ad = rewarded ?: return
        rewarded = null
        rewardedReady = false
        ad.fullScreenContentCallback = callback { loadRewarded(activity) }
        ad.show(activity) { earned() }
    }

    // ---- interstitial ----

    private fun loadInterstitial(activity: Activity) {
        if (!canRequestAds || interstitialLoading) return
        interstitialLoading = true
        InterstitialAd.load(activity, BuildConfig.AD_UNIT_INTERSTITIAL, AdRequest.Builder().build(), object : InterstitialAdLoadCallback() {
            override fun onAdLoaded(ad: InterstitialAd) {
                interstitialLoading = false
                interstitialFailures = 0
                interstitialLoadedAt = SystemClock.elapsedRealtime()
                interstitial = ad
            }

            override fun onAdFailedToLoad(error: LoadAdError) {
                interstitialLoading = false
                interstitial = null
                retry(++interstitialFailures) { if (interstitial == null) loadInterstitial(activity) }
            }
        })
    }

    /**
     * Call when the player leaves a finished level. Shows an interstitial only if the
     * frequency rules allow it; otherwise does nothing. [totalFinished] counts every finished
     * level in the save, not the level's number inside its pack.
     */
    fun levelFinished(activity: Activity, totalFinished: Int) {
        levelsSinceInterstitial++
        val now = SystemClock.elapsedRealtime()
        val ad = interstitial ?: return
        if (totalFinished < FIRST_INTERSTITIAL_AFTER_FINISHED) return
        if (levelsSinceInterstitial < INTERSTITIAL_EVERY_LEVELS) return
        if (now - lastFullScreenAt < INTERSTITIAL_MIN_MS) return

        levelsSinceInterstitial = 0
        lastFullScreenAt = now
        interstitial = null
        ad.fullScreenContentCallback = callback { loadInterstitial(activity) }
        ad.show(activity)
    }

    /** Tracks when an ad covers the screen, then loads the next one. */
    private fun callback(reload: () -> Unit) = object : FullScreenContentCallback() {
        override fun onAdShowedFullScreenContent() {
            showingFullScreen = true
        }

        override fun onAdDismissedFullScreenContent() {
            showingFullScreen = false
            lastFullScreenAt = SystemClock.elapsedRealtime()  // no interstitial right after a rewarded ad
            reload()
        }

        override fun onAdFailedToShowFullScreenContent(error: AdError) {
            showingFullScreen = false
            reload()
        }
    }
}
