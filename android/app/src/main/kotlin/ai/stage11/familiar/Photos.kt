package ai.stage11.familiar

import android.content.Context
import android.graphics.BitmapFactory
import android.util.Log
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** A person card's photo (`GET <server>/people/<slug>/photo`), cached in memory and on disk. Call off the main thread. */
object Photos {
    private val memory = HashMap<String, ImageBitmap>()
    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder().callTimeout(10, TimeUnit.SECONDS).build()
    }
    private lateinit var folder: File

    fun init(context: Context) {
        folder = File(context.cacheDir, "photos").apply { mkdirs() }
    }

    fun load(server: String, path: String): ImageBitmap? {
        val url = Familiar.httpBase(server) + path
        synchronized(memory) { memory[url]?.let { return it } }
        val file = File(folder, sha(url))
        val bytes = if (file.isFile) {
            file.readBytes()
        } else {
            runCatching {
                client.newCall(Request.Builder().url(url).build()).execute().use { r ->
                    if (!r.isSuccessful) null else r.body?.bytes()
                }
            }.onFailure { Log.w("Familiar", "photo $path: $it") }.getOrNull()?.also { file.writeBytes(it) }
        } ?: return null
        val image = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() ?: return null
        synchronized(memory) { memory[url] = image }
        return image
    }

    private fun sha(s: String): String =
        MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
}
