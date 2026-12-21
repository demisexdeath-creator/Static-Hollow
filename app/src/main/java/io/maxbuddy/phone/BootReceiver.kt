package io.maxbuddy.phone

import android.app.AlarmManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * After a restart (or an app update) alarms are gone: put them back and restart the background sync.
 * Also when Android 12/12L lets the app use exact alarms again (Settings > Alarms & reminders), so the
 * reminders scheduled while it couldn't are set again on time.
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action
        if (action != Intent.ACTION_BOOT_COMPLETED &&
            action != Intent.ACTION_MY_PACKAGE_REPLACED &&
            action != AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED
        ) return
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
