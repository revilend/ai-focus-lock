package uz.revilend.aifocuslock

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.view.accessibility.AccessibilityEvent

class FocusLockService : AccessibilityService() {
    private val blocked = setOf(
        "com.google.android.youtube",
        "com.instagram.android",
        "com.zhiliaoapp.musically",
        "org.telegram.messenger",
        "com.roblox.client"
    )
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString() ?: return
        if (pkg == packageName || pkg.contains("systemui") || pkg.contains("settings") || pkg.contains("launcher")) return
        val prefs = getSharedPreferences("focus_lock_prefs", MODE_PRIVATE)
        if (!prefs.getBoolean("lock_enabled", true)) return
        if (System.currentTimeMillis() < prefs.getLong("unlocked_until_ms", 0L)) return
        if (blocked.contains(pkg)) {
            startActivity(Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            })
        }
    }
    override fun onInterrupt() {}
}
