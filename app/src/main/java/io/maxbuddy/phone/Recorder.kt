package io.maxbuddy.phone

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Records your voice as 16 kHz mono 16-bit WAV (what Max's speech recognition likes best). Max 60 s. */
class Recorder(private val cacheDir: File) {
    @Volatile private var running = false
    private var thread: Thread? = null
    private var record: AudioRecord? = null
    private val pcm = ByteArrayOutputStream()

    val isRecording: Boolean
        get() = running

    /** The caller must already have the RECORD_AUDIO permission. */
    @SuppressLint("MissingPermission")
    @Synchronized
    fun start(): Boolean {
        if (running) return true
        val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (min <= 0) return false
        val chunk = maxOf(min, RATE / 5 * 2)  // about 200 ms per read
        val r = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, chunk * 2)
        } catch (e: IllegalArgumentException) {
            return false
        } catch (e: SecurityException) {
            return false
        }
        if (r.state != AudioRecord.STATE_INITIALIZED) {
            r.release()
            return false
        }
        synchronized(pcm) { pcm.reset() }
        try {
            r.startRecording()
        } catch (e: IllegalStateException) {
            r.release()
            return false
        }
        record = r
        running = true
        val t = Thread({
            val buf = ByteArray(chunk)
            while (running) {
                val n = r.read(buf, 0, buf.size)
                if (n < 0) break
                if (n > 0) {
                    synchronized(pcm) {
                        val room = MAX_BYTES - pcm.size()
                        if (room > 0) pcm.write(buf, 0, minOf(n, room))
                    }
                }
                if (pcm.size() >= MAX_BYTES) break  // 60 seconds: stop listening, wait for stop()
            }
        }, "max-mic")
        thread = t
        t.start()
        return true
    }

    /**
     * Stops, writes the clip to a new cacheDir/voice*.wav and returns it (null if almost nothing was recorded,
     * or it couldn't be written). Each clip gets its own file: one can still be uploading while the next stops.
     */
    @Synchronized
    fun stop(): File? {
        val r = record ?: return null
        running = false
        try {
            thread?.join(1500)
        } catch (e: InterruptedException) {
            Thread.currentThread().interrupt()
        }
        thread = null
        try {
            r.stop()
        } catch (e: IllegalStateException) {
            // already stopped
        }
        r.release()
        record = null
        val data = synchronized(pcm) { pcm.toByteArray() }
        if (data.size < RATE / 5) return null  // under 0.1 s
        var f: File? = null
        return try {
            val out = File.createTempFile("voice", ".wav", cacheDir)
            f = out
            out.outputStream().use {
                it.write(wavHeader(data.size))
                it.write(data)
            }
            out
        } catch (e: IOException) {
            f?.delete()   // disk full or cache gone: no clip rather than a crash
            null
        }
    }

    companion object {
        const val RATE = 16000
        const val MAX_BYTES = RATE * 2 * 60

        fun wavHeader(dataBytes: Int, rate: Int = RATE, channels: Int = 1, bits: Int = 16): ByteArray {
            val byteRate = rate * channels * bits / 8
            val b = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
            b.put("RIFF".toByteArray(Charsets.US_ASCII))
            b.putInt(36 + dataBytes)
            b.put("WAVE".toByteArray(Charsets.US_ASCII))
            b.put("fmt ".toByteArray(Charsets.US_ASCII))
            b.putInt(16)                                  // fmt chunk size
            b.putShort(1)                                 // PCM
            b.putShort(channels.toShort())
            b.putInt(rate)
            b.putInt(byteRate)
            b.putShort((channels * bits / 8).toShort())   // block align
            b.putShort(bits.toShort())
            b.put("data".toByteArray(Charsets.US_ASCII))
            b.putInt(dataBytes)
            return b.array()
        }
    }
}
