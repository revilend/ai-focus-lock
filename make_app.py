import os

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")

write("app/src/main/res/drawable/ic_launcher.xml", """
<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp"
    android:height="108dp"
    android:viewportWidth="108"
    android:viewportHeight="108">
    <path android:fillColor="#0D1117" android:pathData="M0,0h108v108h-108z"/>
    <path android:fillColor="#1F6FEB" android:pathData="M54,18A36,36 0 1,1 53.9,18z"/>
    <path android:fillColor="#FFFFFF" android:pathData="M42,48v-6c0,-6.6 5.4,-12 12,-12s12,5.4 12,12v6h3c2.2,0 4,1.8 4,4v22c0,2.2 -1.8,4 -4,4H39c-2.2,0 -4,-1.8 -4,-4V52c0,-2.2 1.8,-4 4,-4h3zM47,48h14v-6c0,-3.9 -3.1,-7 -7,-7s-7,3.1 -7,7v6zM54,59c-2.2,0 -4,1.8 -4,4c0,1.5 0.8,2.8 2,3.5V71h4v-4.5c1.2,-0.7 2,-2 2,-3.5c0,-2.2 -1.8,-4 -4,-4z"/>
</vector>
""")

write("app/src/main/AndroidManifest.xml", """
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
    <uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES" />
    <application
        android:allowBackup="true"
        android:icon="@drawable/ic_launcher"
        android:label="FocusLock AI"
        android:supportsRtl="true"
        android:theme="@style/Theme.Material3.Dark.NoActionBar">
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
