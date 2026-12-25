package deskmate.phone

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.SystemClock
import android.speech.tts.TextToSpeech
import android.text.format.DateFormat
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.graphics.toArgb
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withContext
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.math.log10

suspend fun <T> io(block: () -> T): Result<T> = withContext(Dispatchers.IO) { runCatching(block) }

fun prefs(context: Context) = context.getSharedPreferences("app", Context.MODE_PRIVATE)

/** What signs him in. It has a file of its own, because the settings go into Google's backup and this must not (res/xml/backup.xml). */
private fun secret(context: Context) = context.getSharedPreferences("session", Context.MODE_PRIVATE)
fun sessionOf(context: Context): String = secret(context).getString("session", "")!!
/** Empty when he signs out. */
fun keepSession(context: Context, session: String) {
    secret(context).edit().putString("session", session).commit()
}

/** What the PC's pairing picture leads here with: where the PC is, and the code that lets this phone in once. */
class PcLink(val pc: String, val code: String)

/** Null without one, or when the app is only brought back from the list of recent apps, long after it was used. */
fun pcLink(intent: Intent): PcLink? {
    val data = intent.data?.takeIf { it.isHierarchical && intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0 } ?: return null
    return PcLink(data.getQueryParameter("pc")?.ifBlank { null } ?: return null, data.getQueryParameter("code")?.takeIf { it.matches(Regex("\\w+")) } ?: return null)
}

fun apiFrom(context: Context): Api = prefs(context).let {
    Api(it.getString("url", "")!!, sessionOf(context), it.getString("away", "")!!)
}

/** Errors in words a person can act on. */
fun friendly(e: Throwable): String = when {
    e is Api.Failure && e.code == 401 -> "Signed out. Sign in again."
    e is Api.Failure && e.code == 503 && (e.message ?: "").contains("PC") -> "Deskmate isn’t open on your PC."
    e is Api.Failure -> e.message ?: "That didn’t work."
    e is java.net.SocketTimeoutException -> "Your PC took too long to answer."
    e is java.io.IOException -> "I can’t reach your PC. Is it on, with Deskmate open, and is this phone on the same Wi-Fi?"
    else -> e.message ?: "Something went wrong."
}

/** His look, read without opening the app. Right after a restart it can't be read yet. */
fun lookOf(context: Context): Look = lookFrom(runCatching { prefs(context).getString("look", null) }.getOrNull(), DEFAULTS + ("clock24" to DateFormat.is24HourFormat(context)))

/** Opens the app at one of its pages. If it is open already, that one is used and not a second copy. */
fun openApp(context: Context, page: Spot): PendingIntent = PendingIntent.getActivity(context, page.ordinal,
    Intent(context, MainActivity::class.java).putExtra("page", page.name).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

/** A notification from her. */
fun letter(context: Context, channel: String, title: String, text: String, page: Spot): NotificationCompat.Builder {
    context.getSystemService(NotificationManager::class.java).createNotificationChannels(listOf(
        NotificationChannel("character", "Messages", NotificationManager.IMPORTANCE_DEFAULT),
        NotificationChannel("reminders", "Reminders", NotificationManager.IMPORTANCE_HIGH)))
    return NotificationCompat.Builder(context, channel).setSmallIcon(R.drawable.ic_tile).setColor(colour(lookOf(context).accent).toArgb())
        .setContentTitle(title).setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text))
        .setContentIntent(openApp(context, page)).setAutoCancel(true)
}
fun NotificationCompat.Builder.post(context: Context, tag: String, id: Int) {
    runCatching { context.getSystemService(NotificationManager::class.java).notify(tag, id, build()) }
}
fun notify(context: Context, id: Int, text: String) = letter(context, "character", me, text, Spot.home).post(context, "character", id)

