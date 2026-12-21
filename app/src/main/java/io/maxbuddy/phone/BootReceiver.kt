package io.maxbuddy.phone

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** After a restart (or an app update) alarms are gone: put them back and restart the background sync. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action
        if (action != Intent.ACTION_BOOT_COMPLETED && action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val app = context.applicationContext
        Reminders.armSync(app)
        val pending = goAsync()
        Thread {
            try {
                Reminders.rescheduleSaved(app)
                Reminders.syncNow(app)
            } catch (e: Exception) {
                // nothing to do
            } finally {
                pending.finish()
            }
        }.start()
    }
}
