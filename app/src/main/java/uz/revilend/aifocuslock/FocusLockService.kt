package uz.revilend.aifocuslock

import android.app.AppOpsManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Process
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.app.NotificationCompat

class FocusLockService : Service() {

    private val handler = Handler(Looper.getMainLooper())
    private var windowManager: WindowManager? = null
    private var overlayView: View? = null
    private var lastKnownPkg: String? = null
    private var lastBlockedPkg: String? = null
    private var lastReminderTime: Long = 0L

    companion object {
        const val CHANNEL_SERVICE = "focuslock_monitor_channel"
        const val CHANNEL_REMINDER = "focuslock_reminder_channel"
        const val NOTIF_SERVICE_ID = 1001
        const val NOTIF_REMINDER_ID = 1002
        const val ACTION_UNLOCK_GRANTED = "uz.revilend.aifocuslock.ACTION_UNLOCK_GRANTED"

        private val ALLOWED_PACKAGES = setOf(
            "uz.revilend.aifocuslock",
            "com.android.systemui",
            "com.android.settings",
            "com.miui.home",
            "com.mi.android.globallauncher",
            "com.android.permissioncontroller",
            "com.google.android.permissioncontroller",
            "com.android.phone",
            "com.android.incallui",
            "com.android.dialer",
            "com.google.android.dialer",
            "com.android.contacts",
            "com.google.android.contacts",
            "com.android.mms",
            "com.google.android.apps.messaging",
            "com.android.camera",
            "com.android.camera2",
            "com.google.android.GoogleCamera",
            "com.android.calculator2",
            "com.android.calculator",
            "com.android.deskclock",
            "com.google.android.deskclock",
            "com.google.android.apps.maps"
        )
    }

    private val monitorRunnable = object : Runnable {
        override fun run() {
            checkForegroundApp()
            handler.postDelayed(this, 800L)
        }
    }

    override fun onCreate() {
        super.onCreate()
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        createChannels()
        startForeground(NOTIF_SERVICE_ID, buildServiceNotification())
        handler.post(monitorRunnable)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_UNLOCK_GRANTED) {
            removeOverlay()
            lastBlockedPkg = null
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun checkForegroundApp() {
        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val unlockUntil = prefs.getLong("unlock_until", 0L)
        val now = System.currentTimeMillis()

        if (now < unlockUntil) {
            removeOverlay()
            return
        }

        if (!hasUsageStatsPermission()) {
            return
        }

        val detectedPkg = getCurrentForegroundPackage(now)
        if (detectedPkg != null) {
            lastKnownPkg = detectedPkg
        }

        val currentPkg = lastKnownPkg ?: return
        if (isAllowedPackage(currentPkg)) {
            removeOverlay()
            return
        }

        if (lastBlockedPkg != currentPkg || overlayView == null) {
            lastBlockedPkg = currentPkg
            showWarningOverlay(currentPkg)
            sendStudyReminderNotification(now)
        }
    }

    private fun isAllowedPackage(pkg: String): Boolean {
        if (pkg in ALLOWED_PACKAGES) return true
        val lower = pkg.lowercase()
        return lower.contains("dialer") ||
            lower.contains("incall") ||
            lower.contains("contacts") ||
            lower.contains("messaging") ||
            lower.contains("mms") ||
            lower.contains("camera") ||
            lower.contains("calculator") ||
            lower.contains("deskclock") ||
            lower.contains("settings") ||
            lower.contains("launcher") ||
            lower.contains("inputmethod") ||
            lower.contains("keyboard")
    }

    private fun getCurrentForegroundPackage(now: Long): String? {
        val usm = getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager ?: return null
        val events = usm.queryEvents(now - 60_000L, now)
        val event = UsageEvents.Event()
        var lastPkg: String? = null
        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            if (event.eventType == UsageEvents.Event.MOVE_TO_FOREGROUND ||
                event.eventType == UsageEvents.Event.ACTIVITY_RESUMED
            ) {
                lastPkg = event.packageName
            }
        }
        return lastPkg
    }