/** Splits a reply into sentences to speak, without stage directions like *looks away* or (sighs). */
fun spoken(text: String): List<String> =
    Regex("""\*[^*]*\*|\([^)]*\)""").replace(text, " ")
        .split(Regex("""(?<=[.!?…~])\s+|\n+""")).map { it.trim() }.filter { it.any(Char::isLetterOrDigit) }

/** How much of a reply that is still arriving is whole sentences: up to the last sentence end that
 *  more text already follows (the rest may still grow). */
fun wholeSentences(text: String): Int =
    Regex("""[.!?…~]+["”']?\s|\n""").findAll(text).lastOrNull()?.range?.last?.plus(1) ?: 0

/** How loud a WAV is, 25 times a second (0 to 1), so that the picture can follow the voice. Empty if it isn't plain 16-bit sound. */
fun loudness(wav: ByteArray): FloatArray {
    val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
    var at = 12; var step = 0
    while (at + 8 <= wav.size) {
        val from = at + 8; val size = b.getInt(at + 4)
        when (String(wav, at, 4, Charsets.US_ASCII)) {
            "fmt " -> if (from + 16 <= wav.size && b.getShort(from).toInt() == 1 && b.getShort(from + 14).toInt() == 16) step = b.getShort(from + 2) * b.getInt(from + 4) / 25
            "data" -> {
                val count = (if (size in 1..wav.size - from) size else wav.size - from) / 2  // a WAV that was streamed doesn't know its length
                if (step !in 1..200_000) return FloatArray(0)
                return FloatArray((count + step - 1) / step) { i ->
                    var sum = 0.0; val some = i * step until minOf(count, (i + 1) * step) step 4
                    for (n in some) sum += (b.getShort(from + n * 2) / 32768.0).let { it * it }
                    ((10 * log10(sum / some.count() + 1e-9) + 42) / 30).toFloat().coerceIn(0f, 1f)
                }
            }
        }
        if (size !in 0..wav.size - from) break
        at = from + size + size % 2
    }
    return FloatArray(0)
}

/**
 * the character's voice on the phone: each sentence is made by the PC and played
 * here, one after another, while the next is fetched. If the PC can't speak, the phone's own
 * voice reads it instead. [speaking] is true while anything is queued or playing.
 */
