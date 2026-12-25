package deskmate.phone

import android.Manifest
import android.app.Application
import android.content.ComponentName
import android.content.IntentFilter
import android.os.Bundle
import android.os.Looper
import android.speech.RecognitionService
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.provider.AlarmClock
import androidx.compose.ui.test.*
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowMediaPlayer
import org.robolectric.shadows.ShadowSpeechRecognizer
import org.robolectric.shadows.ShadowSystemClock
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.Duration
import kotlin.math.sin

/** A made-up voice: [seconds] of sound that swells [times] times a second. */
internal fun wav(seconds: Int, times: Double = 2.0): ByteArray {
    val rate = 16000; val data = seconds * rate * 2
    val b = ByteBuffer.allocate(44 + data).order(ByteOrder.LITTLE_ENDIAN)
    b.put("RIFF".toByteArray()).putInt(36 + data).put("WAVEfmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(rate).putInt(rate * 2).putShort(2).putShort(16).put("data".toByteArray()).putInt(data)
    for (i in 0 until data / 2) b.putShort((9000 * maxOf(0.0, sin(i * times * 2 * Math.PI / rate)) * sin(i * .1)).toInt().toShort())
    return b.array()
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-mdpi")
@OptIn(ExperimentalTestApi::class)
/** A call: it listens again by itself, comes back from every kind of trouble, and never hears its own voice. */
class CallTest : Phone() {
    private val ears: ShadowSpeechRecognizer get() = Shadow.extract(ShadowSpeechRecognizer.getLatestSpeechRecognizer())
    private fun words(text: String) = Bundle().apply { putStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION, arrayListOf(text)) }
    private fun shows(text: String) = rule.onNodeWithText(text, substring = true).assertIsDisplayed()
    private fun talk(ms: Int) = repeat(ms / 32) { ears.triggerOnRmsChanged(if (it % 7 < 4) 10f else 2f); step(32) }
    private fun chats() = mate.asked.count { "/api/chat/stream" in it }

    @Before fun aPhoneWithEars() {
        val app = ApplicationProvider.getApplicationContext<Application>(); val ear = ComponentName("some.phone", "Ears")
        shadowOf(app).grantPermissions(Manifest.permission.RECORD_AUDIO)
        shadowOf(app.packageManager).addServiceIfNotPresent(ear)
        shadowOf(app.packageManager).addIntentFilterForService(ear, IntentFilter(RecognitionService.SERVICE_INTERFACE))
        ShadowMediaPlayer.setMediaInfoProvider { ShadowMediaPlayer.MediaInfo(4000, 0) }
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
    }
    private fun call() { tap("Call $me"); settle(); shows("Listening") }

    @Test fun alwaysListensAgain() {
        call()
        ears.triggerOnPartialResults(words("what's on")); talk(700)
        shows("“what's on”"); save("call_listening")
        ears.triggerOnResults(words("what's on today")); step(32)
        shows("Thinking"); step(300); save("call_thinking")
        settle(); shows("I heard you"); shows("Listening")
        check(chats() == 1) { mate.asked }

        val first = SpeechRecognizer.ERROR_RECOGNIZER_BUSY.let { val was = ShadowSpeechRecognizer.getLatestSpeechRecognizer(); ears.triggerOnError(it); was }
        settle(); shows("Listening")
        check(ShadowSpeechRecognizer.getLatestSpeechRecognizer() !== first) { "a busy recogniser is thrown away" }
        repeat(9) { ears.triggerOnError(SpeechRecognizer.ERROR_NO_MATCH); settle() }  // a quiet room is no reason to go
        shows("Listening")
        repeat(7) { ears.triggerOnError(SpeechRecognizer.ERROR_NETWORK); rule.mainClock.advanceTimeBy(11_000); step() }
        shows("there is none"); save("call_stuck")
        rule.onNodeWithContentDescription("Try again").performClick(); settle(); shows("Listening")
        rule.onNodeWithContentDescription("Mute").performClick(); settle(); shows("Muted"); save("call_muted")
        rule.onNodeWithContentDescription("Unmute").performClick(); settle()
        ears.triggerOnResults(words("okay, bye $me")); settle()
        rule.onNodeWithContentDescription("End call").assertDoesNotExist()
        check(chats() == 1) { "goodbye is not a question" }
    }

    /** An alarm belongs to the phone's own clock: it rings with this app closed and the PC off. */
    @Test fun setsAnAlarm() {
        call(); ears.triggerOnResults(words("wake me up at 7 every monday and friday")); repeat(2) { settle() }
        val order = shadowOf(rule.activity).nextStartedActivity ?: shadowOf(rule.activity.application).nextStartedActivity
        check(order.action == AlarmClock.ACTION_SET_ALARM && order.getIntExtra(AlarmClock.EXTRA_HOUR, -1) == 7 && order.getIntExtra(AlarmClock.EXTRA_MINUTES, -1) == 0 && order.getBooleanExtra(AlarmClock.EXTRA_SKIP_UI, false)) { order }
        check(order.getIntegerArrayListExtra(AlarmClock.EXTRA_DAYS) == arrayListOf(java.util.Calendar.MONDAY, java.util.Calendar.FRIDAY)) { "${order.getIntegerArrayListExtra(AlarmClock.EXTRA_DAYS)}" }
        shows("Monday and Friday"); check(chats() == 0) { "the PC never hears of it" }
    }

    /** On the PC Vietnamese was picked. The clock's words are English, so the PC puts an alarm into that; the rest is Vietnamese on both sides. */
    @Test fun inVietnamese() {
        mate.language = "vi"; ShadowSystemClock.advanceBy(Duration.ofSeconds(16)); rule.mainClock.advanceTimeBy(2000); repeat(2) { settle() }
        fun order() = shadowOf(rule.activity).nextStartedActivity ?: shadowOf(rule.activity.application).nextStartedActivity
        call(); check(ears.lastRecognizerIntent.getStringExtra(RecognizerIntent.EXTRA_LANGUAGE) == "vi-VN") { ears.lastRecognizerIntent }
        ears.triggerOnResults(words("Hôm nay mình mệt quá")); repeat(2) { settle() }; shows("I heard you")
        ears.triggerOnResults(words("Đặt báo thức 6 giờ rưỡi sáng mai")); repeat(2) { settle() }
        shows("Mình đặt báo thức 6 giờ 30 rồi."); save("call_vietnamese")
        check(order().getIntExtra(AlarmClock.EXTRA_MINUTES, -1) == 30 && chats() == 1) { mate.asked }
        ears.triggerOnResults(words("Hẹn giờ luộc trứng 1 tiếng rưỡi")); repeat(2) { settle() }
        shows("1 tiếng 30 phút, bắt đầu nhé."); check(order().getIntExtra(AlarmClock.EXTRA_LENGTH, -1) == 5400)
        ears.triggerOnResults(words("Thôi, tạm biệt nhé")); repeat(2) { settle() }
        rule.onNodeWithContentDescription("End call").assertDoesNotExist(); check(chats() == 1)
        Character.know(rule.activity, org.json.JSONObject("""{"name": "Bolt", "language": "en"}"""))
    }

    @Test fun canBeInterrupted() {
        mate.voice = wav(4)
        tap("Call $me"); repeat(2) { settle() }; shows("Speaking")
        rule.onNodeWithContentDescription("Interrupt").performClick(); settle(); shows("Listening")
        ears.triggerOnResults(words("so what's up")); repeat(3) { settle() }
        shows("Speaking")  // the player let go of the sentence before
        repeat(30) { ShadowSystemClock.advanceBy(Duration.ofMillis(16)); step(16) }
        save("call_speaking")
        rule.onNodeWithContentDescription("End call").performClick(); settle()
        rule.onNodeWithText("Today").assertIsDisplayed()
    }

    /** Something else came in front while it was thinking. The answer may come, but nothing listens until the app is back. */
    @Test fun deafInTheBackground() {
        val line = CoroutineScope(Dispatchers.Main); val api = Api(mate.url, "x"); val speaker = Speaker(rule.activity, api); val talk = Talk(rule.activity, api, speaker, line)
        talk.open(); talk.listen(); check(talk.state == Talking.Listening)
        talk.answer("what's on today"); talk.pause()
        repeat(60) { Thread.sleep(10); shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(50)) }
        check("I heard you" in talk.said && talk.state == Talking.Resting) { "${talk.state}: ${talk.said}" }
        talk.resume(); check(talk.state == Talking.Listening)
        talk.close(); speaker.close(); line.cancel()
    }

    @Test @Config(qualifiers = "w340dp-h680dp-night-mdpi") fun onASmallPhone() {
        Looks.set("size" to 125); call()
        ears.triggerOnPartialResults(words("can you tell me what is on today and what I have to do tomorrow")); talk(500); save("call_small")
        ears.triggerOnResults(words("can you tell me what is on today and what I have to do tomorrow")); repeat(2) { settle() }; save("call_small_answer")
    }

    @Test @Config(qualifiers = "w891dp-h411dp-land-mdpi") fun lyingDown() { call(); ears.triggerOnResults(words("hey")); repeat(2) { settle() }; save("call_land") }

}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SpeakerTest {
    /** What was said must not stay on the phone, and the threads end with the app. */
    @Test fun leavesNothingBehind() {
        ShadowMediaPlayer.setMediaInfoProvider { ShadowMediaPlayer.MediaInfo(4000, 0) }
        val app = ApplicationProvider.getApplicationContext<Application>(); val mate = FakePc(0).apply { voice = wav(4) }
        fun files() = app.cacheDir.list().orEmpty().count { it.endsWith(".wav") }
        fun threads() = Thread.getAllStackTraces().keys.count { it.name == "voice" }
        fun soon(what: String, ready: () -> Boolean) { repeat(300) { if (ready()) return; Thread.sleep(10) }; error(what) }
        val before = threads(); val speaker = Speaker(app, Api(mate.url, "x"))
        speaker.speak("One. Two. Three. Four."); soon("four sentences") { files() == 4 }
        speaker.stop(); soon("${files()} sentences stay") { files() == 0 }
        speaker.speak("One. Two. Three. Four."); speaker.close()
        soon("the threads go on") { threads() == before }
        soon("${files()} sentences stay") { files() == 0 }
        mate.close()
    }
}

