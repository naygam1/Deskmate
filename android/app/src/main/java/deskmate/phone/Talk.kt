package deskmate.phone

import java.time.temporal.ChronoUnit
import java.time.LocalDateTime
import org.json.JSONObject
import android.provider.AlarmClock
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val HELLOS get() = own("Yeah?|I'm listening.|Hm? Go on.|What's up?", "Ơi?|Mình nghe đây.|Hửm? Bạn nói đi.|Có gì không?").split("|")
private val BYES get() = own("Later, then.|Okay, bye.|See you later.|Okay. I'll be around.", "Vậy lát nhé.|Ừ, tạm biệt.|Hẹn gặp lại.|Ừ. Mình vẫn ở đây.").split("|")

/** Its name may stand at the end: "bye Bolt". What is heard for it is often another word, so any single one will do. */
private val FAREWELL = Regex("""(?:(?:ok|okay|alright|all right|well|so|anyway|thanks|thank you)[\s,.!]+)*""" +
    """(?:(?:good ?)?bye?(?:[\s,-]+bye)*|(?:see|talk to) (?:you|ya)(?: later| soon| tomorrow)?|stop listening|(?:you can )?hang up|that(?:'s| is) all)""" +
    """(?:[\s,.!]+(?:for (?:now|today|tonight)|now|then|thanks|thank you|see (?:you|ya)(?: later| tomorrow)?))*(?:(?<=bye)[\s,]+[^\s,.!?]+)?[\s.!]*""" +
    """|(?:(?:ok|được rồi|được|rồi|thôi|vậy|cảm ơn|cám ơn|bạn|nhé|nha)[\s,.!]+)*(?:tạm biệt|bye(?:[\s,-]+bye)*|(?:hẹn )?gặp (?:lại )?(?:sau|bạn sau|lại)|(?:chỉ )?(?:thế|vậy) thôi""" +
    """|cúp máy|(?:đừng|dừng|ngừng) nghe(?: nữa)?)(?:[\s,.!]+(?:đi|nhé|nha|nào|bạn|em|anh|cậu|cảm ơn|cám ơn))*[\s.!]*""", RegexOption.IGNORE_CASE)

/** "Bye Bolt", "stop listening", "that's all": the same words that end a talk on the PC. */
internal fun farewell(text: String) = FAREWELL.matches(text.trim().replace('’', '\''))

private const val ALONE = 240  // seconds without a word before she hangs up, as on the PC
private const val DEAF = 12    // seconds without any sign of life from the recogniser
private const val TRIES = 6

/** What is going on right now. Resting is muted in a call, and between two questions in the assistant. */
enum class Talking { Starting, Listening, Thinking, Speaking, Resting, Stuck, Over }

/**
 * Talking with her, hands free: she listens, answers in her own voice, then listens again until he hangs up.
 * The phone's speech recognition hears one sentence at a time and gives up easily, so every way it can end leads back to listening here.
 * With [once] she waits after each answer. [over] runs when she ends it herself, or when he does.
 */
