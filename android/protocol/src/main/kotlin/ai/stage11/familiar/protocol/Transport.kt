package ai.stage11.familiar.protocol

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.util.concurrent.TimeUnit

/** One WebSocket to the server. Sends queue; `queuedBytes` says how much has not yet gone out. */
interface Link {
    fun send(text: String): Boolean
    fun send(bytes: ByteArray): Boolean
    val queuedBytes: Long
    fun close()
}

/** What a link reports, on any thread. `closed` comes once, for a failure or a close from either side. */
interface LinkEvents {
    fun text(text: String)
    fun closed(why: String)
}

fun interface Transport {
    fun open(url: String, events: LinkEvents): Link
}

class OkHttpTransport(private val client: OkHttpClient = defaultClient()) : Transport {
    override fun open(url: String, events: LinkEvents): Link {
        val socket = client.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) = events.text(text)
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) = Unit
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                events.closed("closed $code $reason")
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = events.closed("closed $code")
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) =
                events.closed("failed: ${t.javaClass.simpleName} ${t.message ?: ""}".trim())
        })
        return object : Link {
            override fun send(text: String) = socket.send(text)
            override fun send(bytes: ByteArray) = socket.send(bytes.toByteString())
            override val queuedBytes: Long get() = socket.queueSize()
            override fun close() {
                if (!socket.close(1000, null)) socket.cancel()
            }
        }
    }

    companion object {
        /**
         * Pings find a link that died unseen (a phone walking out of Wi-Fi): OkHttp fails it when a ping's pong has not
         * come by the next ping, so within 5 to 10 s. (w17) At 20 s the screen said ATLAS LIVE for 30 to 38 s after
         * the Pixel lost its network (Dec 3). A ping is a few bytes beside the audio's five frames a second.
         */
        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.SECONDS)
            .pingInterval(PING_SECONDS, TimeUnit.SECONDS)
            .build()

        const val PING_SECONDS = 5L
    }
}
