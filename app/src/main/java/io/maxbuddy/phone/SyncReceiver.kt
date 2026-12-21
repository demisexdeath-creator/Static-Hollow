package io.maxbuddy.phone

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Every ~15 minutes: fetch Max's reminders from the PC and reschedule them. */
class SyncReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        val pending = goAsync()
        Thread {
            try {
                Reminders.syncNow(app)
            } catch (e: Exception) {
                // the PC isn't reachable right now; try again next time
            } finally {
                pending.finish()
            }
        }.start()
    }
}
