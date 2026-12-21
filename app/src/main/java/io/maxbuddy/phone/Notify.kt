package io.maxbuddy.phone

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

/** Phone notifications and vibration. */
object Notify {
    const val CH_REMINDERS = "reminders"
    const val CH_MAX = "max"
    private const val ACCENT = 0xFF2FD3A7.toInt()

    fun ensureChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val reminders = NotificationChannel(
            CH_REMINDERS, ctx.getString(R.string.channel_reminders), NotificationManager.IMPORTANCE_HIGH
        )
        reminders.description = ctx.getString(R.string.channel_reminders_desc)
        reminders.enableVibration(true)
        val max = NotificationChannel(CH_MAX, ctx.getString(R.string.channel_max), NotificationManager.IMPORTANCE_DEFAULT)
        max.description = ctx.getString(R.string.channel_max_desc)
        nm.createNotificationChannels(listOf(reminders, max))
    }

    /**
     * Would Android show a notification from Max right now? False when notifications are off for the app
     * (13+: the POST_NOTIFICATIONS permission; any version: the switch in Settings), or for that channel.
     */
    fun canPost(ctx: Context, channel: String? = null): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) return false
        if (!NotificationManagerCompat.from(ctx).areNotificationsEnabled()) return false
        if (channel != null) {
            val ch = ctx.getSystemService(NotificationManager::class.java)?.getNotificationChannel(channel)
            if (ch != null && ch.importance == NotificationManager.IMPORTANCE_NONE) return false
        }
        return true
    }

    /**
     * Shows a notification; tapping it opens the app. False if it couldn't be shown (notifications off).
     * quietIfShowing: if a notification with this id is already up, update it without a second sound/buzz.
     */
    fun show(
        ctx: Context, title: String, text: String, channel: String = CH_MAX, id: Int = nextId(),
        quietIfShowing: Boolean = false
    ): Boolean {
        if (text.isBlank() || !canPost(ctx, channel)) return false
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return false
        ensureChannels(ctx)
        val open = PendingIntent.getActivity(
            ctx, 0,
            Intent(ctx, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(ctx, channel)
            .setSmallIcon(R.drawable.ic_stat_max)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setColor(ACCENT)
            .setAutoCancel(true)
            .setContentIntent(open)
            .setCategory(if (channel == CH_REMINDERS) Notification.CATEGORY_REMINDER else Notification.CATEGORY_MESSAGE)
            .setOnlyAlertOnce(quietIfShowing)
            .build()
        return try {
            nm.notify(id, n)
            true
        } catch (e: SecurityException) {
            false   // notifications turned off for this app
        }
    }

    private var counter = 0

    @Synchronized
    private fun nextId(): Int {
        counter = (counter + 1) % 1000
        return 50_000 + counter
    }

    fun vibrate(ctx: Context, ms: Long) {
        val v = vibrator(ctx) ?: return
        if (!v.hasVibrator()) return
        try {
            v.vibrate(VibrationEffect.createOneShot(ms.coerceIn(1L, 5000L), VibrationEffect.DEFAULT_AMPLITUDE))
        } catch (e: SecurityException) {
            // no vibrate permission
        }
    }

    @Suppress("DEPRECATION")
    private fun vibrator(ctx: Context): Vibrator? =
        if (Build.VERSION.SDK_INT >= 31) {
            ctx.getSystemService(VibratorManager::class.java)?.defaultVibrator
        } else {
            ctx.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
        }
}
