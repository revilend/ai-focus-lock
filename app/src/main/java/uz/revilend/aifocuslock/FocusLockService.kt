package uz.revilend.aifocuslock

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.view.accessibility.AccessibilityEvent

class FocusLockService : AccessibilityService() {

    private val defaultBlocked = setOf(
        "com.google.android.youtube",
        "com.instagram.android",
        "com.zhiliaoapp.musically",
        "org.telegram.messenger",
        "com.roblox.client"
    )

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString() ?: return

        if (pkg == packageName || pkg.contains("systemui") || pkg.contains("settings") || pkg.contains("launcher")) {
            return
        }

        val prefs = getSharedPreferences("focus_lock_prefs", MODE_PRIVATE)
        val lockEnabled = prefs.getBoolean("lock_enabled", true)
        if (!lockEnabled) return

        val unlockedUntil = prefs.getLong("unlocked_until_ms", 0L)
        if (System.currentTimeMillis() < unlockedUntil) return

        val customBlocked = prefs.getStringSet("blocked_packages", defaultBlocked) ?: defaultBlocked
        if (customBlocked.contains(pkg)) {
            val intent = Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                putExtra("locked_app", pkg)
            }
            startActivity(intent)
        }
    }

    override fun onInterrupt() {}
}
