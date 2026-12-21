package io.maxbuddy.phone

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** One of Max's reminders, timers or alarms is due: show it. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getStringExtra(Reminders.EXTRA_ID) ?: return
        val text = intent.getStringExtra(Reminders.EXTRA_TEXT) ?: return
        val kind = intent.getStringExtra(Reminders.EXTRA_KIND) ?: "reminder"
        val shown = when (kind) {
            "timer" -> context.getString(R.string.kind_timer) + ": " + text
            "alarm" -> context.getString(R.string.kind_alarm) + ": " + text
            else -> text
        }
        Notify.show(context, context.getString(R.string.notify_title), shown, Notify.CH_REMINDERS,
            Reminders.requestCode(id))
        Reminders.forget(context, id)
    }
}