    private fun hasUsageStatsPermission(): Boolean {
        val appOps = getSystemService(Context.APP_OPS_SERVICE) as? AppOpsManager ?: return false
        val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            appOps.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), packageName)
        } else {
            @Suppress("DEPRECATION")
            appOps.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), packageName)
        }
        return mode == AppOpsManager.MODE_ALLOWED
    }

    private fun showWarningOverlay(blockedPkg: String) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
            return
        }
        if (overlayView != null) return

        val appLabel = try {
            val info = packageManager.getApplicationInfo(blockedPkg, 0)
            packageManager.getApplicationLabel(info).toString()
        } catch (_: Exception) {
            blockedPkg
        }

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(48, 64, 48, 64)
            setBackgroundColor(Color.parseColor("#F20B0E14"))
        }

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(44, 52, 44, 48)
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#131823"))
                cornerRadius = 36f
                setStroke(2, Color.parseColor("#243047"))
            }
        }

        val lockIcon = TextView(this).apply {
            text = "🔒"
            textSize = 44f
            gravity = Gravity.CENTER
        }

        val title = TextView(this).apply {
            text = "Avval darsni bajaring!"
            textSize = 22f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            setPadding(0, 16, 0, 0)
        }

        val desc = TextView(this).apply {
            text = "\"$appLabel\" hozir vaqtincha bloklangan. Vazifani 85%+ bajarsangiz, barcha ilovalar 45 daqiqaga ochiladi."
            textSize = 15f
            setTextColor(Color.parseColor("#94A3B8"))
            gravity = Gravity.CENTER
            setPadding(0, 18, 0, 36)
        }

        val btnOpenLesson = Button(this).apply {
            text = "DARSGA O'TISH"
            textSize = 15f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#2563EB"))
                cornerRadius = 24f
            }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                120
            )
            setOnClickListener {
                removeOverlay()
                val intent = Intent(this@FocusLockService, MainActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                }
                startActivity(intent)
            }
        }

        val btnHome = Button(this).apply {
            text = "Bosh ekranga qaytish"
            textSize = 14f
            setTextColor(Color.parseColor("#94A3B8"))
            setBackgroundColor(Color.TRANSPARENT)
            setPadding(24, 24, 24, 8)
            setOnClickListener {
                removeOverlay()
                val homeIntent = Intent(Intent.ACTION_MAIN).apply {
                    addCategory(Intent.CATEGORY_HOME)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                startActivity(homeIntent)
            }
        }

        card.addView(lockIcon)
        card.addView(title)
        card.addView(desc)
        card.addView(btnOpenLesson)
        card.addView(btnHome)
        layout.addView(card)

        val typeFlag = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            typeFlag,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        )

        try {
            windowManager?.addView(layout, params)
            overlayView = layout
        } catch (_: Exception) {
        }
    }

    private fun removeOverlay() {
        overlayView?.let { view ->
            try {
                windowManager?.removeView(view)
            } catch (_: Exception) {
            }
        }
        overlayView = null
        lastBlockedPkg = null
    }

    private fun sendStudyReminderNotification(now: Long) {
        if (now - lastReminderTime < 120_000L) return
        lastReminderTime = now

        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        }
        val pending = PendingIntent.getActivity(
            this,
            201,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notif = NotificationCompat.Builder(this, CHANNEL_REMINDER)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle("Dars vaqti keldi!")
            .setContentText("Ilovalarni ochish uchun FocusLock AI ga kirib vazifani bajaring.")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()

        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.notify(NOTIF_REMINDER_ID, notif)
    }

    private fun buildServiceNotification(): Notification {
        val intent = Intent(this, MainActivity::class.java)
        val pending = PendingIntent.getActivity(
            this,
            200,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_SERVICE)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle("FocusLock AI faol")
            .setContentText("Diqqat nazorati va dars eslatmalari ishlamoqda")
            .setOngoing(true)
            .setContentIntent(pending)
            .build()
    }

    private fun createChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val serviceCh = NotificationChannel(
                CHANNEL_SERVICE,
                "Diqqat nazorati",
                NotificationManager.IMPORTANCE_LOW
            )
            val reminderCh = NotificationChannel(
                CHANNEL_REMINDER,
                "Dars eslatmalari",
                NotificationManager.IMPORTANCE_HIGH
            )
            nm.createNotificationChannel(serviceCh)
            nm.createNotificationChannel(reminderCh)
        }
    }

    override fun onDestroy() {
        handler.removeCallbacks(monitorRunnable)
        removeOverlay()
        super.onDestroy()
    }
}