/** The parts that need no phone. */
class TalkTest {
    @Test fun knowsAGoodbye() {
        for (bye in listOf("bye", "Bye $me", "okay, bye bye", "stop listening", "That's all", "that’s all for now", "See you later", "goodbye Bolt.")) check(farewell(bye)) { bye }
        for (bye in listOf("Tạm biệt.", "Thôi, tạm biệt nhé", "Bye bye", "Hẹn gặp lại bạn sau nhé", "Vậy thôi, cảm ơn", "Cúp máy đi", "Đừng nghe nữa")) check(farewell(bye)) { bye }
        for (other in listOf("Hẹn gặp lại lúc 5 giờ nhé", "Mình không biết nói tạm biệt", "stop the music", "say bye to mom for me", "that's all wrong", "what does goodbye mean", "")) check(!farewell(other)) { other }
    }
    @Test fun hearsHowLoudAWavIs() {
        val loud = loudness(wav(2, 1.0))
        check(loud.size == 50) { loud.size }
        check(loud[6] > .7f && loud[18] == 0f && loud[31] > .7f) { loud.joinToString() }
        for (bad in listOf(ByteArray(0), ByteArray(50), wav(1).copyOf(30), "RIFF????WAVEdata".toByteArray())) check(loudness(bad).isEmpty())
        check(loudness(wav(1).copyOf(20000)).isNotEmpty())  // cut off half way
    }
}