@Stable
class Talk(private val context: Context, private val api: Api, private val speaker: Speaker, private val scope: CoroutineScope,
           private val once: Boolean = false, private val aloud: Boolean = true, private val over: () -> Unit = {}) {
    private var step by mutableStateOf(Talking.Starting)
    /** She speaks from the first word you hear to the last. */
    val state get() = if (step != Talking.Over && speaker.speaking && speaker.saying.isNotEmpty()) Talking.Speaking else step
    /** The sentence you hear, or heard last. */
    val saying get() = speaker.saying
    var muted by mutableStateOf(false); private set
    /** What he is saying, or said last. */
    var heard by mutableStateOf(""); private set
    /** Her answer, as far as it is there. */
    var said by mutableStateOf(""); private set
    /** What is wrong, in her words. */
    var note by mutableStateOf(""); private set
    private var level by mutableFloatStateOf(0f)
    /** How loud the one who is talking is this moment, 0 to 1. */
    fun loud() = when (state) { Talking.Speaking -> speaker.loud(); Talking.Listening -> level; else -> 0f }

    @Volatile private var turn = 0  // every time she starts to listen or to answer is one; late news of an older one is dropped
    private var job: Job? = null
    private var ears: SpeechRecognizer? = null
    private var named = true  // it is told which language to listen in
    private var misses = 0
    private var lonely = 0; private var deaf = 0
    private var front = true; private var away = false  // away: he is somewhere else, and she was to listen by now
    private val audio = context.getSystemService(AudioManager::class.java)
    // the music stays paused for the whole call, also between two sentences. The recogniser borrows this focus all the time, so losing it means nothing
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT).build()
    private val unplugged = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {  // never out loud all of a sudden
            speaker.stop()
            if (once) return
            if (!muted) mute()
            note = "Your headphones came off. Tap Unmute to go on."
        }
    }

    fun open() {
        audio.requestAudioFocus(focus)
        context.registerReceiver(unplugged, IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY))
        scope.launch { watch() }
    }

    /** She says hello, then listens. */
    fun hello() {
        val mine = ++turn
        job = scope.launch {
            delay(350)
            said = HELLOS.random(); speaker.speak(said); speaker.quiet()
            if (mine == turn) later(300)
        }
    }

    fun listen() {
        if (step == Talking.Over) return
        away = !front && !muted
        if (muted || !front) { step = Talking.Resting; return }
        if (!SpeechRecognizer.isRecognitionAvailable(context)) return stuck("This phone can't turn speech into words. Install Google's speech service.")
        speaker.stop()  // she never hears herself
        val mine = ++turn
        level = 0f; deaf = 0; step = Talking.Listening
        runCatching {
            val it = ears ?: SpeechRecognizer.createSpeechRecognizer(context).also { fresh -> ears = fresh }
            it.setRecognitionListener(Hearing(mine))
            it.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                .apply { if (named) putExtra(RecognizerIntent.EXTRA_LANGUAGE, tongue) })
        }.onFailure { missed(SpeechRecognizer.ERROR_CLIENT, "") }
    }
    private fun later(ms: Long) {
        if (!muted) step = Talking.Listening
        val mine = ++turn; deaf = -(ms / 1000).toInt()
        scope.launch { delay(ms); if (mine == turn) listen() }
    }
    private fun deafen() { level = 0f; turn++; runCatching { ears?.cancel() } }
    private fun renew() { runCatching { ears?.destroy() }; ears = null }

    private inner class Hearing(private val mine: Int) : RecognitionListener {
        private var partly = ""
        private fun news(what: () -> Unit) { if (mine == turn && step == Talking.Listening) { deaf = 0; what() } }
        private fun Bundle?.words() = this?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty().trim()
        override fun onReadyForSpeech(params: Bundle?) = news { note = "" }
        override fun onRmsChanged(db: Float) = news { level = ((db - 1) / 9).coerceIn(0f, 1f) }
        override fun onPartialResults(results: Bundle?) = news { results.words().let { if (it.isNotEmpty()) { partly = it; heard = it; said = ""; lonely = 0; misses = 0 } } }
        override fun onResults(results: Bundle?) = news { results.words().ifEmpty { partly }.let { if (it.isEmpty()) later(100) else answer(it) } }
        override fun onError(error: Int) = news { missed(error, partly) }
        override fun onBeginningOfSpeech() = news {}
        override fun onEndOfSpeech() = news { level = 0f }
        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEvent(type: Int, params: Bundle?) {}
    }

    /** The recogniser gave up. A quiet room is normal; anything else is tried again, a little later every time. */
    private fun missed(error: Int, partly: String) {
        level = 0f
        when (error) {
            SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT ->
                if (partly.isNotEmpty()) answer(partly) else if (once) step = Talking.Resting else { misses = 0; later(100) }
            SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> stuck("I can't hear you without the microphone.")
            SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED, SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE ->
                if (named) { named = false; later(200) } else stuck("This phone can't write down what you say.")
            else -> {
                val offline = error == SpeechRecognizer.ERROR_NETWORK || error == SpeechRecognizer.ERROR_NETWORK_TIMEOUT || error == SpeechRecognizer.ERROR_SERVER
                if (!offline) renew()  // busy, crashed or confused: a new one knows nothing of that
                if (++misses > TRIES) stuck(if (offline) "Hearing needs the internet, and there is none." else "I can't hear a thing. The microphone is busy.")
                else { if (misses > 1) note = if (offline) "No internet to hear you with. Trying again…" else "Hold on. Trying again…"; later(300L * misses * misses) }
            }
        }
    }
    fun stuck(why: String) { if (step != Talking.Over) { deafen(); note = why; step = Talking.Stuck } }

    /** Something he said or typed: she answers, then listens again. */
    fun answer(text: String) {
        if (step == Talking.Over) return
        job?.cancel(); deafen()
        val mine = turn; val bye = farewell(text)
        heard = text; said = ""; note = ""; misses = 0; lonely = 0; step = Talking.Thinking
        val voice = speaker.begin()
        job = scope.launch {
            val line = if (bye) BYES.random() else clock(context, api, text)
            if (line != null) { said = line; if (aloud) speaker.speak(line) } else {
                var reply = ""; var spokenTo = 0
                io {
                    api.chat(text) { piece ->
                        if (mine != turn) throw CancellationException("he moved on")
                        reply += piece
                        val whole = wholeSentences(reply)
                        if (aloud && whole > spokenTo) { spoken(reply.substring(spokenTo, whole)).forEach { speaker.add(it, voice) }; spokenTo = whole }
                        val now = reply
                        scope.launch { if (mine == turn) said = now }
                    }
                    if (reply.isBlank()) throw java.io.IOException()
                }.onSuccess { if (aloud) spoken(reply.substring(spokenTo)).forEach { speaker.add(it, voice) } }
                    .onFailure { if (mine == turn) {
                        if ((it as? Api.Failure)?.code == 401) return@launch end()  // signed out
                        note = friendly(it); if (aloud) { said = own("I can't reach your PC right now.", "Mình không kết nối được với máy tính của bạn."); speaker.speak(said) }
                    } }
            }
            speaker.quiet()
            if (mine == turn) when { bye -> end(); once -> step = Talking.Resting; else -> later(300) }  // a moment for the room to be quiet again
        }
    }

    /** Enough of that: she stops, and listens. */
    fun interrupt() {
        if (state != Talking.Speaking && step != Talking.Thinking) return
        job?.cancel(); speaker.stop(); later(200)
    }

    fun mute() {
        misses = 0; lonely = 0; note = ""
        if (step == Talking.Stuck) { muted = false; return listen() }  // then the same button says "Try again"
        muted = !muted
        if (step == Talking.Starting || step == Talking.Thinking) return  // she may finish first
        if (muted) { deafen(); step = Talking.Resting } else listen()
    }

    /** Something else is in front: nothing is heard until he is back. */
    fun pause() { front = false; if (step == Talking.Listening) { away = true; deafen(); step = Talking.Resting } }
    fun resume() { front = true; if (away) listen() }
    /** Quiet on both sides, until [listen] or [answer]. */
    fun rest() { if (step != Talking.Over) { job?.cancel(); speaker.stop(); deafen(); note = ""; step = Talking.Resting } }

    fun end() { if (step != Talking.Over) { close(); over() } }
    fun close() {
        if (step == Talking.Over) return
        step = Talking.Over; turn++; job?.cancel(); renew(); speaker.stop()
        audio.abandonAudioFocusRequest(focus); context.unregisterReceiver(unplugged)
    }

    private suspend fun watch() {
        while (step != Talking.Over) {
            delay(1000)
            if (audio.mode == AudioManager.MODE_RINGTONE || audio.mode == AudioManager.MODE_IN_CALL) return end()  // a real phone call goes first
            if (step != Talking.Listening) continue
            if (!once && ++lonely > ALONE) return end()
            if (++deaf > DEAF) { renew(); listen() }  // some recognisers just stop answering
        }
    }
}

