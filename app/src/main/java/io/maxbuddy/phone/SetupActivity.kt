package io.maxbuddy.phone

import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import java.net.Inet4Address
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/** First run (or "Change address"): type the PC's address, or let the app find it on this Wi-Fi. */
class SetupActivity : AppCompatActivity() {
    private lateinit var addressField: EditText
    private lateinit var statusText: TextView
    private lateinit var progress: ProgressBar
    private lateinit var foundList: LinearLayout
    private lateinit var connectButton: Button
    private lateinit var findButton: Button

    private val io: ExecutorService = Executors.newSingleThreadExecutor()
    private var scanPool: ExecutorService? = null
    private val generation = AtomicInteger(0)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)
        val root = findViewById<View>(R.id.setup_root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
            WindowInsetsCompat.CONSUMED
        }

        addressField = findViewById(R.id.address)
        statusText = findViewById(R.id.status)
        progress = findViewById(R.id.progress)
        foundList = findViewById(R.id.found_list)
        connectButton = findViewById(R.id.connect)
        findButton = findViewById(R.id.find)

        Prefs.address(this)?.let { addressField.setText(it) }
        connectButton.setOnClickListener { connect(addressField.text.toString()) }
        findButton.setOnClickListener { findPcs() }
        addressField.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO || actionId == EditorInfo.IME_ACTION_DONE) {
                connect(addressField.text.toString())
                true
            } else {
                false
            }
        }
        if (intent.getBooleanExtra(EXTRA_CHANGE, false) && Prefs.address(this) != null) {
            if (intent.getBooleanExtra(EXTRA_OFFLINE, false)) statusText.text = getString(R.string.offline_body)
            // Changed your mind? Back goes to Max on the PC you already had, instead of closing the app.
            // A fresh task with MainActivity at its root, like after Connect (MainActivity is singleTask anyway).
            onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    startActivity(
                        Intent(this@SetupActivity, MainActivity::class.java)
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                    )
                    finish()
                }
            })
        }
    }

    private fun busy(on: Boolean) {
        // INVISIBLE, not GONE: the views below (the found PCs) must not move when a scan ends, or a tap aimed
        // at a found PC lands next to it.
        progress.visibility = if (on) View.VISIBLE else View.INVISIBLE
        connectButton.isEnabled = !on
        findButton.isEnabled = !on
    }

    /** Done typing: put the keyboard away and take focus off the address field, before the screen changes. */
    private fun doneTyping() {
        getSystemService(InputMethodManager::class.java)?.hideSoftInputFromWindow(addressField.windowToken, 0)
        addressField.clearFocus()
    }

    private fun connect(raw: String) {
        statusText.minHeight = 0
        val address = Prefs.normalize(raw)
        if (address == null) {
            statusText.text = getString(R.string.setup_bad_address)   // keyboard stays up to fix it
            return
        }
        doneTyping()
        generation.incrementAndGet()          // stop listening to any scan still running
        scanPool?.shutdownNow()
        busy(true)
        statusText.text = getString(R.string.setup_checking, address)
        io.execute {
            val result = Net.hello(address, 3000, 4000)
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                busy(false)
                when (result) {
                    is Net.Hello.Max -> {
                        Prefs.setAddress(this, address)
                        startActivity(
                            Intent(this, MainActivity::class.java)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                        )
                        finish()
                    }
                    is Net.Hello.NotMax -> statusText.text = getString(R.string.setup_not_max, address)
                    is Net.Hello.Unreachable -> statusText.text = getString(R.string.setup_cant_reach, address)
                }
            }
        }
    }

    /** Asks every address on this Wi-Fi (x.x.x.1 to x.x.x.254) whether Max's phone link is there. */
    private fun findPcs() {
        // Keyboard away now, while nothing is listed yet: the screen settles during the scan instead of
        // shifting just when the user goes to tap a found PC.
        doneTyping()
        statusText.minHeight = 0
        val ip = wifiIpv4()
        if (ip == null) {
            statusText.text = getString(R.string.setup_no_wifi)
            return
        }
        val prefix = ip.substringBeforeLast('.')
        val gen = generation.incrementAndGet()
        scanPool?.shutdownNow()
        val pool = Executors.newFixedThreadPool(32)
        scanPool = pool
        foundList.removeAllViews()
        busy(true)
        statusText.text = getString(R.string.setup_scanning, "$prefix.x")
        val left = AtomicInteger(254)
        val found = AtomicInteger(0)
        for (i in 1..254) {
            val address = "$prefix.$i:${Prefs.DEFAULT_PORT}"
            pool.execute {
                val r = Net.hello(address, 400, 800)
                if (r is Net.Hello.Max) {
                    found.incrementAndGet()
                    runOnUiThread { if (gen == generation.get() && !isDestroyed) addFound(r.name, address) }
                }
                if (left.decrementAndGet() == 0) {
                    runOnUiThread {
                        if (gen == generation.get() && !isDestroyed) {
                            busy(false)
                            val n = found.get()
                            // a shorter status line must not pull the list up either
                            statusText.minHeight = statusText.height
                            statusText.text = if (n == 0) getString(R.string.setup_found_none)
                                              else getString(R.string.setup_found_some, n)
                        }
                    }
                }
            }
        }
        pool.shutdown()
    }

    private fun addFound(name: String, address: String) {
        val item = LayoutInflater.from(this).inflate(R.layout.item_pc, foundList, false) as TextView
        item.text = getString(R.string.setup_found_item, name, address)
        item.isClickable = true
        item.isFocusable = true
        item.isFocusableInTouchMode = false   // else the first tap would only focus it
        item.setOnClickListener {
            addressField.setText(address)
            connect(address)
        }
        foundList.addView(item)
    }

    /** The phone's IPv4 address on Wi-Fi (or Ethernet), even while a VPN like Tailscale is on. */
    @Suppress("DEPRECATION")
    private fun wifiIpv4(): String? {
        val cm = getSystemService(ConnectivityManager::class.java) ?: return null
        val networks = (listOfNotNull(cm.activeNetwork) + cm.allNetworks.toList()).distinct()
        for (n in networks) {
            val caps = cm.getNetworkCapabilities(n) ?: continue
            if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) &&
                !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
            ) continue
            val props = cm.getLinkProperties(n) ?: continue
            for (la in props.linkAddresses) {
                val a = la.address
                if (a is Inet4Address && !a.isLoopbackAddress && !a.isLinkLocalAddress) {
                    return a.hostAddress
                }
            }
        }
        return null
    }

    override fun onDestroy() {
        generation.incrementAndGet()
        scanPool?.shutdownNow()
        io.shutdownNow()
        super.onDestroy()
    }

    companion object {
        const val EXTRA_CHANGE = "change"
        const val EXTRA_OFFLINE = "offline"
    }
}
