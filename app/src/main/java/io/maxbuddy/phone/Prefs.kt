package io.maxbuddy.phone

import android.content.Context
import android.content.SharedPreferences

/** Everything the app keeps: the PC's address, its pairing token, and the reminders it scheduled. */
object Prefs {
    private const val FILE = "max_phone"
    const val DEFAULT_PORT = 47830

    private fun sp(ctx: Context): SharedPreferences =
        ctx.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun address(ctx: Context): String? = sp(ctx).getString("address", null)?.takeIf { it.isNotBlank() }

    fun setAddress(ctx: Context, address: String) {
        sp(ctx).edit().putString("address", address).apply()
    }

    /** Each PC address has its own token, so switching PCs means pairing again. */
    fun token(ctx: Context, address: String? = address(ctx)): String? {
        if (address.isNullOrBlank()) return null
        return sp(ctx).getString("token@$address", null)?.takeIf { it.isNotBlank() }
    }

    fun setToken(ctx: Context, address: String, token: String?) {
        if (address.isBlank()) return
        val e = sp(ctx).edit()
        if (token.isNullOrBlank()) e.remove("token@$address") else e.putString("token@$address", token)
        e.apply()
    }

    fun remindersJson(ctx: Context): String? = sp(ctx).getString("reminders_json", null)

    fun setRemindersJson(ctx: Context, json: String) {
        sp(ctx).edit().putString("reminders_json", json).apply()
    }

    fun scheduledIds(ctx: Context): Set<String> = sp(ctx).getStringSet("scheduled_ids", null)?.toSet() ?: emptySet()

    fun setScheduledIds(ctx: Context, ids: Set<String>) {
        sp(ctx).edit().putStringSet("scheduled_ids", HashSet(ids)).apply()
    }

    fun asked(ctx: Context, what: String): Boolean = sp(ctx).getBoolean("asked_$what", false)

    fun setAsked(ctx: Context, what: String) {
        sp(ctx).edit().putBoolean("asked_$what", true).apply()
    }

    /**
     * Turns what you typed into "host:port": "http://192.168.1.5:47830/" -> "192.168.1.5:47830",
     * "my-pc.tailnet.ts.net" -> "my-pc.tailnet.ts.net:47830". Null if it doesn't look like an address.
     */
    fun normalize(raw: String): String? {
        var s = raw.trim().lowercase()
        s = s.removePrefix("http://").removePrefix("https://")
        s = s.substringBefore('/').substringBefore('?').substringBefore('#').trim()
        if (s.isEmpty() || s.any { it.isWhitespace() } || s.startsWith("[")) return null
        val colon = s.lastIndexOf(':')
        val host: String
        val port: Int
        if (colon >= 0) {
            host = s.substring(0, colon)
            port = s.substring(colon + 1).toIntOrNull() ?: return null
        } else {
            host = s
            port = DEFAULT_PORT
        }
        if (host.isEmpty() || port !in 1..65535) return null
        if (!host.all { it.isLetterOrDigit() || it == '.' || it == '-' || it == '_' }) return null
        if (host.startsWith(".") || host.endsWith(".")) return null
        return "$host:$port"
    }
}
