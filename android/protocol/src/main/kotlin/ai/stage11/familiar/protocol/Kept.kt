package ai.stage11.familiar.protocol

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.io.FileOutputStream

/**
 * What the phone sent that the server has not yet answered, kept on disk beside the recording (`kept.json`) and sent
 * again on every new link until it is settled: a typed line (`say`) or a rating (`react`) by its `ref`, which the server
 * takes once whatever the repeats (PROTOCOL.md `say`, `react` *(w7)*), and an off-the-record tap (`ai_out`, `ai_in`)
 * until the server's gate agrees. Each keeps its barrier: the samples recorded before it, which go first.
 */
class Kept(private val file: File) {
    /** *(w17)* [at]: when his gate tap was made (ms since 1970), kept on the phone and never sent. */
    data class Entry(val key: String, val barrier: Long, val message: JsonObject, val at: Long? = null) {
        val type: String get() = message.str("type").orEmpty()
        val isGate: Boolean get() = type == "ai_out" || type == "ai_in"
    }

    private val entries = mutableListOf<Entry>()
    private var seq = 0L
    /**
     * *(w17)* The recording's removals ([LocalSession.Meta.removals]) these barriers have moved with, written on every
     * entry once there has been one (the list stays a list: an older build reads it as before). With no entry there is
     * nothing to move: null, and the next [follow] takes the recording's count.
     */
    var removals: Int? = null
        private set

    init {
        runCatching {
            (Json.parseToJsonElement(file.readText()) as JsonArray).forEach { item ->
                val o = item as JsonObject
                entries += Entry(o.str("key")!!, o.long("barrier") ?: 0, o.obj("message")!!, o.long("at"))
                o.long("removals")?.let { removals = it.toInt() }
            }
        }
        if (entries.isNotEmpty() && removals == null) removals = 0
        seq = entries.mapNotNull { it.key.removePrefix(GATE).toLongOrNull() }.maxOrNull() ?: 0
    }

    val all: List<Entry> get() = entries.toList()
    val gates: List<Entry> get() = entries.filter { it.isGate }

    fun contains(key: String) = entries.any { it.key == key }

    fun add(key: String, barrier: Long, message: JsonObject, at: Long? = null): Entry {
        val entry = Entry(key, barrier, message, at)
        entries.removeAll { it.key == key }
        entries += entry
        save()
        return entry
    }

    /** A gate tap gets its own key, in order; *(w17)* `at`, when he tapped. */
    fun addGate(barrier: Long, message: JsonObject, at: Long? = null): Entry = add(GATE + (++seq), barrier, message, at)

    fun remove(keys: Collection<String>): Boolean {
        val removed = entries.removeAll { it.key in keys }
        if (removed) save()
        return removed
    }

    /** Barriers past a cut of the recording move back to it. */
    fun clamp(samples: Long) {
        var changed = false
        for (i in entries.indices) {
            if (entries[i].barrier > samples) {
                entries[i] = entries[i].copy(barrier = samples)
                changed = true
            }
        }
        if (changed) save()
    }

    /**
     * *(w17)* Spans left the recording: every barrier moves with the samples it follows, once per removal, in the same
     * write as the count. `removals` is the recording's count now; `last` moves a barrier as its last removal did. One
     * behind: moved by `last`. Further behind (kills between both files, twice): every barrier past the file's end,
     * `written`, comes back to it.
     */
    fun follow(removals: Int, last: ((Long) -> Long)?, written: Long) {
        val had = this.removals
        this.removals = removals
        if (had == null || had == removals) return
        val by: (Long) -> Long = if (removals == had + 1 && last != null) last else { b -> minOf(b, written) }
        for (i in entries.indices) entries[i] = entries[i].copy(barrier = by(entries[i].barrier))
        save()
    }

    private fun save() {
        val count = removals ?: 0
        if (entries.isNotEmpty()) removals = count
        val body = buildJsonArray {
            for (e in entries) add(buildJsonObject {
                put("key", e.key)
                put("barrier", e.barrier)
                put("message", e.message)
                e.at?.let { put("at", it) }
                if (count > 0) put("removals", count)
            })
        }
        val tmp = File(file.parentFile, file.name + ".tmp")
        FileOutputStream(tmp).use { stream ->
            stream.write(body.toString().toByteArray())
            stream.fd.sync()
        }
        check(tmp.renameTo(file)) { "could not write $file" }
    }

    companion object {
        const val FILE = "kept.json"
        const val GATE = "gate-"
    }
}
