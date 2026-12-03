import os

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")

write("app/src/main/AndroidManifest.xml", """
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />
    <application android:allowBackup="true" android:label="FocusLock AI" android:supportsRtl="true" android:theme="@style/Theme.Material3.Dark.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true" android:windowSoftInputMode="adjustResize">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="uz.revilend.aifocuslock" android:host="auth-callback" />
            </intent-filter>
        </activity>
        <service android:name=".FocusLockService" android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE" android:exported="true">
            <intent-filter>
                <action android:name="android.accessibilityservice.AccessibilityService" />
            </intent-filter>
            <meta-data android:name="android.accessibilityservice" android:resource="@xml/accessibility_service_config" />
        </service>
    </application>
</manifest>
""")

write("app/src/main/res/xml/accessibility_service_config.xml", """
<?xml version="1.0" encoding="utf-8"?>
<accessibility-service xmlns:android="http://schemas.android.com/apk/res/android"
    android:accessibilityEventTypes="typeWindowStateChanged"
    android:accessibilityFeedbackType="feedbackGeneric"
    android:accessibilityFlags="flagDefault"
    android:canRetrieveWindowContent="false"
    android:notificationTimeout="100"
    android:description="@string/service_desc" />
""")

write("app/src/main/res/values/strings.xml", """
<resources>
    <string name="app_name">FocusLock AI</string>
    <string name="service_desc">Dars va vazifa bajarilmaguncha chalgʻituvchi ilovalarni bloklaydi.</string>
</resources>
""")

write("app/src/main/java/uz/revilend/aifocuslock/FocusLockService.kt", """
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
""")