private val CLOCK = Regex("""báo thức|hẹn giờ|bấm giờ|đếm ngược|đánh thức|gọi .{0,12}dậy|bao thuc|hen gio|bam gio|dem nguoc|danh thuc|goi .{0,12}day""", RegexOption.IGNORE_CASE)

/** The same with [text] in the language that was picked. The clock's words are English, so the PC puts Vietnamese into that first. */
internal suspend fun clock(context: Context, api: Api, text: String): String? =
    if (!Character.vietnamese) clock(context, text) else if (CLOCK in text) io { api.english(text) }.getOrNull()?.let { clock(context, it) } else null

/** Alarms and timers go to the phone's own clock. Gives the answer, or null when [text] is about something else. */
internal fun clock(context: Context, text: String): String? {
    val wish = Native.maybe("clock", JSONObject().put("text", text).put("now", LocalDateTime.now().truncatedTo(ChronoUnit.MINUTES).toString()).put("clock24", lookOf(context).clock24).put("ringing", false)) ?: return null
    val label = if (wish.isNull("label")) "" else wish.optString("label")
    val order = when (wish.getString("do")) {
        "alarm" -> {
            val minute = wish.getInt("minute"); val days = wish.optJSONArray("days")
            val now = LocalDateTime.now(); val next = now.toLocalDate().atTime(minute / 60, minute % 60).let { if (it > now) it else it.plusDays(1) }
            if (!wish.isNull("date") && wish.optString("date") != next.toLocalDate().toString()) return own("Your phone’s clock only knows the next ${displayTime(minute, lookOf(context).clock24)}. Ask for a reminder instead, that works for any day.",
                "Đồng hồ của điện thoại chỉ đặt được cho ngày gần nhất thôi. Bạn bảo mình nhắc nhé, nhắc thì ngày nào cũng được.")
            Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, minute / 60).putExtra(AlarmClock.EXTRA_MINUTES, minute % 60)
                .apply { if (days != null && days.length() > 0) putExtra(AlarmClock.EXTRA_DAYS, ArrayList((0 until days.length()).map { (days.getInt(it) + 1) % 7 + 1 })) }  // ours begin with Monday as 0, Android's with Sunday as 1
        }
        "timer" -> Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, wish.getInt("seconds"))
        else -> null
    }
    return try {
        context.startActivity((order?.putExtra(AlarmClock.EXTRA_SKIP_UI, true) ?: Intent(AlarmClock.ACTION_SHOW_ALARMS)).apply { if (label.isNotEmpty()) putExtra(AlarmClock.EXTRA_MESSAGE, label) }.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        if (order == null) own("That’s in your phone’s clock.", "Cái đó nằm trong đồng hồ của điện thoại.") else own(wish.getString("say"), whatIsSet(wish))
    } catch (e: Exception) { if (e is ActivityNotFoundException || e is SecurityException) own("Your phone’s clock doesn’t take that from me.", "Đồng hồ của điện thoại không nhận việc đó từ mình.") else throw e }
}

/** An alarm or a timer in Vietnamese; the clock itself only says it in English. */
private fun whatIsSet(wish: JSONObject): String {
    val seconds = wish.optInt("seconds"); val minute = wish.optInt("minute")
    return if (seconds == 0) "Mình đặt báo thức ${minute / 60} giờ${if (minute % 60 > 0) " %02d".format(minute % 60) else ""} rồi."
    else listOf(seconds / 3600 to "tiếng", seconds / 60 % 60 to "phút", seconds % 60 to "giây").filter { it.first > 0 }.joinToString(" ", postfix = ", bắt đầu nhé.") { "${it.first} ${it.second}" }
}
