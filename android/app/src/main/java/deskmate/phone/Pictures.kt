package deskmate.phone

import android.content.Context
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer

private fun scaled(source: ImageDecoder.Source, max: Int): Bitmap =
    ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
        val scale = minOf(1.0, max.toDouble() / maxOf(info.size.width, info.size.height))
        decoder.setTargetSize(maxOf(1, (info.size.width * scale).toInt()), maxOf(1, (info.size.height * scale).toInt()))
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
    }

/** A photo to ask about, small enough to travel quickly. */
fun smallPhoto(context: Context, uri: Uri): ByteArray = ByteArrayOutputStream().also {
    scaled(ImageDecoder.createSource(context.contentResolver, uri), 1280).compress(Bitmap.CompressFormat.JPEG, 82, it)
}.toByteArray()

val LocalAlbum = staticCompositionLocalOf<Album> { error("Album missing") }

/** The character's pictures: its "face", the whole "figure" and it "sitting". They come from the PC and are kept, so they are there without it too. */
class Album(context: Context, private val api: Api) {
    private val kept = File(context.noBackupFilesDir, "character")
    /** Goes up when the PC is back: what could not be fetched without it is tried once more. */
    var again by mutableIntStateOf(0)
    private val cache = object : LruCache<String, ImageBitmap>(48 * 1024 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap) = value.width * value.height * 4
    }
    fun cached(name: String, size: Int): ImageBitmap? = cache.get("${Character.stamp}/$size/$name")
    suspend fun load(name: String, size: Int): ImageBitmap? {
        val stamp = Character.stamp
        if (stamp.isEmpty()) return null
        cached(name, size)?.let { return it }
        val image = io {
            val file = File(kept, "$name $stamp.png")
            if (!file.exists()) {
                val bytes = api.bytes("/api/companion/$name.png")
                kept.mkdirs()
                kept.listFiles { old -> old.name.startsWith("$name ") }?.forEach { it.delete() }
                val fresh = File.createTempFile("new", null, kept); fresh.writeBytes(bytes); fresh.renameTo(file)  // a half one is never taken for a picture
            }
            scaled(ImageDecoder.createSource(ByteBuffer.wrap(file.readBytes())), size).apply { setHasMipMap(true) }.asImageBitmap()  // keeps edges smooth when drawn small
        }.getOrNull() ?: return null
        cache.put("$stamp/$size/$name", image)
        return image
    }
    fun wipe() { cache.evictAll(); kept.deleteRecursively() }
}

@Composable
fun Artwork(name: String, modifier: Modifier, size: Int = 400, crop: ContentScale = ContentScale.Crop, alignment: Alignment = Alignment.TopCenter, frame: Boolean = true) {
    val album = LocalAlbum.current; val stamp = Character.stamp
    val image by produceState(album.cached(name, size), album, name, size, stamp, album.again) { album.load(name, size)?.let { value = it } }  // the old one stays until the new one is there
    image?.let { Image(it, me, modifier, alignment, crop) }
        ?: if (frame) Box(modifier.background(ui.fill), Alignment.Center) { Sign(I.image, color = ui.faint) } else Unit  // [frame]: its place is seen before it is there
}

/** The colours of a picture, far out of focus: air for what stands in front of it. Downwards it thins out to [end]. */
@Composable
internal fun Haze(name: String, modifier: Modifier, strength: Float, end: Float = 0f) {
    val album = LocalAlbum.current; val stamp = Character.stamp
    val far by produceState(album.cached(name, 48), name, stamp, album.again) { value = album.load(name, 48) }
    far?.let {
        Image(it, null, modifier.graphicsLayer { alpha = strength; compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {
            drawContent(); drawRect(Brush.verticalGradient(listOf(Color.Black, Color.Black.copy(alpha = end))), blendMode = BlendMode.DstIn)
        }.blur(30.dp), contentScale = ContentScale.Crop)
    }
}

@Composable
fun Face(size: Dp) = Artwork("face", Modifier.size(size).clip(CircleShape), 160)
