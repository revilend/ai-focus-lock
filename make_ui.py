from pathlib import Path

KT_CODE = r'''package uz.revilend.aifocuslock

import android.Manifest
import android.app.AppOpsManager
import android.app.Dialog
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.provider.OpenableColumns
import android.provider.Settings
import android.text.InputType
import android.util.Base64
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.Window
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.drawerlayout.widget.DrawerLayout
import io.noties.markwon.Markwon
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.nio.charset.Charset
import java.util.concurrent.TimeUnit

class ChatDbHelper(context: Context) : SQLiteOpenHelper(context, "focuslock_chats.db", null, 1) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            "CREATE TABLE chats (" +
                "id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                "title TEXT NOT NULL, " +
                "subject TEXT NOT NULL, " +
                "created_at INTEGER NOT NULL)"
        )
        db.execSQL(
            "CREATE TABLE messages (" +
                "id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                "chat_id INTEGER NOT NULL, " +
                "role TEXT NOT NULL, " +
                "content TEXT NOT NULL, " +
                "created_at INTEGER NOT NULL)"
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        db.execSQL("DROP TABLE IF EXISTS messages")
        db.execSQL("DROP TABLE IF EXISTS chats")
        onCreate(db)
    }
}

data class ChatSession(val id: Long, val title: String, val subject: String)

class MainActivity : AppCompatActivity() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val http = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .build()

    private lateinit var markwon: Markwon
    private lateinit var dbHelper: ChatDbHelper
    private lateinit var drawerLayout: DrawerLayout
    private lateinit var sessionsContainer: LinearLayout
    private lateinit var chatScrollView: ScrollView
    private lateinit var chatContainer: LinearLayout
    private lateinit var statusPill: TextView
    private lateinit var subjectTitle: TextView
    private lateinit var inputPrompt: EditText
    private lateinit var btnSend: TextView
    private lateinit var attachmentBar: LinearLayout
    private lateinit var attachmentLabel: TextView

    private var currentChatId: Long = -1L
    private var currentSubject: String = "Turk tili"
    private var sessions: List<ChatSession> = emptyList()
    private var currentScreen: String = "none"
    private var typingBubble: View? = null

    private var pendingImageBase64: String? = null
    private var pendingFileName: String? = null
    private var pendingFileText: String? = null

    private val uiHandler = Handler(Looper.getMainLooper())

    private val pickImageLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) handlePickedImage(uri)
    }

    private val takePhotoLauncher = registerForActivityResult(ActivityResultContracts.TakePicturePreview()) { bitmap ->
        if (bitmap != null) handleCapturedBitmap(bitmap)
    }

    private val pickFileLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) handlePickedFile(uri)
    }

    private val timerRunnable = object : Runnable {
        override fun run() {
            if (currentScreen == "workspace") {
                refreshStatusBadge()
            }
            uiHandler.postDelayed(this, 1000L)
        }
    }

    private fun dp(value: Int): Int {
        return TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            resources.displayMetrics
        ).toInt()
    }

    private fun dpf(value: Float): Float {
        return TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value,
            resources.displayMetrics
        )
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.parseColor("#090C12")
        window.navigationBarColor = Color.parseColor("#090C12")

        markwon = Markwon.create(this)
        dbHelper = ChatDbHelper(this)

        handleAuthDeepLink(intent)
        requestNotificationPermissionIfNeeded()

        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        currentSubject = prefs.getString("subject", "Turk tili") ?: "Turk tili"

        routeUser()
    }

    override fun onResume() {
        super.onResume()
        val token = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .getString("access_token", null)
        if (!token.isNullOrBlank()) {
            if (hasAllRequiredPermissions()) {
                startMonitoringServiceIfPermitted()
                if (currentScreen != "workspace") {
                    showMainWorkspace()
                }
            } else {
                showPermissionsGateScreen()
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleAuthDeepLink(intent)
    }

    private fun routeUser() {
        val token = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .getString("access_token", null)
        when {
            token.isNullOrBlank() -> showAuthScreen()
            !hasAllRequiredPermissions() -> showPermissionsGateScreen()
            else -> showMainWorkspace()
        }
    }

    private fun handleAuthDeepLink(intent: Intent?) {
        val uri = intent?.data ?: return
        if (uri.scheme == "uz.revilend.aifocuslock" && uri.host == "login-callback") {
            val fragment = uri.fragment ?: ""
            val query = uri.query ?: ""
            val combined = if (fragment.isNotEmpty()) fragment else query
            val params = combined.split("&").mapNotNull {
                val idx = it.indexOf("=")
                if (idx > 0) it.substring(0, idx) to Uri.decode(it.substring(idx + 1)) else null
            }.toMap()

            val accessToken = params["access_token"]
            val email = params["email"] ?: "Google foydalanuvchi"
            if (!accessToken.isNullOrBlank()) {
                getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE).edit()
                    .putString("access_token", accessToken)
                    .putString("user_email", email)
                    .apply()
                routeUser()
            }
        }
    }

    private fun showAuthScreen() {
        currentScreen = "auth"
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(24), dp(32), dp(24), dp(32))
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(24), dp(28), dp(24), dp(28))
            background = roundRect("#101622", "#1E293B", 24f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

        val badge = TextView(this).apply {
            text = "FOCUSLOCK AI"
            textSize = 11f
            letterSpacing = 0.18f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#38BDF8"))
            setPadding(dp(14), dp(6), dp(14), dp(6))
            background = roundRect("#0C1E35", "#1D4ED8", 50f)
        }

        val title = TextView(this).apply {
            text = "Diqqatni jamlang"
            textSize = 26f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F8FAFC"))
            gravity = Gravity.CENTER
            setPadding(0, dp(16), 0, dp(6))
        }

        val subtitle = TextView(this).apply {
            text = "Lug'at rasmi yoki fayl yuklang, reja tuzing, HTML test yeching va ilovalarni oching."
            textSize = 14f
            setTextColor(Color.parseColor("#94A3B8"))
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, dp(24))
        }

        val emailInput = EditText(this).apply {
            hint = "Email manzil"
            inputType = InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            textSize = 15f
            setPadding(dp(16), dp(14), dp(16), dp(14))
            background = roundRect("#0B0F19", "#243044", 14f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

        val passInput = EditText(this).apply {
            hint = "Parol (kamida 6 belgi)"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            textSize = 15f
            setPadding(dp(16), dp(14), dp(16), dp(14))
            background = roundRect("#0B0F19", "#243044", 14f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(12)
            layoutParams = lp
        }

        val btnLogin = makeSmoothButton("Kirish", "#2563EB", "#3B82F6", Color.WHITE, 14f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(50))
            lp.topMargin = dp(20)
            layoutParams = lp
        }

        val btnRegister = makeSmoothButton("Ro'yxatdan o'tish", "#161F30", "#2A3852", Color.parseColor("#93C5FD"), 14f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48))
            lp.topMargin = dp(10)
            layoutParams = lp
        }

        val btnGoogle = makeSmoothButton("Google orqali kirish", "#F8FAFC", "#FFFFFF", Color.parseColor("#090C12"), 14f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(50))
            lp.topMargin = dp(14)
            layoutParams = lp
        }

        btnLogin.setOnClickListener {
            val email = emailInput.text.toString().trim()
            val pass = passInput.text.toString().trim()
            if (email.isEmpty() || pass.isEmpty()) {
                Toast.makeText(this, "Email va parolni kiriting", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            authenticateWithSupabase(email, pass, isSignUp = false)
        }

        btnRegister.setOnClickListener {
            val email = emailInput.text.toString().trim()
            val pass = passInput.text.toString().trim()
            if (email.isEmpty() || pass.length < 6) {
                Toast.makeText(this, "Email va kamida 6 belgili parol kiriting", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            authenticateWithSupabase(email, pass, isSignUp = true)
        }

        btnGoogle.setOnClickListener {
            val oauthUrl = "${BuildConfig.SUPABASE_URL}/auth/v1/authorize?provider=google&redirect_to=${Uri.encode("uz.revilend.aifocuslock://login-callback")}"
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(oauthUrl)))
        }

        card.addView(badge)
        card.addView(title)
        card.addView(subtitle)
        card.addView(emailInput)
        card.addView(passInput)
        card.addView(btnLogin)
        card.addView(btnRegister)
        card.addView(btnGoogle)
        root.addView(card)
        scroll.addView(root)
        setContentView(scroll)
    }

    private fun showPermissionsGateScreen() {
        currentScreen = "permissions"
        val hasUsage = hasUsageStatsPermission()
        val hasOverlay = hasOverlayPermission()
        val isXiaomi = isXiaomiDevice()
        val hasMiuiPopup = hasMiuiBackgroundPopupPermission()
        val allGranted = hasAllRequiredPermissions()

        val scroll = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(20), dp(28), dp(20), dp(28))
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val title = TextView(this).apply {
            text = "Ruxsatlarni sozlash"
            textSize = 24f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F8FAFC"))
            gravity = Gravity.CENTER
        }

        val subtitle = TextView(this).apply {
            text = "Ilova chalg'ituvchi dasturlarni nazorat qilishi uchun quyidagi ruxsatlarni yoqing."
            textSize = 14f
            setTextColor(Color.parseColor("#94A3B8"))
            gravity = Gravity.CENTER
            setPadding(dp(8), dp(8), dp(8), dp(24))
        }

        val usageCard = buildPermissionCard(
            step = "01",
            title = "Foydalanish statistikasi",
            desc = "Ochiq turgan ilovani aniqlash uchun zarur.",
            granted = hasUsage
        ) {
            startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))
        }

        val overlayCard = buildPermissionCard(
            step = "02",
            title = "Ilovalar ustida ko'rsatish",
            desc = "Bloklangan ilova ustidan dars oynasini chiqaradi.",
            granted = hasOverlay
        ) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                startActivity(
                    Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            }
        }

        val miuiCard = if (isXiaomi) {
            buildPermissionCard(
                step = "03",
                title = "Fonda qalqib chiquvchi oyna",
                desc = "Boshqa ruxsatlar ichidan fonda oyna ochishni yoqing.",
                granted = hasMiuiPopup
            ) {
                openMiuiPermissionsEditor()
            }
        } else null

        val btnCheck = makeSmoothButton(
            label = if (allGranted) "Chatga o'tish ->" else "Holatni tekshirish",
            fillHex = if (allGranted) "#059669" else "#2563EB",
            strokeHex = if (allGranted) "#10B981" else "#3B82F6",
            textColor = Color.WHITE,
            radiusDp = 16f
        ).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52))
            lp.topMargin = dp(12)
            layoutParams = lp
            setOnClickListener {
                if (hasAllRequiredPermissions()) {
                    startMonitoringServiceIfPermitted()
                    showMainWorkspace()
                } else {
                    Toast.makeText(this@MainActivity, "Barcha ruxsatlarni yoqing", Toast.LENGTH_SHORT).show()
                    showPermissionsGateScreen()
                }
            }
        }

        root.addView(title)
        root.addView(subtitle)
        root.addView(usageCard)
        root.addView(overlayCard)
        miuiCard?.let { root.addView(it) }
        root.addView(btnCheck)
        scroll.addView(root)
        setContentView(scroll)
    }

    private fun buildPermissionCard(
        step: String,
        title: String,
        desc: String,
        granted: Boolean,
        onGrantClick: () -> Unit
    ): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(16), dp(18), dp(16))
            background = roundRect(
                "#101622",
                if (granted) "#059669" else "#1E293B",
                18f
            )
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.bottomMargin = dp(12)
            layoutParams = lp
        }

        val topRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }

        val stepPill = TextView(this).apply {
            text = step
            textSize = 12f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(if (granted) Color.parseColor("#34D399") else Color.parseColor("#60A5FA"))
            gravity = Gravity.CENTER
            val lp = LinearLayout.LayoutParams(dp(34), dp(34))
            lp.rightMargin = dp(12)
            layoutParams = lp
            background = roundRect(
                if (granted) "#064E3B" else "#172554",
                if (granted) "#10B981" else "#2563EB",
                10f
            )
        }

        val textCol = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

        val tvTitle = TextView(this).apply {
            text = title
            textSize = 15f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F8FAFC"))
        }

        val tvDesc = TextView(this).apply {
            text = desc
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(2), 0, 0)
        }

        textCol.addView(tvTitle)
        textCol.addView(tvDesc)

        val actionChip = TextView(this).apply {
            text = if (granted) "Tayyor" else "Yoqish"
            textSize = 12f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(if (granted) Color.parseColor("#34D399") else Color.WHITE)
            setPadding(dp(14), dp(8), dp(14), dp(8))
            background = roundRect(
                if (granted) "#064E3B" else "#2563EB",
                if (granted) "#10B981" else "#3B82F6",
                50f
            )
            setOnClickListener { onGrantClick() }
        }

        topRow.addView(stepPill)
        topRow.addView(textCol)
        topRow.addView(actionChip)
        card.addView(topRow)
        card.setOnClickListener { onGrantClick() }
        return card
    }

    private fun authenticateWithSupabase(email: String, password: String, isSignUp: Boolean) {
        scope.launch {
            try {
                val endpoint = if (isSignUp) "/auth/v1/signup" else "/auth/v1/token?grant_type=password"
                val jsonBody = JSONObject().apply {
                    put("email", email)
                    put("password", password)
                }.toString().toRequestBody("application/json".toMediaType())

                val req = Request.Builder()
                    .url("${BuildConfig.SUPABASE_URL}$endpoint")
                    .addHeader("apikey", BuildConfig.SUPABASE_ANON_KEY)
                    .addHeader("Content-Type", "application/json")
                    .post(jsonBody)
                    .build()

                val responseText = withContext(Dispatchers.IO) {
                    http.newCall(req).execute().use { resp ->
                        val body = resp.body?.string().orEmpty()
                        if (!resp.isSuccessful) {
                            throw Exception(JSONObject(body).optString("msg", body.ifEmpty { "Xatolik" }))
                        }
                        body
                    }
                }

                val json = JSONObject(responseText)
                val token = json.optString("access_token", "")
                if (token.isNotBlank()) {
                    getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE).edit()
                        .putString("access_token", token)
                        .putString("user_email", email)
                        .apply()
                    routeUser()
                } else if (isSignUp) {
                    Toast.makeText(this@MainActivity, "Akkount yaratildi! Endi Kirish tugmasini bosing.", Toast.LENGTH_LONG).show()
                } else {
                    Toast.makeText(this@MainActivity, "Token olinmadi", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                Toast.makeText(this@MainActivity, e.message ?: "Kirishda xatolik", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun showMainWorkspace() {
        currentScreen = "workspace"
        drawerLayout = DrawerLayout(this).apply {
            setBackgroundColor(Color.parseColor("#090C12"))
            setScrimColor(Color.parseColor("#99000000"))
        }

        val mainColumn = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(14))
            setBackgroundColor(Color.parseColor("#0E131F"))
        }

        val menuBtn = TextView(this).apply {
            text = "☰"
            textSize = 18f
            setTextColor(Color.parseColor("#E2E8F0"))
            gravity = Gravity.CENTER
            background = roundRect("#161E2E", "#243044", 12f)
            layoutParams = LinearLayout.LayoutParams(dp(42), dp(42))
            setOnClickListener { drawerLayout.openDrawer(Gravity.LEFT) }
        }

        val titleBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val lp = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            lp.leftMargin = dp(12)
            lp.rightMargin = dp(8)
            layoutParams = lp
        }

        subjectTitle = TextView(this).apply {
            text = currentSubject
            textSize = 16f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F8FAFC"))
        }

        statusPill = TextView(this).apply {
            textSize = 11f
            setTypeface(typeface, Typeface.BOLD)
            setPadding(0, dp(2), 0, 0)
        }

        titleBox.addView(subjectTitle)
        titleBox.addView(statusPill)

        val btnSettings = TextView(this).apply {
            text = "⚙"
            textSize = 18f
            setTextColor(Color.parseColor("#E2E8F0"))
            gravity = Gravity.CENTER
            background = roundRect("#161E2E", "#243044", 12f)
            layoutParams = LinearLayout.LayoutParams(dp(42), dp(42))
            setOnClickListener { showSmoothSettingsDialog() }
        }

        topBar.addView(menuBtn)
        topBar.addView(titleBox)
        topBar.addView(btnSettings)

        val divider = View(this).apply {
            setBackgroundColor(Color.parseColor("#182032"))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 2)
        }

        chatScrollView = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            clipToPadding = false
        }

        chatContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        chatScrollView.addView(chatContainer)

        val bottomDock = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(8), dp(12), dp(14))
            setBackgroundColor(Color.parseColor("#0E131F"))
        }

        attachmentBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            visibility = View.GONE
            setPadding(dp(12), dp(8), dp(10), dp(8))
            background = roundRect("#162238", "#2563EB", 14f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.bottomMargin = dp(8)
            layoutParams = lp
        }

        attachmentLabel = TextView(this).apply {
            textSize = 12f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#93C5FD"))
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

        val btnClearAttachment = TextView(this).apply {
            text = "X"
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F87171"))
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(dp(28), dp(28))
            setOnClickListener { clearPendingAttachment() }
        }

        attachmentBar.addView(attachmentLabel)
        attachmentBar.addView(btnClearAttachment)

        val pillBox = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(6), dp(4), dp(6), dp(4))
            background = roundRect("#151C2B", "#26334D", 26f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

        val btnPlus = TextView(this).apply {
            text = "+"
            textSize = 22f
            setTextColor(Color.parseColor("#E2E8F0"))
            gravity = Gravity.CENTER
            background = roundRect("#1E293B", "#334155", 20f)
            val lp = LinearLayout.LayoutParams(dp(40), dp(40))
            lp.rightMargin = dp(10)
            layoutParams = lp
            setOnClickListener { showGeminiPlusMenu() }
        }

        inputPrompt = EditText(this).apply {
            hint = "Rasm/fayl yuklang, maqsad yozing yoki savol bering..."
            setTextColor(Color.parseColor("#F8FAFC"))
            setHintTextColor(Color.parseColor("#64748B"))
            textSize = 14f
            maxLines = 4
            setBackgroundColor(Color.TRANSPARENT)
            setPadding(0, dp(10), dp(8), dp(10))
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

        btnSend = TextView(this).apply {
            text = "↑"
            textSize = 18f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            background = roundRect("#2563EB", "#3B82F6", 20f)
            layoutParams = LinearLayout.LayoutParams(dp(40), dp(40))
            setOnClickListener {
                val text = inputPrompt.text.toString().trim()
                if (text.isNotEmpty() || pendingImageBase64 != null || !pendingFileText.isNullOrBlank()) {
                    val promptToSend = text.ifEmpty {
                        if (pendingImageBase64 != null) "Ushbu rasmdagi lug'at va ma'lumotlarni o'qib tushuntir."
                        else "Ushbu fayldagi ma'lumotlarni tahlil qil va o'rgat."
                    }
                    inputPrompt.setText("")
                    sendUserMessage(promptToSend)
                }
            }
        }

        pillBox.addView(btnPlus)
        pillBox.addView(inputPrompt)
        pillBox.addView(btnSend)

        bottomDock.addView(attachmentBar)
        bottomDock.addView(pillBox)

        mainColumn.addView(topBar)
        mainColumn.addView(divider)
        mainColumn.addView(chatScrollView)
        mainColumn.addView(bottomDock)

        val drawerPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(28), dp(18), dp(20))
            setBackgroundColor(Color.parseColor("#0E131F"))
            val lp = DrawerLayout.LayoutParams(
                (resources.displayMetrics.widthPixels * 0.78).toInt(),
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            lp.gravity = Gravity.LEFT
            layoutParams = lp
        }

        val drawerHeader = TextView(this).apply {
            text = "FocusLock AI"
            textSize = 20f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#F8FAFC"))
        }

        val userEmail = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .getString("user_email", "Foydalanuvchi") ?: "Foydalanuvchi"

        val drawerSub = TextView(this).apply {
            text = userEmail
            textSize = 12f
            setTextColor(Color.parseColor("#64748B"))
            setPadding(0, dp(2), 0, dp(18))
        }

        val btnNewChat = makeSmoothButton("+ Yangi dars chati", "#2563EB", "#3B82F6", Color.WHITE, 14f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(46))
            lp.bottomMargin = dp(18)
            layoutParams = lp
            setOnClickListener {
                drawerLayout.closeDrawers()
                showSmoothNewChatDialog()
            }
        }

        val chatsLabel = TextView(this).apply {
            text = "TARIX"
            textSize = 11f
            letterSpacing = 0.12f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#64748B"))
            setPadding(dp(4), 0, 0, dp(10))
        }

        val drawerScroll = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
        }

        sessionsContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        drawerScroll.addView(sessionsContainer)

        drawerPanel.addView(drawerHeader)
        drawerPanel.addView(drawerSub)
        drawerPanel.addView(btnNewChat)
        drawerPanel.addView(chatsLabel)
        drawerPanel.addView(drawerScroll)

        drawerLayout.addView(mainColumn)
        drawerLayout.addView(drawerPanel)
        setContentView(drawerLayout)

        ensureInitialChatExists()
        refreshDrawerSessions()
        loadMessagesForChat(currentChatId)
        startMonitoringServiceIfPermitted()
        refreshStatusBadge()
        uiHandler.removeCallbacks(timerRunnable)
        uiHandler.post(timerRunnable)
    }

    private fun showGeminiPlusMenu() {
        val dialog = Dialog(this).apply {
            requestWindowFeature(Window.FEATURE_NO_TITLE)
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            window?.setGravity(Gravity.BOTTOM)
            window?.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

        val sheet = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(14), dp(20), dp(28))
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#131823"))
                setStroke(2, Color.parseColor("#243044"))
                val r = dpf(26f)
                cornerRadii = floatArrayOf(r, r, r, r, 0f, 0f, 0f, 0f)
            }
        }

        val handle = View(this).apply {
            background = roundRect("#334155", "#334155", 50f)
            val lp = LinearLayout.LayoutParams(dp(42), dp(4))
            lp.gravity = Gravity.CENTER_HORIZONTAL
            lp.bottomMargin = dp(18)
            layoutParams = lp
        }

        val mediaRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.bottomMargin = dp(18)
            layoutParams = lp
        }

        fun mediaTile(badgeText: String, label: String, onClick: () -> Unit): LinearLayout {
            return LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                setPadding(dp(8), dp(16), dp(8), dp(16))
                background = roundRect("#1B2333", "#2A364F", 18f)
                val lp = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                lp.leftMargin = dp(5)
                lp.rightMargin = dp(5)
                layoutParams = lp

                val tvBadge = TextView(this@MainActivity).apply {
                    text = badgeText
                    textSize = 13f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Color.parseColor("#38BDF8"))
                    gravity = Gravity.CENTER
                }
                val tvLbl = TextView(this@MainActivity).apply {
                    text = label
                    textSize = 13f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Color.parseColor("#F8FAFC"))
                    gravity = Gravity.CENTER
                    setPadding(0, dp(6), 0, 0)
                }
                addView(tvBadge)
                addView(tvLbl)
                setOnClickListener {
                    dialog.dismiss()
                    onClick()
                }
            }
        }

        mediaRow.addView(mediaTile("IMG", "Suratlar") {
            pickImageLauncher.launch("image/*")
        })
        mediaRow.addView(mediaTile("CAM", "Kamera") {
            takePhotoLauncher.launch(null)
        })
        mediaRow.addView(mediaTile("FILE", "Fayllar") {
            pickFileLauncher.launch(arrayOf("*/*"))
        })

        fun actionRow(tag: String, title: String, desc: String, onClick: () -> Unit): LinearLayout {
            return LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(12), dp(12), dp(12), dp(12))
                background = roundRect("#101520", "#1E293B", 16f)
                val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                lp.bottomMargin = dp(10)
                layoutParams = lp

                val tvTag = TextView(this@MainActivity).apply {
                    text = tag
                    textSize = 11f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Color.parseColor("#60A5FA"))
                    gravity = Gravity.CENTER
                    background = roundRect("#172554", "#2563EB", 10f)
                    val ilp = LinearLayout.LayoutParams(dp(42), dp(36))
                    ilp.rightMargin = dp(12)
                    layoutParams = ilp
                }
                val col = LinearLayout(this@MainActivity).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
                val tvTitle = TextView(this@MainActivity).apply {
                    text = title
                    textSize = 15f
                    setTypeface(typeface, Typeface.BOLD)
                    setTextColor(Color.parseColor("#F8FAFC"))
                }
                val tvDesc = TextView(this@MainActivity).apply {
                    text = desc
                    textSize = 12f
                    setTextColor(Color.parseColor("#94A3B8"))
                }
                col.addView(tvTitle)
                col.addView(tvDesc)
                addView(tvTag)
                addView(col)
                setOnClickListener {
                    dialog.dismiss()
                    onClick()
                }
            }
        }

        val htmlQuizAction = actionRow(
            tag = "HTML",
            title = "Interaktiv HTML test tuzish",
            desc = "Lug'at yoki mavzu asosida o'yinli test yaratadi (85%+ = qulf ochiladi)"
        ) {
            sendUserMessage("Hozirgi mavzu yoki yuklangan lug'at asosida 8 ta savoldan iborat interaktiv HTML test tuzib ber.")
        }

        val planAction = actionRow(
            tag = "PLAN",
            title = "Kunlik maqsad va reja",
            desc = "Bugungi o'quv maqsadingiz bo'yicha bosqichma-bosqich reja tuzish"
        ) {
            inputPrompt.setText("Bugungi maqsadim: ")
            inputPrompt.setSelection(inputPrompt.text.length)
            inputPrompt.requestFocus()
        }

        sheet.addView(handle)
        sheet.addView(mediaRow)
        sheet.addView(htmlQuizAction)
        sheet.addView(planAction)
        dialog.setContentView(sheet)
        dialog.show()
    }

    private fun handlePickedImage(uri: Uri) {
        try {
            contentResolver.openInputStream(uri)?.use { stream ->
                val bmp = BitmapFactory.decodeStream(stream)
                if (bmp != null) handleCapturedBitmap(bmp)
            }
        } catch (_: Exception) {
            Toast.makeText(this, "Rasmni ochishda xatolik", Toast.LENGTH_SHORT).show()
        }
    }

    private fun handleCapturedBitmap(bitmap: Bitmap) {
        val maxDim = 1024
        val ratio = minOf(maxDim.toFloat() / bitmap.width, maxDim.toFloat() / bitmap.height, 1f)
        val scaled = if (ratio < 1f) {
            Bitmap.createScaledBitmap(
                bitmap,
                (bitmap.width * ratio).toInt().coerceAtLeast(1),
                (bitmap.height * ratio).toInt().coerceAtLeast(1),
                true
            )
        } else {
            bitmap
        }
        val out = ByteArrayOutputStream()
        scaled.compress(Bitmap.CompressFormat.JPEG, 78, out)
        val b64 = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)

        pendingImageBase64 = b64
        pendingFileName = "lugat_rasm.jpg"
        pendingFileText = null
        attachmentLabel.text = "Rasm biriktirildi (AI o'qishga tayyor)"
        attachmentBar.visibility = View.VISIBLE
    }

    private fun handlePickedFile(uri: Uri) {
        try {
            var name = "hujjat.txt"
            contentResolver.query(uri, null, null, null, null)?.use { c ->
                val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (idx >= 0 && c.moveToFirst()) {
                    name = c.getString(idx) ?: name
                }
            }
            val bytes = contentResolver.openInputStream(uri)?.use { it.readBytes() } ?: ByteArray(0)
            val rawText = String(bytes, Charset.forName("UTF-8"))
            val sb = StringBuilder()
            for (ch in rawText) {
                val code = ch.code
                if (code in 32..126 || code >= 160 || ch == '
' || ch == '	') {
                    sb.append(ch)
                } else {
                    sb.append(' ')
                }
            }
            val cleaned = sb.toString().split(Regex("\\s+")).filter { it.isNotBlank() }.joinToString(" ").take(12000)

            if (cleaned.length < 5) {
                Toast.makeText(this, "Fayldan matn o'qib bo'lmadi. Rasmga olib yuklab ko'ring.", Toast.LENGTH_LONG).show()
                return
            }

            pendingFileName = name
            pendingFileText = cleaned
            pendingImageBase64 = null
            attachmentLabel.text = "$name (${cleaned.length} belgi)"
            attachmentBar.visibility = View.VISIBLE
        } catch (_: Exception) {
            Toast.makeText(this, "Faylni o'qishda xatolik", Toast.LENGTH_SHORT).show()
        }
    }

    private fun clearPendingAttachment() {
        pendingImageBase64 = null
        pendingFileName = null
        pendingFileText = null
        attachmentBar.visibility = View.GONE
    }

    private fun showSmoothNewChatDialog() {
        val dialog = createStyledDialog()
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(22), dp(22), dp(20))
            background = roundRect("#121826", "#243044", 22f)
        }

        val title = TextView(this).apply {
            text = "Yangi dars chati"
            textSize = 18f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }

        val sub = TextView(this).apply {
            text = "Qaysi fan yoki mavzu bo'yicha shug'ullanasiz?"
            textSize = 13f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, dp(4), 0, dp(16))
        }

        val presets = arrayOf("Turk tili", "Ingliz tili", "Matematika", "Dasturlash", "Tarix", "Boshqa fan...")
        val spinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, presets)
            background = roundRect("#0B0F19", "#243044", 12f)
            setPadding(dp(12), dp(8), dp(12), dp(8))
        }

        val customInput = EditText(this).apply {
            hint = "Fan nomini yozing..."
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            visibility = View.GONE
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = roundRect("#0B0F19", "#243044", 12f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(12)
            layoutParams = lp
        }

        spinner.onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, pos: Int, id: Long) {
                (view as? TextView)?.setTextColor(Color.WHITE)
                customInput.visibility = if (pos == presets.lastIndex) View.VISIBLE else View.GONE
            }
            override fun onNothingSelected(parent: android.widget.AdapterView<*>?) {}
        }

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(20)
            layoutParams = lp
        }

        val btnCancel = makeSmoothButton("Bekor", "#1A2234", "#28354D", Color.parseColor("#94A3B8"), 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.rightMargin = dp(8)
            layoutParams = lp
            setOnClickListener { dialog.dismiss() }
        }

        val btnCreate = makeSmoothButton("Boshlash", "#2563EB", "#3B82F6", Color.WHITE, 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.leftMargin = dp(8)
            layoutParams = lp
            setOnClickListener {
                val selected = if (spinner.selectedItemPosition == presets.lastIndex) {
                    customInput.text.toString().trim().ifEmpty { "Umumiy dars" }
                } else {
                    presets[spinner.selectedItemPosition]
                }
                dialog.dismiss()
                createNewChatSession(selected)
            }
        }

        btnRow.addView(btnCancel)
        btnRow.addView(btnCreate)
        card.addView(title)
        card.addView(sub)
        card.addView(spinner)
        card.addView(customInput)
        card.addView(btnRow)
        dialog.setContentView(card)
        dialog.show()
    }

    private fun createNewChatSession(subject: String) {
        val db = dbHelper.writableDatabase
        val now = System.currentTimeMillis()
        val values = ContentValues().apply {
            put("title", "$subject darsi")
            put("subject", subject)
            put("created_at", now)
        }
        val newId = db.insert("chats", null, values)
        currentChatId = newId
        currentSubject = subject
        getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .edit().putString("subject", subject).apply()
        subjectTitle.text = currentSubject

        val greeting = "Salom! **$currentSubject** bo'yicha darsga xush kelibsiz.

" +
            "- **+** tugmasi orqali lug'at rasmi yoki fayl yuklang - AI o'qib savollar va **interaktiv HTML test** tuzadi.
" +
            "- **Maqsad qo'ying:** *'Bugun 20 ta so'z yodlayman'* deb reja tuzing.
" +
            "- **Qulfni oching:** Test yoki mashqda **85%+** to'plasangiz, ilovalar 45 daqiqaga ochiladi."
        saveMessage(newId, "assistant", greeting)
        refreshDrawerSessions()
        loadMessagesForChat(newId)
    }

    private fun ensureInitialChatExists() {
        val db = dbHelper.readableDatabase
        db.rawQuery("SELECT id, subject FROM chats ORDER BY id DESC LIMIT 1", null).use { cursor ->
            if (cursor.moveToFirst()) {
                currentChatId = cursor.getLong(0)
                currentSubject = cursor.getString(1)
                subjectTitle.text = currentSubject
                return
            }
        }
        createNewChatSession(currentSubject)
    }

    private fun refreshDrawerSessions() {
        val list = mutableListOf<ChatSession>()
        val db = dbHelper.readableDatabase
        db.rawQuery("SELECT id, title, subject FROM chats ORDER BY id DESC", null).use { cursor ->
            while (cursor.moveToNext()) {
                list.add(ChatSession(cursor.getLong(0), cursor.getString(1), cursor.getString(2)))
            }
        }
        sessions = list
        sessionsContainer.removeAllViews()

        list.forEach { session ->
            val isActive = session.id == currentChatId
            val item = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(14), dp(12), dp(14), dp(12))
                background = roundRect(
                    if (isActive) "#172554" else "#131926",
                    if (isActive) "#2563EB" else "#1E293B",
                    14f
                )
                val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                lp.bottomMargin = dp(8)
                layoutParams = lp
                setOnClickListener {
                    currentChatId = session.id
                    currentSubject = session.subject
                    getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
                        .edit().putString("subject", currentSubject).apply()
                    subjectTitle.text = currentSubject
                    loadMessagesForChat(currentChatId)
                    refreshDrawerSessions()
                    drawerLayout.closeDrawers()
                }
            }

            val tvTitle = TextView(this).apply {
                text = session.title
                textSize = 14f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(Color.parseColor("#F8FAFC"))
            }

            val tvSub = TextView(this).apply {
                text = session.subject
                textSize = 11f
                setTextColor(if (isActive) Color.parseColor("#93C5FD") else Color.parseColor("#64748B"))
                setPadding(0, dp(2), 0, 0)
            }

            item.addView(tvTitle)
            item.addView(tvSub)
            sessionsContainer.addView(item)
        }
    }

    private fun saveMessage(chatId: Long, role: String, content: String) {
        val db = dbHelper.writableDatabase
        val values = ContentValues().apply {
            put("chat_id", chatId)
            put("role", role)
            put("content", content)
            put("created_at", System.currentTimeMillis())
        }
        db.insert("messages", null, values)
    }

    private fun loadMessagesForChat(chatId: Long) {
        chatContainer.removeAllViews()
        val db = dbHelper.readableDatabase
        db.rawQuery(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id ASC",
            arrayOf(chatId.toString())
        ).use { cursor ->
            while (cursor.moveToNext()) {
                appendBubble(cursor.getString(0), cursor.getString(1), animate = false)
            }
        }
        chatScrollView.post { chatScrollView.fullScroll(View.FOCUS_DOWN) }
    }

    private fun stripHtmlFence(input: String): String {
        val startFence = input.indexOf("```html")
        if (startFence >= 0) {
            val endFence = input.indexOf("```", startFence + 7)
            if (endFence > startFence) {
                return (input.substring(0, startFence) + "[Interaktiv HTML test yaratildi]" + input.substring(endFence + 3)).trim()
            }
        }
        return input
    }

    private fun getRecentMessages(chatId: Long): JSONArray {
        val arr = JSONArray()
        val db = dbHelper.readableDatabase
        db.rawQuery(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT 14",
            arrayOf(chatId.toString())
        ).use { cursor ->
            val temp = mutableListOf<Pair<String, String>>()
            while (cursor.moveToNext()) {
                val content = cursor.getString(1)
                val trimmed = if (content.contains("```html")) stripHtmlFence(content) else content
                temp.add(cursor.getString(0) to trimmed)
            }
            temp.reversed().forEach { (role, content) ->
                arr.put(JSONObject().apply {
                    put("role", role)
                    put("content", content)
                })
            }
        }
        return arr
    }

    private fun extractHtmlBlock(text: String): String? {
        val startFence = text.indexOf("```html")
        if (startFence >= 0) {
            val contentStart = startFence + 7
            val endFence = text.indexOf("```", contentStart)
            if (endFence > contentStart) {
                return text.substring(contentStart, endFence).trim()
            }
        }
        val docIdx = text.indexOf("<!DOCTYPE html")
        if (docIdx >= 0) {
            return text.substring(docIdx).trim()
        }
        return null
    }

    private fun appendBubble(role: String, text: String, animate: Boolean = true) {
        val isUser = role == "user"
        val htmlCode = if (!isUser) extractHtmlBlock(text) else null

        val wrapper = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = if (isUser) Gravity.END else Gravity.START
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(4)
            lp.bottomMargin = dp(6)
            layoutParams = lp
        }

        val bubbleBg = GradientDrawable().apply {
            setColor(Color.parseColor(if (isUser) "#2563EB" else "#131926"))
            setStroke(2, Color.parseColor(if (isUser) "#3B82F6" else "#202B3D"))
            val r = dpf(18f)
            val tail = dpf(5f)
            cornerRadii = if (isUser) {
                floatArrayOf(r, r, r, r, tail, tail, r, r)
            } else {
                floatArrayOf(r, r, r, r, r, r, tail, tail)
            }
        }

        var displayText = text.replace("[UNLOCK]", "").trim()
        if (htmlCode != null) {
            displayText = stripHtmlFence(displayText)
                .replace("[Interaktiv HTML test yaratildi]", "")
                .trim()
                .ifEmpty { "Interaktiv HTML test tayyor! Boshlash uchun quyidagi tugmani bosing." }
        }

        val tv = TextView(this).apply {
            textSize = 15f
            setLineSpacing(dpf(2f), 1.05f)
            setTextColor(Color.parseColor("#F8FAFC"))
            setPadding(dp(15), dp(11), dp(15), dp(11))
            background = bubbleBg
            maxWidth = (resources.displayMetrics.widthPixels * 0.78).toInt()
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }

        markwon.setMarkdown(tv, displayText)
        wrapper.addView(tv)

        if (htmlCode != null) {
            val quizCard = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(16), dp(14), dp(16), dp(14))
                background = roundRect("#0F233C", "#2563EB", 18f)
                val lp = LinearLayout.LayoutParams(
                    (resources.displayMetrics.widthPixels * 0.78).toInt(),
                    ViewGroup.LayoutParams.WRAP_CONTENT
                )
                lp.topMargin = dp(8)
                layoutParams = lp
            }

            val qTitle = TextView(this).apply {
                text = "Interaktiv HTML test"
                textSize = 15f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(Color.WHITE)
            }

            val qSub = TextView(this).apply {
                text = "85% va undan yuqori natija olsangiz, ilovalar avtomatik ochiladi."
                textSize = 12f
                setTextColor(Color.parseColor("#93C5FD"))
                setPadding(0, dp(4), 0, dp(12))
            }

            val btnLaunch = makeSmoothButton("Testni boshlash", "#2563EB", "#60A5FA", Color.WHITE, 12f).apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(42))
                setOnClickListener { openHtmlQuizModal(htmlCode) }
            }

            quizCard.addView(qTitle)
            quizCard.addView(qSub)
            quizCard.addView(btnLaunch)
            wrapper.addView(quizCard)
        }

        if (animate) {
            wrapper.alpha = 0f
            wrapper.translationY = dpf(8f)
            chatContainer.addView(wrapper)
            wrapper.animate().alpha(1f).translationY(0f).setDuration(180L).start()
        } else {
            chatContainer.addView(wrapper)
        }
        chatScrollView.post { chatScrollView.fullScroll(View.FOCUS_DOWN) }
    }

    private fun openHtmlQuizModal(rawHtml: String) {
        val dialog = Dialog(this, android.R.style.Theme_Black_NoTitleBar_Fullscreen)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#090C12"))
        }

        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            setBackgroundColor(Color.parseColor("#0E131F"))
        }

        val title = TextView(this).apply {
            text = "Interaktiv test ($currentSubject)"
            textSize = 16f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

        val btnClose = makeSmoothButton("Yopish", "#1E293B", "#334155", Color.parseColor("#F87171"), 10f).apply {
            layoutParams = LinearLayout.LayoutParams(dp(78), dp(36))
            setOnClickListener { dialog.dismiss() }
        }

        header.addView(title)
        header.addView(btnClose)

        val webView = WebView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
            setBackgroundColor(Color.parseColor("#090C12"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            webChromeClient = WebChromeClient()
            webViewClient = WebViewClient()
        }

        webView.addJavascriptInterface(object : Any() {
            @JavascriptInterface
            fun onQuizFinished(percent: Int, correct: Int, total: Int) {
                uiHandler.post {
                    dialog.dismiss()
                    val passed = percent >= 85
                    val resultMsg = if (passed) {
                        "**HTML test yakunlandi!**
Natija: **$correct / $total ($percent%)** - A'lo! Chalg'ituvchi ilovalar 45 daqiqaga ochildi."
                    } else {
                        "**HTML test yakunlandi.**
Natija: **$correct / $total ($percent%)** - Qulfni ochish uchun kamida **85%** kerak. Xatolarni ko'rib qayta urinib ko'ring!"
                    }
                    saveMessage(currentChatId, "assistant", resultMsg)
                    appendBubble("assistant", resultMsg, animate = true)
                    if (passed) {
                        grantTemporaryUnlock(45)
                    }
                }
            }
        }, "FocusLockBridge")

        root.addView(header)
        root.addView(webView)
        dialog.setContentView(root)
        dialog.show()

        webView.loadDataWithBaseURL(null, rawHtml, "text/html", "UTF-8", null)
    }

    private fun showTypingIndicator() {
        removeTypingIndicator()
        val wrapper = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.START
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(4)
            lp.bottomMargin = dp(6)
            layoutParams = lp
        }
        val tv = TextView(this).apply {
            text = "AI tahlil qilmoqda..."
            textSize = 13f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(dp(14), dp(10), dp(14), dp(10))
            background = roundRect("#131926", "#202B3D", 16f)
        }
        wrapper.addView(tv)
        typingBubble = wrapper
        chatContainer.addView(wrapper)
        chatScrollView.post { chatScrollView.fullScroll(View.FOCUS_DOWN) }
    }

    private fun removeTypingIndicator() {
        typingBubble?.let { chatContainer.removeView(it) }
        typingBubble = null
    }

    private fun resolveAvailableGroqModel(apiKey: String, needVision: Boolean): String {
        val req = Request.Builder()
            .url("https://api.groq.com/openai/v1/models")
            .addHeader("Authorization", "Bearer $apiKey")
            .get()
            .build()

        http.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                val msg = JSONObject(body).optJSONObject("error")?.optString("message")
                throw Exception(msg ?: "Groq API kaliti noto'g'ri yoki muddati tugagan")
            }
            val data = JSONObject(body).optJSONArray("data") ?: JSONArray()
            val available = mutableListOf<String>()
            for (i in 0 until data.length()) {
                val rawId = data.getJSONObject(i).optString("id", "")
                val lower = rawId.lowercase()
                if (rawId.isNotBlank() &&
                    !lower.contains("orpheus") &&
                    !lower.contains("whisper") &&
                    !lower.contains("guard") &&
                    !lower.contains("tts") &&
                    !lower.contains("embed") &&
                    !lower.contains("audio")
                ) {
                    available.add(rawId)
                }
            }
            if (needVision) {
                val visionPreferred = listOf(
                    "meta-llama/llama-4-scout-17b-16e-instruct",
                    "meta-llama/llama-4-maverick-17b-128e-instruct",
                    "llama-3.2-90b-vision-preview",
                    "llama-3.2-11b-vision-preview"
                )
                return visionPreferred.firstOrNull { it in available }
                    ?: available.firstOrNull { it.lowercase().contains("vision") || it.lowercase().contains("llama-4") }
                    ?: throw Exception("Bu Groq kalitida rasm o'qiydigan Vision modeli topilmadi")
            }
            val textOnly = available.filter { !it.lowercase().contains("vision") }
            val preferred = listOf(
                "llama-3.3-70b-versatile",
                "llama-3.1-8b-instant",
                "gemma2-9b-it",
                "mixtral-8x7b-32768"
            )
            return preferred.firstOrNull { it in textOnly }
                ?: textOnly.firstOrNull {
                    val l = it.lowercase()
                    l.contains("llama") || l.contains("qwen") || l.contains("gemma") || l.contains("mixtral")
                }
                ?: textOnly.firstOrNull()
                ?: throw Exception("Bu Groq kalitida faol chat modeli topilmadi")
        }
    }

    private fun sendUserMessage(text: String) {
        val imgB64 = pendingImageBase64
        val fileName = pendingFileName
        val fileText = pendingFileText
        clearPendingAttachment()

        val userBubbleDisplay = when {
            imgB64 != null -> "[Lug'at/Dars rasmi]
$text"
            !fileText.isNullOrBlank() -> "[$fileName]
$text"
            else -> text
        }

        val messageForHistory = if (!fileText.isNullOrBlank()) {
            "$text

[Yuklangan fayl ($fileName) matni]:
$fileText"
        } else {
            userBubbleDisplay
        }

        saveMessage(currentChatId, "user", messageForHistory)
        appendBubble("user", userBubbleDisplay, animate = true)
        showTypingIndicator()

        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val provider = prefs.getString("provider", "groq") ?: "groq"
        val customApiKey = prefs.getString("custom_api_key", "") ?: ""

        scope.launch {
            try {
                val replyRaw = withContext(Dispatchers.IO) {
                    if (provider.equals("groq", ignoreCase = true) && customApiKey.isNotBlank()) {
                        val activeModel = resolveAvailableGroqModel(customApiKey, needVision = imgB64 != null)
                        val msgs = JSONArray()
                        msgs.put(JSONObject().apply {
                            put("role", "system")
                            put(
                                "content",
                                "Sen FocusLock AI - foydalanuvchiga rasm va fayllardan lug'at/mavzularni o'qib o'rgatadigan, maqsad bo'yicha reja tuzadigan, savol-javob va interaktiv HTML test yaratadigan shaxsiy AI ustozsan. Joriy fan: $currentSubject. " +
                                    "QOIDALAR: " +
                                    "1) RASM/FAYL TAHLILI: Foydalanuvchi rasm yoki fayl yuborsa, ichidagi barcha so'zlar, tarjimalar yoki qoidalarni aniq ajratib ko'rsat va o'rgat. " +
                                    "2) INTERAKTIV HTML TEST: Foydalanuvchi 'HTML test' yoki 'interaktiv test' so'rasa, ```html ... ``` bloki ichida to'liq ishlaydigan, qorong'i temadagi (#090C12 fon, oq matn, #2563EB tugmalar) mobilga mos HTML/CSS/JS test yoz. Test tugagach JavaScript orqali albatta window.FocusLockBridge && window.FocusLockBridge.onQuizFinished(percent, correct, total) funksiyasini chaqir! " +
                                    "3) MAQSAD VA REJA: Maqsad aytsa, 3-4 bosqichli reja tuz va 1-bosqichni boshla. " +
                                    "4) ODDIY MASHQ: 'Dars boshlaymiz' desa, ketma-ket 5 ta savol ber (har safar 1 ta savol, variantlar takrorlanmasin). 85%+ bo'lsa oxiriga [UNLOCK] yoz. " +
                                    "5) O'zbek tilida ravon javob ber."
                            )
                        })
                        val recent = getRecentMessages(currentChatId)
                        for (i in 0 until recent.length()) {
                            val item = recent.getJSONObject(i)
                            if (i == recent.length() - 1 && imgB64 != null) {
                                val contentArr = JSONArray().apply {
                                    put(JSONObject().apply {
                                        put("type", "text")
                                        put("text", text)
                                    })
                                    put(JSONObject().apply {
                                        put("type", "image_url")
                                        put("image_url", JSONObject().apply {
                                            put("url", "data:image/jpeg;base64,$imgB64")
                                        })
                                    })
                                }
                                msgs.put(JSONObject().apply {
                                    put("role", "user")
                                    put("content", contentArr)
                                })
                            } else {
                                msgs.put(item)
                            }
                        }

                        val bodyJson = JSONObject().apply {
                            put("model", activeModel)
                            put("messages", msgs)
                            put("temperature", 0.4)
                            put("max_tokens", 3072)
                        }.toString().toRequestBody("application/json".toMediaType())

                        val req = Request.Builder()
                            .url("https://api.groq.com/openai/v1/chat/completions")
                            .addHeader("Authorization", "Bearer $customApiKey")
                            .addHeader("Content-Type", "application/json")
                            .post(bodyJson)
                            .build()

                        http.newCall(req).execute().use { resp ->
                            val body = resp.body?.string().orEmpty()
                            val obj = JSONObject(body)
                            if (!resp.isSuccessful) {
                                val errObj = obj.optJSONObject("error")
                                throw Exception(errObj?.optString("message") ?: "Groq xatosi")
                            }
                            obj.getJSONArray("choices")
                                .getJSONObject(0)
                                .getJSONObject("message")
                                .getString("content")
                        }
                    } else {
                        val payload = JSONObject().apply {
                            put("messages", getRecentMessages(currentChatId))
                            put("subject", currentSubject)
                            put("provider", provider)
                            put("customApiKey", customApiKey)
                            if (imgB64 != null) put("imageBase64", imgB64)
                        }.toString().toRequestBody("application/json".toMediaType())

                        val req = Request.Builder()
                            .url("${BuildConfig.BACKEND_URL}/api/chat")
                            .addHeader("Content-Type", "application/json")
                            .post(payload)
                            .build()

                        http.newCall(req).execute().use { resp ->
                            val body = resp.body?.string().orEmpty()
                            val obj = JSONObject(body)
                            if (!resp.isSuccessful) {
                                throw Exception(obj.optString("error", "AI so'rovida xatolik"))
                            }
                            obj.optString("reply", "")
                        }
                    }
                }

                removeTypingIndicator()
                saveMessage(currentChatId, "assistant", replyRaw)
                appendBubble("assistant", replyRaw, animate = true)

                if (replyRaw.contains("[UNLOCK]")) {
                    grantTemporaryUnlock(45)
                }
            } catch (e: Exception) {
                removeTypingIndicator()
                val errMsg = "Xatolik: ${e.message ?: "Server bilan bog'lanib bo'lmadi"}. Sozlamalar -> Oflayn mini-test orqali ilovalarni ochishingiz mumkin."
                saveMessage(currentChatId, "assistant", errMsg)
                appendBubble("assistant", errMsg, animate = true)
            }
        }
    }

    private fun showSmoothOfflineQuiz() {
        val questions = listOf(
            Triple("Turkcha 'Kitap' so'zining ma'nosi nima?", "kitob", "Masalan: kitob"),
            Triple("Turkcha 'Okul' so'zining ma'nosi nima?", "maktab", "Masalan: maktab"),
            Triple("17 + 28 = ?", "45", "Son kiriting"),
            Triple("Inglizcha 'Focus' so'zi nima degani?", "diqqat", "Masalan: diqqat"),
            Triple("12 x 6 = ?", "72", "Son kiriting")
        ).shuffled()

        val q = questions.first()
        val dialog = createStyledDialog()
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(22), dp(22), dp(20))
            background = roundRect("#121826", "#243044", 22f)
        }

        val title = TextView(this).apply {
            text = "Oflayn tezkor test"
            textSize = 18f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }

        val questionTv = TextView(this).apply {
            text = q.first
            textSize = 15f
            setTextColor(Color.parseColor("#CBD5E1"))
            setPadding(0, dp(10), 0, dp(16))
        }

        val input = EditText(this).apply {
            hint = q.third
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = roundRect("#0B0F19", "#243044", 12f)
        }

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(18)
            layoutParams = lp
        }

        val btnCancel = makeSmoothButton("Bekor", "#1A2234", "#28354D", Color.parseColor("#94A3B8"), 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.rightMargin = dp(8)
            layoutParams = lp
            setOnClickListener { dialog.dismiss() }
        }

        val btnCheck = makeSmoothButton("Tekshirish", "#059669", "#10B981", Color.WHITE, 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.leftMargin = dp(8)
            layoutParams = lp
            setOnClickListener {
                val ans = input.text.toString().trim().lowercase()
                if (ans == q.second) {
                    dialog.dismiss()
                    grantTemporaryUnlock(20)
                } else {
                    Toast.makeText(this@MainActivity, "Noto'g'ri javob!", Toast.LENGTH_SHORT).show()
                }
            }
        }

        btnRow.addView(btnCancel)
        btnRow.addView(btnCheck)
        card.addView(title)
        card.addView(questionTv)
        card.addView(input)
        card.addView(btnRow)
        dialog.setContentView(card)
        dialog.show()
    }

    private fun grantTemporaryUnlock(minutes: Int) {
        val unlockUntil = System.currentTimeMillis() + minutes * 60_000L
        getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .edit().putLong("unlock_until", unlockUntil).apply()

        val svcIntent = Intent(this, FocusLockService::class.java).apply {
            action = FocusLockService.ACTION_UNLOCK_GRANTED
        }
        ContextCompat.startForegroundService(this, svcIntent)
        refreshStatusBadge()
        Toast.makeText(this, "Tabriklaymiz! Ilovalar $minutes daqiqaga ochildi.", Toast.LENGTH_LONG).show()
    }

    private fun refreshStatusBadge() {
        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val unlockUntil = prefs.getLong("unlock_until", 0L)
        val remainingMs = unlockUntil - System.currentTimeMillis()
        if (remainingMs > 0L) {
            val mins = (remainingMs / 60_000L) + 1
            statusPill.text = "Ochiq • $mins daq qoldi"
            statusPill.setTextColor(Color.parseColor("#34D399"))
        } else {
            statusPill.text = "Qulflangan • Dars kerak"
            statusPill.setTextColor(Color.parseColor("#F87171"))
        }
    }

    private fun showSmoothSettingsDialog() {
        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val dialog = createStyledDialog()

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(22), dp(22), dp(20))
            background = roundRect("#121826", "#243044", 22f)
        }

        val title = TextView(this).apply {
            text = "Sozlamalar"
            textSize = 19f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            setPadding(0, 0, 0, dp(16))
        }

        val lblSubj = makeFieldLabel("Asosiy fan")
        val subjectEt = makeStyledInput("Masalan: Turk tili", prefs.getString("subject", currentSubject) ?: "")

        val lblProv = makeFieldLabel("AI provayder")
        val providerEt = makeStyledInput("groq / openai / gemini", prefs.getString("provider", "groq") ?: "groq")

        val lblKey = makeFieldLabel("Groq API kalit (bo'sh qolsa Vercel ishlaydi)")
        val keyEt = makeStyledInput("gsk_...", prefs.getString("custom_api_key", "") ?: "")

        val btnOfflineTest = makeSmoothButton("Oflayn mini-test (AI ishlamasa)", "#162033", "#2A3B59", Color.parseColor("#38BDF8"), 12f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(44))
            lp.topMargin = dp(16)
            layoutParams = lp
            setOnClickListener {
                dialog.dismiss()
                showSmoothOfflineQuiz()
            }
        }

        val btnLockNow = makeSmoothButton("Hozir qulflash (Taymerni tugatish)", "#162033", "#2A3B59", Color.parseColor("#FBBF24"), 12f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(44))
            lp.topMargin = dp(8)
            layoutParams = lp
            setOnClickListener {
                prefs.edit().putLong("unlock_until", 0L).apply()
                refreshStatusBadge()
                startMonitoringServiceIfPermitted()
                dialog.dismiss()
                Toast.makeText(this@MainActivity, "Bloklash rejimi yoqildi", Toast.LENGTH_SHORT).show()
            }
        }

        val btnLogout = makeSmoothButton("Akkauntdan chiqish", "#2A1215", "#7F1D1D", Color.parseColor("#F87171"), 12f).apply {
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(44))
            lp.topMargin = dp(8)
            layoutParams = lp
            setOnClickListener {
                dialog.dismiss()
                prefs.edit().remove("access_token").apply()
                finishAffinity()
                startActivity(Intent(this@MainActivity, MainActivity::class.java))
            }
        }

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = dp(18)
            layoutParams = lp
        }

        val btnCancel = makeSmoothButton("Bekor", "#1A2234", "#28354D", Color.parseColor("#94A3B8"), 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.rightMargin = dp(8)
            layoutParams = lp
            setOnClickListener { dialog.dismiss() }
        }

        val btnSave = makeSmoothButton("Saqlash", "#2563EB", "#3B82F6", Color.WHITE, 12f).apply {
            val lp = LinearLayout.LayoutParams(0, dp(44), 1f)
            lp.leftMargin = dp(8)
            layoutParams = lp
            setOnClickListener {
                val newSubj = subjectEt.text.toString().trim().ifEmpty { "Turk tili" }
                currentSubject = newSubj
                subjectTitle.text = currentSubject
                prefs.edit()
                    .putString("subject", newSubj)
                    .putString("provider", providerEt.text.toString().trim().ifEmpty { "groq" })
                    .putString("custom_api_key", keyEt.text.toString().trim())
                    .apply()
                dialog.dismiss()
                Toast.makeText(this@MainActivity, "Saqlandi", Toast.LENGTH_SHORT).show()
            }
        }

        btnRow.addView(btnCancel)
        btnRow.addView(btnSave)

        card.addView(title)
        card.addView(lblSubj)
        card.addView(subjectEt)
        card.addView(lblProv)
        card.addView(providerEt)
        card.addView(lblKey)
        card.addView(keyEt)
        card.addView(btnOfflineTest)
        card.addView(btnLockNow)
        card.addView(btnLogout)
        card.addView(btnRow)

        dialog.setContentView(card)
        dialog.show()
    }

    private fun createStyledDialog(): Dialog {
        return Dialog(this).apply {
            requestWindowFeature(Window.FEATURE_NO_TITLE)
            window?.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            window?.setLayout(
                (resources.displayMetrics.widthPixels * 0.90).toInt(),
                WindowManager.LayoutParams.WRAP_CONTENT
            )
        }
    }

    private fun makeFieldLabel(label: String): TextView {
        return TextView(this).apply {
            text = label
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(dp(2), dp(10), 0, dp(4))
        }
    }

    private fun makeStyledInput(hintText: String, value: String): EditText {
        return EditText(this).apply {
            hint = hintText
            setText(value)
            textSize = 14f
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            setPadding(dp(14), dp(11), dp(14), dp(11))
            background = roundRect("#0B0F19", "#243044", 12f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
    }

    private fun makeSmoothButton(
        label: String,
        fillHex: String,
        strokeHex: String,
        textColor: Int,
        radiusDp: Float
    ): TextView {
        return TextView(this).apply {
            text = label
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(textColor)
            gravity = Gravity.CENTER
            background = roundRect(fillHex, strokeHex, radiusDp)
        }
    }

    private fun roundRect(fillHex: String, strokeHex: String, radiusDp: Float): GradientDrawable {
        return GradientDrawable().apply {
            setColor(Color.parseColor(fillHex))
            cornerRadius = dpf(radiusDp)
            setStroke(2, Color.parseColor(strokeHex))
        }
    }

    private fun hasAllRequiredPermissions(): Boolean {
        return hasUsageStatsPermission() &&
            hasOverlayPermission() &&
            (!isXiaomiDevice() || hasMiuiBackgroundPopupPermission())
    }

    private fun isXiaomiDevice(): Boolean {
        val m = Build.MANUFACTURER.lowercase()
        val b = Build.BRAND.lowercase()
        return m.contains("xiaomi") || b.contains("redmi") || b.contains("poco")
    }

    private fun hasMiuiBackgroundPopupPermission(): Boolean {
        if (!isXiaomiDevice()) return true
        return try {
            val appOps = getSystemService(Context.APP_OPS_SERVICE) as AppOpsManager
            val method = appOps.javaClass.getMethod(
                "checkOpNoThrow",
                Int::class.javaPrimitiveType,
                Int::class.javaPrimitiveType,
                String::class.java
            )
            val result = method.invoke(appOps, 10021, Process.myUid(), packageName) as Int
            result == AppOpsManager.MODE_ALLOWED
        } catch (_: Exception) {
            getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
                .getBoolean("miui_popup_confirmed", false)
        }
    }

    private fun openMiuiPermissionsEditor() {
        getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .edit().putBoolean("miui_popup_confirmed", true).apply()
        try {
            val intent = Intent("miui.intent.action.APP_PERM_EDITOR").apply {
                setClassName(
                    "com.miui.securitycenter",
                    "com.miui.permcenter.permissions.PermissionsEditorActivity"
                )
                putExtra("extra_pkgname", packageName)
            }
            startActivity(intent)
        } catch (_: Exception) {
            startActivity(
                Intent(
                    Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:$packageName")
                )
            )
        }
    }

    private fun hasOverlayPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            Settings.canDrawOverlays(this)
        } else {
            true
        }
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

    private fun startMonitoringServiceIfPermitted() {
        if (hasAllRequiredPermissions()) {
            ContextCompat.startForegroundService(this, Intent(this, FocusLockService::class.java))
        }
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 301)
            }
        }
    }

    override fun onDestroy() {
        uiHandler.removeCallbacks(timerRunnable)
        scope.cancel()
        super.onDestroy()
    }
}
'''

root = Path(".")
target = root / "app/src/main/java/uz/revilend/aifocuslock/MainActivity.kt"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(KT_CODE, encoding="utf-8")
print("Wrote MainActivity.kt successfully")
