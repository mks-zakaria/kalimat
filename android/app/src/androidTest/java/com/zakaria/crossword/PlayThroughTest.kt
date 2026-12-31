package com.zakaria.crossword

import android.app.Activity
import android.app.Application
import android.graphics.Point
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.InputDevice
import android.view.MotionEvent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import com.zakaria.crossword.ads.Ads
import com.zakaria.crossword.data.ContentStore
import com.zakaria.crossword.data.ProgressStore
import com.zakaria.crossword.game.WordSearchContent
import com.zakaria.crossword.game.WordSearchGenerator
import com.zakaria.crossword.model.CellPos
import com.zakaria.crossword.model.Level
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Plays the real game through the screen, from an empty save: two crosswords, an interstitial,
 * a hint, a word search, a rewarded ad, then a restart. Needs a network (Google's test ads).
 * It ERASES the save of the debug app on the device it runs on.
 */
@RunWith(AndroidJUnit4::class)
class PlayThroughTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val device = UiDevice.getInstance(instrumentation)
    private val save = File(context.filesDir, "progress.json")
    private val packs = ContentStore.loadPacks(context.assets)
    @Volatile private var front: Activity? = null

    private fun step(text: String) = Log.i("PlayThrough", text)
    private fun store() = ProgressStore(save, "test")
    private val adShowing get() = front?.javaClass?.name?.contains("AdActivity") == true

    private fun waitFor(what: String, ms: Long = 10_000, check: () -> Boolean) {
        val end = SystemClock.elapsedRealtime() + ms
        while (true) {
            refresh()
            if (runCatching(check).getOrDefault(false)) return
            if (SystemClock.elapsedRealtime() >= end) throw AssertionError("timed out waiting for: $what. ${onScreen()}")
            SystemClock.sleep(150)
        }
    }

    /** Setting the service info drops Android's cached copy of the screen, which can go stale. */
    private fun refresh() {
        instrumentation.uiAutomation.apply { serviceInfo = serviceInfo }
    }

    private fun text(t: String, ms: Long = 10_000): UiObject2 {
        var found: UiObject2? = null
        waitFor("the text $t", ms) { found = device.findObject(By.text(t)); found != null }
        return found!!
    }

    /** What a failure message says about the screen; a screenshot goes to the app's files folder. */
    private fun onScreen(): String {
        device.takeScreenshot(File(context.filesDir, "failure.png"))
        return "Screen ${front?.javaClass?.simpleName}: " +
            device.findObjects(By.textContains("")).mapNotNull { runCatching { it.text }.getOrNull() }.filter { it.isNotBlank() }
    }

    // Touches go straight to the game's own window: Xiaomi phones refuse simulated system touches.

    private fun drag(from: Point, to: Point, steps: Int) {
        val activity = front ?: throw AssertionError("the game is not in front")
        val decor = activity.window.decorView
        val origin = IntArray(2).also { decor.getLocationOnScreen(it) }
        val start = SystemClock.uptimeMillis()
        fun send(action: Int, x: Float, y: Float) {
            val event = MotionEvent.obtain(start, SystemClock.uptimeMillis(), action, x - origin[0], y - origin[1], 0)
            event.source = InputDevice.SOURCE_TOUCHSCREEN
            instrumentation.runOnMainSync { activity.dispatchTouchEvent(event) }
            event.recycle()
            SystemClock.sleep(16)
        }
        send(MotionEvent.ACTION_DOWN, from.x.toFloat(), from.y.toFloat())
        for (i in 1..steps) {
            val f = i / steps.toFloat()
            send(MotionEvent.ACTION_MOVE, from.x + (to.x - from.x) * f, from.y + (to.y - from.y) * f)
        }
        send(MotionEvent.ACTION_UP, to.x.toFloat(), to.y.toFloat())
    }

    private fun tap(p: Point) = drag(p, p, 0)
    private fun UiObject2.tap() = tap(visibleCenter)

    @Suppress("DEPRECATION")
    private fun back() = instrumentation.runOnMainSync { front?.onBackPressed() }

    /** Through the shell: some phones (Xiaomi) block a test from opening an activity itself. */
    private fun launch() {
        device.executeShellCommand("am start --activity-clear-task -n ${context.packageName}/${MainActivity::class.java.name}")
    }

    /** Types every unsolved word, choosing the word from the clue on screen. */
    private fun solveCrossword(level: Level) {
        val filled = store().progress(level.id)?.filled?.keys?.toMutableSet() ?: mutableSetOf()
        val todo = level.entries.filter { e -> e.cells.any { it.key !in filled } }.toMutableList()
        while (todo.isNotEmpty()) {
            waitFor("a clue of ${level.id}") { todo.any { device.hasObject(By.text(it.clueAr)) } }
            val entry = todo.first { device.hasObject(By.text(it.clueAr)) }
            SystemClock.sleep(400)
            val keysTop = text("كشف حرف").visibleBounds.bottom
            refresh()
            val used = mutableSetOf<Point>()
            entry.cells.forEachIndexed { i, cell ->
                if (cell.key in filled) return@forEachIndexed
                val key = device.findObjects(By.desc(entry.letters[i]))
                    .filter { it.visibleBounds.top >= keysTop }
                    .map { it.visibleCenter }.firstOrNull { it !in used }
                    ?: throw AssertionError("no key ${entry.letters[i]} for ${entry.answer}")
                used += key
                tap(key)
                SystemClock.sleep(120)
            }
            waitFor("${entry.answer} solved") { store().progress(level.id)?.solved?.contains(entry.id) == true }
            filled += entry.cells.map { it.key }
            todo.removeAll { e -> e.cells.all { it.key in filled } }
        }
        waitFor("${level.id} saved as complete") { store().isComplete(level.id) }
        text("اللغز التالي")
        SystemClock.sleep(1500)
        step("${level.id} complete, coins ${store().coins}, iq ${store().iq}")
    }

    /** Closes a full-screen ad with Back only: the test must never touch an ad. */
    private fun closeAd() {
        repeat(8) {
            if (!adShowing) return
            back()
            SystemClock.sleep(4000)
        }
        if (adShowing) throw AssertionError("the ad could not be closed. ${onScreen()}")
    }

    @Test fun playTheGame() {
        (context.applicationContext as Application).registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
            override fun onActivityResumed(a: Activity) { front = a }
            override fun onActivityPaused(a: Activity) { if (front === a) front = null }
            override fun onActivityCreated(a: Activity, b: Bundle?) {}
            override fun onActivityStarted(a: Activity) {}
            override fun onActivityStopped(a: Activity) {}
            override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
            override fun onActivityDestroyed(a: Activity) {}
        })
        save.delete()
        launch()
        val pack = packs.first()
        val (first, second, third) = pack.levels

        text("ابدأ اللعب", 20_000).tap()
        waitFor("test ads to load", 40_000) { Ads.rewardedReady }
        step("ads ready")

        solveCrossword(first)
        assertEquals("3 stars", 3, store().stars(first.id))
        assertEquals("coins after level 1", ProgressStore.STARTING_COINS + 10, store().coins)
        text("اللغز التالي").tap()
        SystemClock.sleep(2500)
        assertTrue("no ad may show after the first level", !adShowing)

        solveCrossword(second)
        text("اللغز التالي").tap()
        waitFor("the interstitial after level 2") { adShowing }
        step("interstitial shown")
        SystemClock.sleep(6000)
        closeAd()
        step("interstitial closed")
        waitFor("level 3 after the ad") { third.entries.any { device.hasObject(By.text(it.clueAr)) } }

        val beforeHint = store().coins
        text("كشف حرف").tap()
        waitFor("the hint is paid and saved") { store().coins == beforeHint - ProgressStore.REVEAL_COST }
        assertEquals(1, store().progress(third.id)?.hintsUsed)
        step("hint works")

        back()
        val word = WordSearchContent.packs(packs).first().levels.first()
        text("كلمات مخفية").tap()
        text(word.entries.first().clueAr)
        SystemClock.sleep(800)
        val puzzle = WordSearchGenerator.make(word)
        val letters = puzzle.grid.flatten().toSet()
        val gridBottom = text("كشف الكلمة").visibleBounds.top
        refresh()
        val cells = device.findObjects(By.clazz("android.widget.TextView"))
            .filter { it.text in letters && it.visibleBounds.bottom < gridBottom }
            .map { it.visibleCenter }
        assertEquals("letters on the grid", puzzle.size * puzzle.size, cells.size)
        val left = cells.minOf { it.x }; val right = cells.maxOf { it.x }
        val top = cells.minOf { it.y }; val bottom = cells.maxOf { it.y }
        fun at(c: CellPos) = Point(
            right - (right - left) * c.col / (puzzle.size - 1),
            top + (bottom - top) * c.row / (puzzle.size - 1),
        )
        for (e in word.entries) {
            val line = puzzle.placements.getValue(e.id).cells
            val a = at(line.first()); val b = at(line.last())
            drag(a, b, 25)
            waitFor("${e.answer} found") { store().progress(word.id)?.solved?.contains(e.id) == true }
        }
        text("اللغز التالي")
        waitFor("the word search is saved") { store().isComplete(word.id) }
        SystemClock.sleep(1500)
        step("word search complete, coins ${store().coins}")

        waitFor("the next rewarded ad", 40_000) { Ads.rewardedReady }
        val beforeAd = store().coins
        device.findObject(By.textContains("شاهد إعلان"))?.tap() ?: throw AssertionError("no watch-ad button")
        waitFor("the rewarded ad") { adShowing }
        step("rewarded ad shown")
        waitFor("the reward", 70_000) { store().coins == beforeAd + Ads.REWARD_COINS }
        step("reward paid")
        closeAd()
        text("أضفنا ٥٠ عملة إلى رصيدك")

        val coins = store().coins
        launch()
        text("تابع اللعب", 20_000)
        assertEquals("coins after a restart", coins, store().coins)
        assertTrue(device.hasObject(By.descContains("العملات")))
        step("ALL STEPS PASSED")
    }
}
