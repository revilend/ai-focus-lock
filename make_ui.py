from pathlib import Path

root = Path(".")

main_activity = """package uz.revilend.aifocuslock

import android.Manifest
import android.app.AlertDialog
import android.app.AppOpsManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.provider.Settings
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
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
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    private lateinit var markwon: Markwon
    private lateinit var dbHelper: ChatDbHelper
    private lateinit var drawerLayout: DrawerLayout
    private lateinit var drawerListView: ListView
    private lateinit var chatScrollView: ScrollView
    private lateinit var chatContainer: LinearLayout
    private lateinit var statusText: TextView
    private lateinit var subjectBadge: TextView
    private lateinit var inputPrompt: EditText

    private var currentChatId: Long = -1L
    private var currentSubject: String = "Turk tili"
    private var sessions: List<ChatSession> = emptyList()
    private var currentScreen: String = "none"
    private val uiHandler = Handler(Looper.getMainLooper())

    private val timerRunnable = object : Runnable {
        override fun run() {
            if (currentScreen == "workspace") {
                refreshStatusBadge()
            }
            uiHandler.postDelayed(this, 1000L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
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
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(56, 64, 56, 64)
            setBackgroundColor(Color.parseColor("#0B0E14"))
        }

        val badge = TextView(this).apply {
            text = "FOCUSLOCK AI"
            textSize = 12f
            letterSpacing = 0.2f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#38BDF8"))
            gravity = Gravity.CENTER
            setPadding(24, 10, 24, 10)
            background = cardDrawable("#111827", "#1E3A5F", 50f)
        }

        val title = TextView(this).apply {
            text = "Diqqatni jamlang"
            textSize = 28f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            setPadding(0, 24, 0, 8)
        }

        val subtitle = TextView(this).apply {
            text = "Dars vazifasini bajaring — chalg'ituvchi ilovalar avtomatik ochiladi."
            textSize = 14f
            setTextColor(Color.parseColor("#94A3B8"))
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, 40)
        }

        val emailInput = EditText(this).apply {
            hint = "Email manzil"
            inputType = InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            setPadding(36, 30, 36, 30)
            background = cardDrawable("#131823", "#232B3A", 24f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

        val passInput = EditText(this).apply {
            hint = "Parol (kamida 6 belgi)"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            setPadding(36, 30, 36, 30)
            background = cardDrawable("#131823", "#232B3A", 24f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 20
            layoutParams = lp
        }

        val btnLogin = Button(this).apply {
            text = "KIRISH"
            textSize = 15f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = cardDrawable("#2563EB", "#3B82F6", 24f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 120)
            lp.topMargin = 28
            layoutParams = lp
        }

        val btnRegister = Button(this).apply {
            text = "RO'YXATDAN O'TISH"
            textSize = 14f
            setTextColor(Color.parseColor("#93C5FD"))
            background = cardDrawable("#131823", "#232B3A", 24f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 112)
            lp.topMargin = 16
            layoutParams = lp
        }

        val btnGoogle = Button(this).apply {
            text = "GOOGLE ORQALI KIRISH"
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.parseColor("#0B0E14"))
            background = cardDrawable("#F8FAFC", "#FFFFFF", 24f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 120)
            lp.topMargin = 20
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

        root.addView(badge)
        root.addView(title)
        root.addView(subtitle)
        root.addView(emailInput)
        root.addView(passInput)
        root.addView(btnLogin)
        root.addView(btnRegister)
        root.addView(btnGoogle)
        setContentView(root)
    }

    private fun showPermissionsGateScreen() {
        currentScreen = "permissions"
        val hasUsage = hasUsageStatsPermission()
        val hasOverlay = hasOverlayPermission()
        val isXiaomi = isXiaomiDevice()
        val hasMiuiPopup = hasMiuiBackgroundPopupPermission()
        val allGranted = hasAllRequiredPermissions()

        val scroll = ScrollView(this).apply {
            setBackgroundColor(Color.parseColor("#0B0E14"))
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(48, 64, 48, 64)
            setBackgroundColor(Color.parseColor("#0B0E14"))
        }

        val icon = TextView(this).apply {
            text = "🔒"
            textSize = 42f
            gravity = Gravity.CENTER
        }

        val title = TextView(this).apply {
            text = "Majburiy ruxsatlar"
            textSize = 24f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            setPadding(0, 16, 0, 8)
        }

        val subtitle = TextView(this).apply {
            text = "FocusLock AI ishlashi va chalg'ituvchi ilovalarni bloklashi uchun quyidagi ruxsatlarni yoqing. Ruxsatlar berilmaguncha chat ochilmaydi."
            textSize = 14f
            setTextColor(Color.parseColor("#94A3B8"))
            gravity = Gravity.CENTER
            setPadding(0, 0, 0, 32)
        }

        val usageCard = buildPermissionCard(
            title = "1. Foydalanish statistikasi (Usage Access)",
            desc = "Qaysi chalg'ituvchi ilova ochilganini aniqlash uchun kerak.",
            granted = hasUsage
        ) {
            startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))
        }

        val overlayCard = buildPermissionCard(
            title = "2. Ilovalar ustida ko'rsatish (Overlay)",
            desc = "Bloklangan ilova ustidan qulf oynasini chiqarish uchun kerak.",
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
                title = "3. Fonda qalqib chiquvchi oyna (Xiaomi)",
                desc = "Boshqa ruxsatlar ichidan 'Fonda ishlayotganda qalqib chiquvchi oynalarni ko'rsatish'ni yoqing.",
                granted = hasMiuiPopup
            ) {
                openMiuiPermissionsEditor()
            }
        } else null

        val btnCheck = Button(this).apply {
            text = if (allGranted) "CHATGA O'TISH" else "RUXSATLARNI TEKSHIRISH"
            textSize = 15f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = if (allGranted) {
                cardDrawable("#10B981", "#34D399", 24f)
            } else {
                cardDrawable("#2563EB", "#3B82F6", 24f)
            }
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 120)
            lp.topMargin = 24
            layoutParams = lp
            setOnClickListener {
                if (hasAllRequiredPermissions()) {
                    startMonitoringServiceIfPermitted()
                    showMainWorkspace()
                } else {
                    Toast.makeText(this@MainActivity, "Barcha kerakli ruxsatlarni yoqing!", Toast.LENGTH_SHORT).show()
                    showPermissionsGateScreen()
                }
            }
        }

        root.addView(icon)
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
        title: String,
        desc: String,
        granted: Boolean,
        onGrantClick: () -> Unit
    ): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 28, 32, 28)
            background = cardDrawable(
                "#131823",
                if (granted) "#10B981" else "#334155",
                24f
            )
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.bottomMargin = 20
            layoutParams = lp
        }

        val topRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }

        val tvTitle = TextView(this).apply {
            text = title
            textSize = 15f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

        val statusBadge = TextView(this).apply {
            text = if (granted) "YOQILGAN" else "KERAK"
            textSize = 11f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(if (granted) Color.parseColor("#34D399") else Color.parseColor("#F87171"))
            setPadding(18, 8, 18, 8)
            background = cardDrawable(
                if (granted) "#064E3B" else "#450A0A",
                if (granted) "#10B981" else "#EF4444",
                50f
            )
        }

        topRow.addView(tvTitle)
        topRow.addView(statusBadge)

        val tvDesc = TextView(this).apply {
            text = desc
            textSize = 13f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, 10, 0, 18)
        }

        val btn = Button(this).apply {
            text = if (granted) "SOZLAMANI KO'RISH" else "YOQISH"
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = cardDrawable(
                if (granted) "#1E293B" else "#2563EB",
                if (granted) "#334155" else "#3B82F6",
                18f
            )
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 96)
            setOnClickListener { onGrantClick() }
        }

        card.addView(topRow)
        card.addView(tvDesc)
        card.addView(btn)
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
                    Toast.makeText(this@MainActivity, "Akkount yaratildi! Endi KIRISH tugmasini bosing.", Toast.LENGTH_LONG).show()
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
            setBackgroundColor(Color.parseColor("#0B0E14"))
        }

        val mainColumn = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#0B0E14"))
        }

        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(24, 24, 24, 20)
            setBackgroundColor(Color.parseColor("#111622"))
        }

        val menuBtn = ImageButton(this).apply {
            setImageResource(android.R.drawable.ic_menu_sort_by_size)
            setColorFilter(Color.parseColor("#E2E8F0"))
            background = cardDrawable("#1E293B", "#334155", 16f)
            layoutParams = LinearLayout.LayoutParams(96, 96)
            setOnClickListener { drawerLayout.openDrawer(Gravity.LEFT) }
        }

        val titleBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val lp = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            lp.leftMargin = 20
            layoutParams = lp
        }

        statusText = TextView(this).apply {
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }

        subjectBadge = TextView(this).apply {
            text = "Fan: $currentSubject"
            textSize = 12f
            setTextColor(Color.parseColor("#38BDF8"))
        }

        titleBox.addView(statusText)
        titleBox.addView(subjectBadge)

        val btnSettings = ImageButton(this).apply {
            setImageResource(android.R.drawable.ic_menu_preferences)
            setColorFilter(Color.parseColor("#E2E8F0"))
            background = cardDrawable("#1E293B", "#334155", 16f)
            layoutParams = LinearLayout.LayoutParams(96, 96)
            setOnClickListener { openSettingsDialog() }
        }

        topBar.addView(menuBtn)
        topBar.addView(titleBox)
        topBar.addView(btnSettings)

        chatScrollView = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
            setPadding(24, 16, 24, 16)
        }

        chatContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        chatScrollView.addView(chatContainer)

        val inputBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(20, 16, 20, 22)
            setBackgroundColor(Color.parseColor("#111622"))
        }

        inputPrompt = EditText(this).apply {
            hint = "'Dars boshlaymiz' yozing..."
            setTextColor(Color.WHITE)
            setHintTextColor(Color.parseColor("#64748B"))
            textSize = 15f
            setPadding(32, 24, 32, 24)
            background = cardDrawable("#182030", "#2A364F", 28f)
            val lp = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            lp.rightMargin = 14
            layoutParams = lp
        }

        val btnSend = Button(this).apply {
            text = "➤"
            textSize = 18f
            setTextColor(Color.WHITE)
            background = cardDrawable("#2563EB", "#3B82F6", 28f)
            layoutParams = LinearLayout.LayoutParams(110, 110)
            setOnClickListener {
                val text = inputPrompt.text.toString().trim()
                if (text.isNotEmpty()) {
                    inputPrompt.setText("")
                    sendUserMessage(text)
                }
            }
        }

        inputBar.addView(inputPrompt)
        inputBar.addView(btnSend)

        mainColumn.addView(topBar)
        mainColumn.addView(chatScrollView)
        mainColumn.addView(inputBar)

        val drawerPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(28, 52, 28, 32)
            setBackgroundColor(Color.parseColor("#111622"))
            val lp = DrawerLayout.LayoutParams(
                (resources.displayMetrics.widthPixels * 0.78).toInt(),
                ViewGroup.LayoutParams.MATCH_PARENT
            )
            lp.gravity = Gravity.LEFT
            layoutParams = lp
        }

        val drawerHeader = TextView(this).apply {
            text = "FocusLock AI"
            textSize = 22f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
        }

        val userEmail = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
            .getString("user_email", "Foydalanuvchi") ?: "Foydalanuvchi"

        val drawerSub = TextView(this).apply {
            text = userEmail
            textSize = 12f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, 6, 0, 24)
        }

        val btnNewChat = Button(this).apply {
            text = "+ Yangi dars chati"
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = cardDrawable("#2563EB", "#3B82F6", 20f)
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 108)
            lp.bottomMargin = 20
            layoutParams = lp
            setOnClickListener {
                drawerLayout.closeDrawers()
                promptNewChatSubject()
            }
        }

        val chatsLabel = TextView(this).apply {
            text = "Saqlangan chatlar"
            textSize = 13f
            setTextColor(Color.parseColor("#94A3B8"))
            setPadding(0, 0, 0, 12)
        }

        drawerListView = ListView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
            dividerHeight = 8
            setOnItemClickListener { _, _, position, _ ->
                if (position in sessions.indices) {
                    val chosen = sessions[position]
                    currentChatId = chosen.id
                    currentSubject = chosen.subject
                    getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
                        .edit().putString("subject", currentSubject).apply()
                    subjectBadge.text = "Fan: $currentSubject"
                    loadMessagesForChat(currentChatId)
                    drawerLayout.closeDrawers()
                }
            }
        }

        drawerPanel.addView(drawerHeader)
        drawerPanel.addView(drawerSub)
        drawerPanel.addView(btnNewChat)
        drawerPanel.addView(chatsLabel)
        drawerPanel.addView(drawerListView)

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

    private fun promptNewChatSubject() {
        val presets = arrayOf("Turk tili", "Ingliz tili", "Matematika", "Dasturlash", "Tarix", "Boshqa fan...")
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(40, 24, 40, 12)
        }
        val spinner = Spinner(this)
        spinner.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, presets)

        val customInput = EditText(this).apply {
            hint = "O'z faningizni yozing..."
            visibility = View.GONE
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 20
            layoutParams = lp
        }

        spinner.onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, pos: Int, id: Long) {
                customInput.visibility = if (pos == presets.lastIndex) View.VISIBLE else View.GONE
            }
            override fun onNothingSelected(parent: android.widget.AdapterView<*>?) {}
        }

        container.addView(spinner)
        container.addView(customInput)

        AlertDialog.Builder(this)
            .setTitle("Yangi chat — fan tanlang")
            .setView(container)
            .setPositiveButton("Yaratish") { _, _ ->
                val selected = if (spinner.selectedItemPosition == presets.lastIndex) {
                    customInput.text.toString().trim().ifEmpty { "Umumiy dars" }
                } else {
                    presets[spinner.selectedItemPosition]
                }
                createNewChatSession(selected)
            }
            .setNegativeButton("Bekor", null)
            .show()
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
        subjectBadge.text = "Fan: $currentSubject"

        val greeting = "Salom! **$currentSubject** bo'yicha dars chatiga xush kelibsiz. 'Dars boshlaymiz' deb yozing — vazifani 85%+ bajarsangiz, chalg'ituvchi ilovalar 45 daqiqaga ochiladi."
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
                subjectBadge.text = "Fan: $currentSubject"
                return
            }
        }
        createNewChatSession(currentSubject)
    }

    private fun refreshDrawerSessions() {
        val list = mutableListOf<ChatSession>()
        val labels = mutableListOf<String>()
        val db = dbHelper.readableDatabase
        db.rawQuery("SELECT id, title, subject FROM chats ORDER BY id DESC", null).use { cursor ->
            while (cursor.moveToNext()) {
                val id = cursor.getLong(0)
                val title = cursor.getString(1)
                val subj = cursor.getString(2)
                list.add(ChatSession(id, title, subj))
                labels.add("$title ($subj)")
            }
        }
        sessions = list
        drawerListView.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, labels)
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
                appendBubble(cursor.getString(0), cursor.getString(1))
            }
        }
        chatScrollView.post { chatScrollView.fullScroll(View.FOCUS_DOWN) }
    }

    private fun getRecentMessages(chatId: Long): JSONArray {
        val arr = JSONArray()
        val db = dbHelper.readableDatabase
        db.rawQuery(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT 10",
            arrayOf(chatId.toString())
        ).use { cursor ->
            val temp = mutableListOf<Pair<String, String>>()
            while (cursor.moveToNext()) {
                temp.add(cursor.getString(0) to cursor.getString(1))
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

    private fun appendBubble(role: String, text: String) {
        val isUser = role == "user"
        val wrapper = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = if (isUser) Gravity.END else Gravity.START
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 10
            lp.bottomMargin = 10
            layoutParams = lp
        }

        val tv = TextView(this).apply {
            textSize = 15f
            setTextColor(Color.WHITE)
            setPadding(30, 22, 30, 22)
            background = if (isUser) {
                cardDrawable("#2563EB", "#3B82F6", 24f)
            } else {
                cardDrawable("#151C2C", "#243047", 24f)
            }
            val lp = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
            lp.width = (resources.displayMetrics.widthPixels * 0.80).toInt()
            layoutParams = lp
        }

        val cleanText = text.replace("[UNLOCK]", "").trim()
        markwon.setMarkdown(tv, cleanText)
        wrapper.addView(tv)
        chatContainer.addView(wrapper)
        chatScrollView.post { chatScrollView.fullScroll(View.FOCUS_DOWN) }
    }

    private fun sendUserMessage(text: String) {
        saveMessage(currentChatId, "user", text)
        appendBubble("user", text)

        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val provider = prefs.getString("provider", "groq") ?: "groq"
        val customApiKey = prefs.getString("custom_api_key", "") ?: ""

        scope.launch {
            try {
                val replyRaw = withContext(Dispatchers.IO) {
                    if (provider.equals("groq", ignoreCase = true) && customApiKey.isNotBlank()) {
                        val msgs = JSONArray()
                        msgs.put(JSONObject().apply {
                            put("role", "system")
                            put("content", "Sen $currentSubject bo'yicha qat'iy va foydali AI ustozsan. O'zbek tilida javob ber. Foydalanuvchi dars vazifasini 85%+ to'g'ri bajarsa, javob oxiriga [UNLOCK] yoz.")
                        })
                        val recent = getRecentMessages(currentChatId)
                        for (i in 0 until recent.length()) {
                            msgs.put(recent.getJSONObject(i))
                        }

                        val bodyJson = JSONObject().apply {
                            put("model", "llama-3.1-8b-instant")
                            put("messages", msgs)
                            put("temperature", 0.7)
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

                saveMessage(currentChatId, "assistant", replyRaw)
                appendBubble("assistant", replyRaw)

                if (replyRaw.contains("[UNLOCK]")) {
                    grantTemporaryUnlock(45)
                }
            } catch (e: Exception) {
                val errMsg = "Xatolik: ${e.message ?: "Internet yoki server bilan bog'lanib bo'lmadi"}. Agar AI ishlamayotgan bo'lsa, Sozlamalar -> Oflayn mini-test orqali ilovalarni vaqtincha ochishingiz mumkin."
                
                appendBubble("assistant", errMsg)
            }
        }
    }

    private fun openOfflineFallbackQuiz() {
        val questions = listOf(
            Triple("Turkcha 'Kitap' so'zining ma'nosi nima?", "kitob", "Masalan: kitob"),
            Triple("Turkcha 'Okul' so'zining ma'nosi nima?", "maktab", "Masalan: maktab"),
            Triple("17 + 28 = ?", "45", "Son kiriting"),
            Triple("Inglizcha 'Focus' so'zi nima degani?", "diqqat", "Masalan: diqqat"),
            Triple("12 x 6 = ?", "72", "Son kiriting")
        ).shuffled()

        val q = questions.first()
        val input = EditText(this).apply {
            hint = q.third
            setPadding(32, 24, 32, 24)
        }

        AlertDialog.Builder(this)
            .setTitle("Oflayn tezkor test (AI ishlamaganda)")
            .setMessage(q.first)
            .setView(input)
            .setPositiveButton("Tekshirish") { _, _ ->
                val ans = input.text.toString().trim().lowercase()
                if (ans == q.second) {
                    grantTemporaryUnlock(20)
                } else {
                    Toast.makeText(this, "Noto'g'ri javob! Qayta urinib ko'ring.", Toast.LENGTH_SHORT).show()
                }
            }
            .setNegativeButton("Bekor", null)
            .show()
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
            statusText.text = "🔓 Ochiq ($mins daq qoldi)"
            statusText.setTextColor(Color.parseColor("#34D399"))
        } else {
            statusText.text = "🔒 Qulflangan (Dars kerak)"
            statusText.setTextColor(Color.parseColor("#F87171"))
        }
    }

    private fun openSettingsDialog() {
        val prefs = getSharedPreferences("focuslock_prefs", Context.MODE_PRIVATE)
        val view = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(40, 24, 40, 16)
        }

        val subjectEt = EditText(this).apply {
            hint = "Asosiy fan (masalan: Turk tili)"
            setText(prefs.getString("subject", currentSubject))
        }

        val providerEt = EditText(this).apply {
            hint = "AI provayder (groq, openai, gemini)"
            setText(prefs.getString("provider", "groq"))
        }

        val keyEt = EditText(this).apply {
            hint = "Groq API Key (gsk_...)"
            setText(prefs.getString("custom_api_key", ""))
        }

        val btnOfflineTest = Button(this).apply {
            text = "OFLAYN MINI-TEST (AI ishlamasa)"
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 16
            layoutParams = lp
            setOnClickListener { openOfflineFallbackQuiz() }
        }

        val btnLockNow = Button(this).apply {
            text = "HOZIR QULFLASH (Taymerni tugatish)"
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 10
            layoutParams = lp
            setOnClickListener {
                prefs.edit().putLong("unlock_until", 0L).apply()
                refreshStatusBadge()
                startMonitoringServiceIfPermitted()
                Toast.makeText(this@MainActivity, "Bloklash rejimi faollashtirildi", Toast.LENGTH_SHORT).show()
            }
        }

        val btnLogout = Button(this).apply {
            text = "AKKAUNTDAN CHIQISH"
            setTextColor(Color.parseColor("#EF4444"))
            val lp = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            lp.topMargin = 10
            layoutParams = lp
            setOnClickListener {
                prefs.edit().remove("access_token").apply()
                finishAffinity()
                startActivity(Intent(this@MainActivity, MainActivity::class.java))
            }
        }

        view.addView(subjectEt)
        view.addView(providerEt)
        view.addView(keyEt)
        view.addView(btnOfflineTest)
        view.addView(btnLockNow)
        view.addView(btnLogout)

        AlertDialog.Builder(this)
            .setTitle("Sozlamalar")
            .setView(view)
            .setPositiveButton("Saqlash") { _, _ ->
                val newSubj = subjectEt.text.toString().trim().ifEmpty { "Turk tili" }
                currentSubject = newSubj
                subjectBadge.text = "Fan: $currentSubject"
                prefs.edit()
                    .putString("subject", newSubj)
                    .putString("provider", providerEt.text.toString().trim().ifEmpty { "groq" })
                    .putString("custom_api_key", keyEt.text.toString().trim())
                    .apply()
            }
            .setNegativeButton("Bekor", null)
            .show()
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

    private fun cardDrawable(fillHex: String, strokeHex: String, radiusPx: Float): GradientDrawable {
        return GradientDrawable().apply {
            setColor(Color.parseColor(fillHex))
            cornerRadius = radiusPx
            setStroke(2, Color.parseColor(strokeHex))
        }
    }

    override fun onDestroy() {
        uiHandler.removeCallbacks(timerRunnable)
        scope.cancel()
        super.onDestroy()
    }
}
"""

(root / "app/src/main/java/uz/revilend/aifocuslock/MainActivity.kt").write_text(main_activity, encoding="utf-8")
print("Updated MainActivity.kt")