class Speaker(context: Context, private val api: Api) : TextToSpeech.OnInitListener {
    private class Clip(val turn: Int, val file: File?, val text: String, val loud: FloatArray)
    private val dir = context.cacheDir
    private var ready = false
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext, this)
    // all of these change only under the lock on this
    @Volatile private var turn = 0
    private var pending = 0
    private var done: CountDownLatch? = null
    private var loud = FloatArray(0)
    @Volatile private var since = 0L
    private val fetch = LinkedBlockingQueue<Pair<Int, String>>()
    private val play = LinkedBlockingQueue<Clip>()
    var speaking by mutableStateOf(false); private set
    /** The sentence of this reply you hear, or heard last; empty while her voice is still on its way. */
    var saying by mutableStateOf(""); private set
    private val audio = context.getSystemService(AudioManager::class.java)
    private val sound = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
    // music gets quieter while she talks; when something needs the phone for itself (a call, an alarm, the microphone) she stops
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(sound)
        .setOnAudioFocusChangeListener { if (it == AudioManager.AUDIOFOCUS_LOSS || it == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) stop() }.build()
    @Volatile private var closed = false
    private val workers = listOf(thread { fetch.take().let { (t, text) -> fetchOne(t, text) } }, thread { playOne(play.take()) })

    /** Does [work] again and again until [close]. */
    private fun thread(work: () -> Unit) = Thread({ runCatching { while (!closed) work() } }, "voice").apply { isDaemon = true; start() }

    override fun onInit(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        tts.setPitch(1.12f); tts.setSpeechRate(1.02f)
        tts.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
            override fun onStart(id: String?) {}
            override fun onRangeStart(id: String?, start: Int, end: Int, frame: Int) { since = SystemClock.uptimeMillis() }
            override fun onDone(id: String?) = over()
            @Deprecated("old API") override fun onError(id: String?) = over()
            private fun over() = synchronized(this@Speaker) { done?.countDown() ?: Unit }
        })
        ready = true
    }

    /** Sets the phone's own voice to the language that was picked, if it speaks it. */
    private fun knowsIt(): Boolean {
        val one = (if (Character.vietnamese) listOf(Locale.forLanguageTag(tongue)) else listOf(Locale.US, Locale.UK, Locale.ENGLISH))
            .firstOrNull { tts.isLanguageAvailable(it) >= TextToSpeech.LANG_AVAILABLE } ?: return false
        tts.language = one
        return true
    }

    /** A new reply: whatever she was still saying stops. Give what comes back to [add], then nothing of an older reply is said any more. */
    @Synchronized fun begin(): Int { stop(); saying = ""; return turn }

    /** One more sentence of a reply. */
    @Synchronized fun add(sentence: String, reply: Int) {
        if (reply != turn || pending == 0 && audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_FAILED) return  // failed: he is on the phone
        pending++; speaking = true
        fetch.put(reply to sentence)
    }

    fun speak(text: String) { val reply = begin(); spoken(text).forEach { add(it, reply) } }

    /** Waits until she has said everything, or was stopped. */
    suspend fun quiet() { snapshotFlow { speaking }.first { !it } }

    /** How loud she is this moment, 0 to 1. The phone's own voice only tells when a word begins. */
    fun loud(): Float {
        if (!speaking || saying.isEmpty()) return 0f
        val t = SystemClock.uptimeMillis() - since; val all = loud
        return if (all.isEmpty()) maxOf(0f, .8f - t / 300f) else all.getOrElse((t / 40).toInt()) { 0f }
    }

    @Synchronized fun stop() {
        turn++; fetch.clear()
        while (true) (play.poll() ?: break).file?.delete()
        done?.countDown()  // the voice thread lets go of its player at once
        if (pending > 0) { runCatching { tts.stop() }; audio.abandonAudioFocusRequest(focus) }
        pending = 0; speaking = false
    }

    fun close() { closed = true; stop(); workers.forEach { it.interrupt() }; runCatching { tts.shutdown() } }

    private fun fetchOne(t: Int, text: String) {
        if (t != turn) return
        var wave = FloatArray(0)
        val file = runCatching {
            val wav = api.speech(text)
            wave = loudness(wav)
            File.createTempFile("said", ".wav", dir).apply { writeBytes(wav) }
        }.getOrNull()
        synchronized(this) { if (t == turn) play.put(Clip(t, file, text, wave)) else file?.delete() }
    }

    private fun playOne(clip: Clip) {
        val player = if (clip.file == null) null else MediaPlayer()
        val end = CountDownLatch(1)
        fun begins(start: () -> Unit) = synchronized(this) {
            if (clip.turn == turn) { done = end; loud = clip.loud; since = SystemClock.uptimeMillis(); start(); saying = clip.text; true } else false
        }
        try {
            if (player != null) {
                player.setAudioAttributes(sound); player.setDataSource(clip.file!!.path); player.prepare()
                player.setOnCompletionListener { end.countDown() }; player.setOnErrorListener { _, _, _ -> end.countDown(); true }
                if (begins(player::start)) end.await(60, TimeUnit.SECONDS)
            } else if (ready && knowsIt() && begins { tts.speak(clip.text, TextToSpeech.QUEUE_FLUSH, null, "said") }) end.await(60, TimeUnit.SECONDS)
        } catch (stopped: InterruptedException) { throw stopped
        } catch (_: Exception) {  // a broken clip: on to the next sentence
        } finally {
            runCatching { player?.release() }; clip.file?.delete()
            synchronized(this) {
                if (clip.turn == turn && --pending == 0) { speaking = false; audio.abandonAudioFocusRequest(focus) }
            }
        }
    }
}
