package io.maxbuddy.phone

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import kotlin.math.abs

/**
 * Max's reminders as phone notifications. The PC's list (/api/reminders) is turned into alarms here;
 * ones that disappeared from the list are cancelled. Every 15 minutes the app fetches the list again
 * by itself, so reminders still pop up when the app is closed (as long as it synced before).
 */
object Reminders {
    private const val ACTION_REMIND = "io.maxbuddy.phone.REMIND"
    private const val ACTION_SYNC = "io.maxbuddy.phone.SYNC"
    private const val SYNC_REQUEST = 7001
    private const val HORIZON_MS = 8L * 24 * 60 * 60 * 1000
    const val EXTRA_ID = "id"
    const val EXTRA_TEXT = "text"
    const val EXTRA_KIND = "kind"
    const val EXTRA_AT = "at"

    class Item(val id: String, val atMs: Long, val text: String, val kind: String)

    /** {"reminders":[{"id","at" (seconds),"text","kind"}]} -> items, or null if it isn't that. */
    fun parse(json: String): List<Item>? {
        return try {
            val arr = JSONObject(json).optJSONArray("reminders") ?: return emptyList()
            val out = ArrayList<Item>()
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                val id = o.optString("id")
                val text = o.optString("text")
                val at = o.optDouble("at", Double.NaN)
                if (id.isBlank() || text.isBlank() || at.isNaN()) continue
                out.add(Item(id, (at * 1000).toLong(), text, o.optString("kind", "reminder").ifBlank { "reminder" }))
            }
            out
        } catch (e: JSONException) {
            null
        }
    }

    /** Schedules this list (from the page, or from a background sync) and remembers it. */
    fun schedule(ctx: Context, json: String) {
        val items = parse(json) ?: return
        Prefs.setRemindersJson(ctx, json)
        apply(ctx, items)
    }

    /** After a reboot: put back the alarms from the last list we had. */
    fun rescheduleSaved(ctx: Context) {
        val json = Prefs.remindersJson(ctx) ?: return
        val items = parse(json) ?: return
        apply(ctx, items)
    }

    @Synchronized
    private fun apply(ctx: Context, items: List<Item>) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val now = System.currentTimeMillis()
        val keep = HashSet<String>()
        for (item in items) {
            if (item.atMs <= now || item.atMs > now + HORIZON_MS) continue
            keep.add(item.id)
            val pi = PendingIntent.getBroadcast(
                ctx, requestCode(item.id),
                baseIntent(ctx, item.id)
                    .putExtra(EXTRA_ID, item.id)
                    .putExtra(EXTRA_TEXT, item.text)
                    .putExtra(EXTRA_KIND, item.kind)
                    .putExtra(EXTRA_AT, item.atMs),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            setAlarm(am, item.atMs, pi)
        }
        for (old in Prefs.scheduledIds(ctx) - keep) {
            val pi: PendingIntent? = PendingIntent.getBroadcast(
                ctx, requestCode(old), baseIntent(ctx, old),
                PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE
            )
            if (pi != null) {
                am.cancel(pi)
                pi.cancel()
            }
        }
        Prefs.setScheduledIds(ctx, keep)
    }

    /** A reminder went off: it no longer needs cancelling later. */
    @Synchronized
    fun forget(ctx: Context, id: String) {
        val ids = Prefs.scheduledIds(ctx)
        if (id in ids) Prefs.setScheduledIds(ctx, ids - id)
    }

    private fun baseIntent(ctx: Context, id: String): Intent =
        Intent(ctx, ReminderReceiver::class.java)
            .setAction(ACTION_REMIND)
            .setData(Uri.parse("maxreminder://r/" + Uri.encode(id)))

    fun requestCode(id: String): Int = id.hashCode()

    private fun setAlarm(am: AlarmManager, atMs: Long, pi: PendingIntent) {
        try {
            if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)  // within a few minutes
            }
        } catch (e: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pi)
        }
    }

    /** The background sync: every 15 minutes (roughly; Android batches these to save battery). */
    fun armSync(ctx: Context) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = PendingIntent.getBroadcast(
            ctx, SYNC_REQUEST,
            Intent(ctx, SyncReceiver::class.java).setAction(ACTION_SYNC),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        am.setInexactRepeating(
            AlarmManager.ELAPSED_REALTIME_WAKEUP,
            SystemClock.elapsedRealtime() + 60_000L,
            AlarmManager.INTERVAL_FIFTEEN_MINUTES,
            pi
        )
    }

    /** Fetches /api/reminders and reschedules. Blocking: never call on the main thread. */
    fun syncNow(ctx: Context): Boolean {
        val address = Prefs.address(ctx) ?: return false
        val token = Prefs.token(ctx, address) ?: return false
        return try {
            val r = Net.get("http://$address/api/reminders", token, 5000, 10000)
            if (r.code == 200) {
                schedule(ctx, r.body)
                true
            } else {
                false
            }
        } catch (e: IOException) {
            false
        }
    }

    /**
     * The page asked for a notification: if it's a reminder the phone already has an alarm for (going off
     * right now), reuse that notification's number so it doesn't show twice.
     */
    fun notificationIdFor(ctx: Context, text: String): Int? {
        val json = Prefs.remindersJson(ctx) ?: return null
        val now = System.currentTimeMillis()
        val hit = parse(json)?.firstOrNull { it.text.trim() == text.trim() && abs(it.atMs - now) < 3 * 60 * 1000 }
        return hit?.let { requestCode(it.id) }
    }
}
